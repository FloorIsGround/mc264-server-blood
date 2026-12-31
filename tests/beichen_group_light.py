#!/usr/bin/env python3
"""Replay fluid steps against Java and compare received light arrays with and without grouping."""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import json

from beichen import REPORT, candidate, fixture
from beichen_fluids import Channels, LiquidData, CASES, HOME, TOP, CHECKPOINTS
from beichen_overworld_light import apply_packet
from beichen_redstone import tick_operator
from reference import BUNDLE_DIGEST, digest


class Meter(Channels):
    def recv(self):
        kind, body = super().recv()
        if self.state == 'play':
            self.lighting += apply_packet(self.light, kind, body)
        return kind, body

    def snapshot(self):
        # These two sections straddle the platform. Exclude unrelated
        # underground updates that began before the clock was frozen.
        result = sha256()
        for x in (-1, 0):
            for z in (-1, 0):
                _, block, sky = self.light[x, z]
                for channel in (block, sky):
                    for y in (TOP, TOP + 1):
                        result.update(channel[1 + (y + 64) // 16])
        return result.hexdigest()


def run(host, grouped, expected):
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    stats = {}
    observations = {}
    with fixture(ssh, full=True) as work:
        tick_operator(ssh, work[0])
        with candidate(host, 'vanilla', 4, 3, full=True, reuse=work, workers=4, simulation=3,
                       metrics=stats, share_terrain=3, worker_sky=True, flight_lead=2, terrain_lanes=8,
                       stage_regions=True, save_batch_frames=16, batch_light=grouped) as addr, closing(Meter(addr, None, None)) as c:
            c.light = {}
            c.lighting = 0
            c.login()
            c.phase('lighting')
            c.position(HOME)
            c.freeze(True)
            c.sources()
            c.lighting = 0
            last = 0
            for t in CHECKPOINTS[HOME]:
                if t > 60:
                    break
                for _ in range(t - last):
                    c.step()
                last = t
                got = {name: [c.state_at(p) for p in points] for name, points in CASES.items()}
                assert got == expected[str(t)], (t, got, expected[str(t)])
                observations[str(t)] = c.snapshot()
            packets = c.lighting
    assert bool(stats['light_groups']['batches']) == grouped, stats['light_groups']
    assert len(set(observations.values())) > 1
    return dict(observations=observations, packets=packets, stats=stats)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if not __debug__ or args.host.startswith('-') or args.output.exists():
        parser.error('Use assertions, a valid host and an unused report path')
    baseline = json.loads((REPORT/'fluids-java.json').read_text())
    assert baseline['source'] == BUNDLE_DIGEST and baseline['registry_and_plan'] == LiquidData().version
    result = dict(binary=digest(REPORT.parent/'bam-arm64'))
    for label in ('single', 'grouped'):
        row = run(args.host, label == 'grouped', baseline['rows'][HOME])
        result[label] = row
        print(label, row['packets'], row['stats']['light_groups'], flush=True)
    with args.output.open('x') as out:
        json.dump(result, out, indent=2)
        out.write('\n')
    assert result['single']['observations'] == result['grouped']['observations']
    print('PASS matched Java fluid cells and identical received sky and block light through tick 60')
