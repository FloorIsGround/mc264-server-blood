#!/usr/bin/env python3
"""Stress the seed-34 cold coast on one private ARM world. Exclude from flight TPS results."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
from time import monotonic

from beichen import REPORT, candidate, fixture
from beichen_dimension_columns import block_names
from beichen_flight import Pilot
from beichen_redstone import tick_operator
from reference import PROBE, digest
from reference_water import changes
from travel import command


class Viewer(Pilot):
    def __init__(self, addr):
        super().__init__(addr)
        self.name = PROBE
        self.counts = Counter()
        self.block_name = block_names()

    def recv(self):
        kind, body = super().recv()
        if self.state == 'play' and kind in (9, 87):
            for _, _, _, state in changes(kind, body):
                self.counts[self.block_name(state)] += 1
        return kind, body


def run(host):
    binary = digest(REPORT.parent/'bam-arm64')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    metrics = {}
    with fixture(ssh, full=True) as space:
        tick_operator(ssh, space[0])
        with candidate(host, 'vanilla', 4, 4, full=True, reuse=space, workers=4, simulation=3,
                       metrics=metrics, workshop=True, worker_sky=True, share_terrain=3, stage_regions=True,
                       save_batch_frames=16, flight_lead=2, terrain_lanes=8, batch_light=True) as addr, closing(Viewer(addr)) as c:
            c.travel_to('login')
            for center in ((-30, 41), (-31, 43), (-28, 40)):
                c.travel_to('ice', center, y=180.)
                command(c, 'gamerule minecraft:random_tick_speed 36')
                c.listen_until(monotonic()+11)
                command(c, 'gamerule minecraft:random_tick_speed 3')
                print(center, c.counts.most_common(8), flush=True)
    assert digest(REPORT.parent/'bam-arm64') == binary
    return dict(binary=binary, metrics=metrics, changes=dict(c.counts), random_tick_speed=36)


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('host')
    p.add_argument('output', type=Path)
    args = p.parse_args()
    if not __debug__ or not args.host or args.host.startswith('-') or args.output.exists():
        p.error('Use assertions, a valid SSH host and an unused report path')
    result = run(args.host)
    with args.output.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print('Peak change group', result['metrics']['light_groups'], 'Peak game step', result['metrics']['game_us'])
    # The old cascade repeatedly produced groups of 11,000 to 16,000
    # changes. This is a gross regression guard, not a Java tick limit.
    assert result['metrics']['light_groups']['largest'] < 1000
    assert result['changes'].get('brittle_ice', 0) < 1000
