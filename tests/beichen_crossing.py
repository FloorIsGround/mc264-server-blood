#!/usr/bin/env python3
"""Replay queued source-world fall packets at the respawn boundary."""
from argparse import ArgumentParser
from contextlib import closing
from time import monotonic
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_dimensions import HOME, END, Visitor
from beichen_portals import surroundings
from beichen_reference import write_test_operator
from protocol import signed, window
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from travel import command


class Falling(Visitor):
    def __init__(self, address, trace):
        super().__init__(address, trace)
        self.sent_old = False
        self.centers = []

    def recv(self):
        kind, raw = super().recv()
        if self.state != 'play':
            return kind, raw
        if kind == 85 and self.world == END:
            # The old client has not consumed or acknowledged PlayerPosition.
            # Delaying the response gives the same ordering as an in-flight fall.
            assert not self.sent_old
            for y in (143.21, 142.65, 141.98):
                self.send(31, struct.pack('>dddffB', 12.5, y, 12.5, 90., 3., 0))
                self.send(13)
            self.sent_old = True
        elif kind == 97 and self.world == END:
            x, rest = signed(raw)
            z, rest = signed(rest)
            assert not rest
            self.centers.append((x, z))
        return kind, raw


def arrive(addr, server, trace):
    with closing(Falling(addr, trace)) as player:
        player.login()
        player.phase('arrival')
        assert player.world == HOME
        player.settings(4)
        player.phase('wide')
        for msg in ['setblock 12 145 12 minecraft:end_portal', f'tp {PROBE} 12.5 145 12.5 90 3']:
            if server:
                server(msg)
            else:
                command(player, msg)
                player.send(13)
        start = monotonic()
        while player.world != END or player.waiting_loaded or player.batch is not None:
            player.observe()
            assert monotonic() - start < 25, (player.world, player.center, player.centers)
        player.phase('after falling')
        assert player.sent_old and player.respawns == [END]
        assert player.loaded.keys() == window(player.center, 4)
        expected = (6, 0)
        result = dict(center=player.center, all_centers=player.centers, position=player.pos,
                      active=len(player.loaded), expected_center_present=expected in player.loaded)
        if player.center == expected:
            result.update(surroundings(player))
        print('Settled', result, flush=True)
        return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--host')
    group.add_argument('--reference', action='store_true')
    args = parser.parse_args()
    if not __debug__ or (args.host and args.host.startswith('-')):
        parser.error('Use assertions and a valid host')
    record = REPORT / ('fall-' + ('java' if args.reference else 'arm64'))
    binary = BUNDLE_DIGEST if args.reference else digest(REPORT.parent/'bam-arm64')
    with record.with_suffix('.txt').open('w') as trace:
        if args.reference:
            with vanilla(distance=4) as (endpoint, console):
                row = arrive(endpoint, console, trace)
        else:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
            with fixture(ssh, full=True) as workspace:
                write_test_operator(ssh, workspace[0])
                with candidate(args.host, 'vanilla', 4, 4, full=True, reuse=workspace, simulation=3) as endpoint:
                    row = arrive(endpoint, None, trace)
    record.with_suffix('.json').write_text(json.dumps(dict(binary=binary, **row), indent=2)+'\n')
    assert row['position'] == (100.5, 49., .5) and row['center'] == (6, 0)
    assert row['expected_center_present'] and row['floor_obsidian'] == 25
    print('PASS End platform remains under the client despite late movement frames')
