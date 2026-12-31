#!/usr/bin/env python3
"""Compare protocol 779 footsteps at a walking player and a second stationary client."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from time import sleep
import json
import struct

from beichen import candidate, fixture
from beichen_data import FULL
from beichen_reference import write_test_operator
from beichen_route import Traveler
from protocol import string, unvar
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla


class Ear(Traveler):
    def __init__(self, address, name):
        super().__init__(address, name=name)
        self.steps = []
        sounds = json.loads((FULL / 'data/registries.json').read_bytes())['minecraft:sound_event']['entries']
        self.stone = 1 + sounds['minecraft:block.stone.step']['protocol_id']

    def recv(self):
        kind, raw = super().recv()
        if self.state == 'play' and kind == 120:
            holder, rest = unvar(raw)
            if holder and holder != self.stone:
                return kind, raw
            if not holder:
                size, rest = unvar(rest)
                if rest[:size] != b'minecraft:block.stone.step':
                    return kind, raw
                rest = rest[size:]
                rest = rest[5 if rest[0] else 1:]
            source, rest = unvar(rest)
            x, y, z, volume, pitch, _ = struct.unpack('>iiiffq', rest)
            if y == 160*8 and z == 4 and abs(volume-.15) < .0001 and pitch == 1.:
                self.steps.append([source, x])
        return kind, raw


def record(address, console):
    result = {}
    with closing(Ear(address, PROBE)) as walker, closing(Ear(address, 'BamListener')) as listener:
        def issue(command):
            if console:
                console(command)
            else:
                walker.send(7, string(command))
                walker.send(13)

        for client in (walker, listener):
            client.login()
            client.phase('join')
            x, z = (0.5, 0.5) if client is walker else (5.5, 3.5)
            issue(f'tp {client.name} {x} 160 {z}')
            client.phase('arena', (0,0), (x,160.,z))
        issue('fill -1 159 -1 12 159 5 stone')
        walker.phase('platform')
        listener.phase('observer')
        for label, start, end, count in [('walk', .5, 10., 50), ('return', 10., .5, 38),
                                         ('idle', .5, .5, 5), ('sneak', .5, 3.5, 40),
                                         ('flight', 3.5, .5, 15)]:
            if label == 'sneak':
                walker.send(43, bytes([32]))
            if label == 'flight':
                walker.send(43, bytes([0]))
                walker.send(40, bytes([2]))
            for client in (walker, listener):
                client.steps.clear()
            warps = len(walker.teleports)
            for i in range(1, count+1):
                x = start + (end-start)*i/count
                walker.send(31, struct.pack('>dddffB', x, 160., .5, 0., 0., 1))
                walker.send(13)
                sleep(.05)
            walker.phase(label)
            listener.phase(label)
            assert len(walker.teleports) == warps, 'movement corrected'
            result[label] = dict(self=walker.steps.copy(), nearby=listener.steps.copy())
            print(label, len(walker.steps), len(listener.steps), listener.steps[:7], flush=True)
    return result


def main():
    p = ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--reference', action='store_true')
    mode.add_argument('--host')
    p.add_argument('--exe', type=Path)
    p.add_argument('--against', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    if not __debug__ or args.output.exists() or bool(args.exe) != bool(args.host):
        p.error('Use assertions, a new output, and a staged binary with --host')
    if args.reference:
        with vanilla(distance=2) as (addr, console):
            rows = record(addr, console)
        binary = BUNDLE_DIGEST
    else:
        binary = digest(args.exe)
        ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
        with fixture(ssh, full=True) as work:
            write_test_operator(ssh, work[0])
            with candidate(args.host, 'vanilla', full=True, reuse=work, workshop=True,
                           guard=True, executable=args.exe) as addr:
                rows = record(addr, None)
        assert digest(args.exe) == binary
    with args.output.open('x') as out:
        json.dump(dict(binary=binary, rows=rows), out, indent=2)
    if args.reference or args.against:
        assert all(not row['self'] for row in rows.values())
        assert all(not rows[label]['nearby'] for label in ('idle', 'sneak', 'flight'))
        assert len(rows['walk']['nearby']) == 5 and len(rows['return']['nearby']) == 6
    if args.against:
        ref = json.loads(args.against.read_bytes())
        assert ref['binary'] == BUNDLE_DIGEST and ref['rows'] == rows, (ref['rows'], rows)


if __name__ == '__main__':
    main()
