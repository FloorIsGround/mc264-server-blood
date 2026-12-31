#!/usr/bin/env python3
"""Check farm animals following a player's held food in both directions.

Use --reference or --host HOST with --trace --check. Four short, empty
lanes constrain path choices. The observer never interacts with or hits
the animals. Positions, path counts and arrival times come from actual
clientbound movement, and exact timing is observational.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from io import BytesIO
from time import monotonic
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_mobs import Farmer, HerdData, movement, travel
from beichen_placements import require
from beichen_reference import write_test_operator
from protocol import read_var, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla

LANES = [('cow', 2, 'wheat', True), ('sheep', 5, 'wheat', False),
         ('pig', 8, 'carrot', False), ('chicken', 11, 'wheat_seeds', False)]


class Guide(Farmer):
    def __init__(self, endpoint, trace, console, reg):
        super().__init__(endpoint, trace, console, reg, PROBE)
        entries = json.loads((FULL / 'data/registries.json').read_text())['minecraft:entity_type']['entries']
        self.species = {entries['minecraft:' + name]['protocol_id']: name for name, *_ in LANES}
        self.residents, self.paths = {}, {}

    def track(self, kind, data):
        if kind not in (1, 36, 55, 56, 79):
            return
        src = BytesIO(data)
        if kind == 79:
            for _ in range(read_var(src.read)):
                eid = read_var(src.read)
                require(eid not in self.paths, ('Lost sight of pen animal', eid))
            return
        eid = read_var(src.read)
        if kind == 1:
            src.read(16)
            species = self.species.get(read_var(src.read))
            pos = struct.unpack('>ddd', src.read(24))
            if species and 159 <= pos[1] < 162 and 0 < pos[0] < 15:
                require(eid not in self.paths and species not in self.residents, ('Duplicate animal', species))
                self.residents[species] = eid
                self.paths[eid] = [(monotonic(), pos)]
        elif eid in self.paths:
            path = self.paths[eid]
            point = movement(kind, src, path[-1][1])
            path.append((monotonic(), point))

    def approach(self, eid, right, offset):
        path = self.paths[eid]
        began = monotonic()
        while len(path) == offset or (path[-1][1][0] < 8.75 if right else path[-1][1][0] > 6.25):
            require(monotonic() - began < 12, ('No approach', right, path[0], path[-4:]))
            self.observe()
        return dict(seconds=round(monotonic() - began, 3), packets=len(path) - offset,
                    x=round(path[-1][1][0], 3), y=round(path[-1][1][1], 3))


def capture(endpoint, console, trace):
    with closing(Guide(endpoint, trace, console, HerdData())) as c:
        c.login()
        c.phase('login')
        if console:
            console(f'op {PROBE}')
        c.warp(11, 163, 2)
        c.issue('gamerule minecraft:spawn_mobs false')
        c.issue('fill 0 159 0 15 159 13 stone')
        for _, z, _, _ in LANES:
            c.issue(f'fill 0 160 {z-1} 15 161 {z+1} stone')
            c.issue(f'fill 1 160 {z} 14 161 {z} air')
        c.kit([('wheat', 5), ('carrot', 5), ('wheat_seeds', 5)])
        rows = {}
        for name, z, food, creative in LANES:
            c.switch(creative)
            travel(c, c, (11.5, 160., z + .5))
            slot = ('wheat', 'carrot', 'wheat_seeds').index(food)
            c.send(54, struct.pack('>h', slot))
            c.send(13)
            c.issue(f'summon minecraft:{name} 4.5 160 {z+.5} {{PersistenceRequired:1b}}')
            c.wait(lambda: name in c.residents, ('No animal', name))
            eid = c.residents[name]
            path = c.paths[eid]
            row = dict(mode=c.mode, food=food, start=path[0][1])
            row['right'] = c.approach(eid, True, 1)
            # Reversal may start before the teleport acknowledgement.
            offset = len(path)
            travel(c, c, (3.5, 160., z + .5))
            row['left'] = c.approach(eid, False, offset)
            row['distance'] = round(max(p[0] for t, p in path) - min(p[0] for t, p in path), 3)
            print(name, row, flush=True)
            rows[name] = row
        return rows


def main():
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--reference', action='store_true')
    source.add_argument('--host')
    parser.add_argument('--trace', action='store_true')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not __debug__ or (args.workers and not args.host):
        parser.error('Use assertions. --workers requires --host.')
    if not args.reference and (not args.host.strip() or args.host.startswith('-')):
        parser.error('Invalid host')
    kind = 'java' if args.reference else 'arm64'
    binary = digest(REPORT.parent / 'bam-arm64') if args.host else None
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'temptation-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Incomplete temptation check\n')
    with path.with_suffix('.txt').open('w') if args.trace else nullcontext() as log:
        if args.reference:
            with vanilla(distance=2) as (endpoint, console):
                rows = capture(endpoint, console, log)
        else:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(args.host, 'flat', 4, 2, full=True, reuse=work, workers=args.workers) as endpoint:
                    rows = capture(endpoint, None, log)
            require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM binary changed')
    summary = dict(endpoint=kind, source=BUNDLE_DIGEST, binary=binary, rows=rows)
    pending.write_text(json.dumps(summary, indent=2) + '\n')
    pending.replace(path)
    print(json.dumps(summary, indent=2))
    if args.check:
        for name, z, food, creative in LANES:
            row = rows[name]
            require(row['mode'] == int(creative) and row['food'] == food, ('Incorrect setup', row))
            require(row['start'] == (4.5, 160., z + .5), ('Different spawn', row))
            require(row['right']['x'] >= 8.75 and row['left']['x'] <= 6.25, ('No reversal', row))
            require(row['right']['y'] == 160 and row['left']['y'] == 160, ('Missing ground', row))


if __name__ == '__main__':
    main()
