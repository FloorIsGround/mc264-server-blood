#!/usr/bin/env python3
"""Observe a complete Nether view before and after entity pairing settles.

Run --reference and --host HOST separately. The test records a view at
requested distance 2 while the server allows 3. Then a set of motionless
piglins probes the inclusive horizontal boundary at several heights.
A client settings change can deliver chunks before existing entities
are checked again. Assert the boundary after a same-chunk teleport, and
report the intermediate sets separately.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from io import BytesIO
import json
from math import hypot
import struct

from beichen import REPORT, candidate, fixture
from beichen_blazes import Watch
from beichen_data import FULL
from beichen_dimensions import NETHER
from beichen_placements import require
from beichen_reference import write_test_operator
from protocol import read_var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla


CENTER = 216.5, 160., 24.5
OFFSETS = [15.75, 16., 16.25, 31.75, 32., 32.25, 33., 40., 47.75, 48., 48.25]
STATIONS = {(CENTER[0] + x, 178. + i*3, CENTER[2]): x for i, x in enumerate(OFFSETS)}


class Scan(Watch):
    def __init__(self, addr, trace):
        super().__init__(addr, trace)
        entries = json.loads((FULL / 'data/registries.json').read_text())['minecraft:entity_type']['entries']
        self.piglin = entries['minecraft:piglin']['protocol_id']
        self.locals = {}
        self.targets = {}

    def recv(self):
        kind, data = super().recv()
        if self.state != 'play' or self.world != NETHER:
            return kind, data
        src = BytesIO(data)
        if kind == 1:
            eid = read_var(src.read)
            src.read(16)
            if read_var(src.read) == self.piglin:
                pos = struct.unpack('>ddd', src.read(24))
                if pos in STATIONS:
                    self.targets[eid] = STATIONS[pos]
                else:
                    self.locals[eid] = pos
        if kind == 79:
            for _ in range(read_var(src.read)):
                eid = read_var(src.read)
                self.targets.pop(eid, None)
                self.locals.pop(eid, None)
        return kind, data

    def quiet(self):
        at = self.clock
        self.wait(lambda: self.clock >= at + 2, 'Waiting for two world clock updates', seconds=12)

    def warp_x(self, delta):
        pos = CENTER[0] + delta, CENTER[1], CENTER[2]
        self.issue(f'tp {PROBE} {pos[0]} {pos[1]} {pos[2]}')
        self.phase('offset', (13, 1), pos)
        self.move(*pos)
        self.quiet()

    def resident_radii(self):
        return sorted(round(hypot(x - CENTER[0], z - CENTER[2]), 3) for x, _, z in self.locals.values())


def capture(endpoint, console, trace):
    with closing(Scan(endpoint, trace)) as c:
        c.login()
        c.phase('login')
        if console:
            console(f'op {PROBE}')
        c.visit((NETHER, 216, 160, 24), console)
        initial = c.resident_radii()
        c.issue('gamerule minecraft:spawn_mobs false')
        c.quiet()
        settled = c.resident_radii()
        print('Piglins', len(initial), len(settled), settled, flush=True)
        for x, y, z in STATIONS:
            c.issue(f'summon minecraft:piglin {x} {y} {z} '
                    '{Tags:["bam_range"],NoAI:1b,NoGravity:1b,PersistenceRequired:1b}')
        c.quiet()
        seen = [sorted(c.targets.values())]
        counts = [len(c.locals)]
        for delta in (1.5, -1., 0.):
            c.warp_x(delta)
            seen.append(sorted(c.targets.values()))
            counts.append(len(c.locals))
            print('Shift', delta, seen[-1], 'Residents', counts[-1], flush=True)
        resized = {}
        for n in (3, 2):
            c.settings(n)
            c.send(13)
            c.phase(f'view-{n}', (13, 1), CENTER)
            c.quiet()
            side = dict(still=sorted(c.targets.values()), chunks=len(c.loaded))
            c.move(CENTER[0] + .125, CENTER[1], CENTER[2])
            c.quiet()
            side['moved'] = sorted(c.targets.values())
            c.warp_x(.25)
            side['shifted'] = sorted(c.targets.values())
            c.warp_x(0.)
            side['back'] = sorted(c.targets.values())
            resized[str(n)] = side
            print('Requested view', n, side, flush=True)
        return dict(initial=initial, settled=settled, residents=counts, observations=seen, resized=resized)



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
    path = REPORT / f'tracking-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Incomplete tracking check\n')
    with path.with_suffix('.txt').open('w') if args.trace else nullcontext() as log:
        if args.reference:
            with vanilla(seed=1, distance=3) as (endpoint, console):
                rows = capture(endpoint, console, log)
        else:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(args.host, 'vanilla', 4, 3, full=True, seed=1, reuse=work, workers=args.workers) as endpoint:
                    rows = capture(endpoint, None, log)
            require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM binary changed')
    summary = dict(endpoint=kind, source=BUNDLE_DIGEST, binary=binary, rows=rows)
    pending.write_text(json.dumps(summary, indent=2) + '\n')
    pending.replace(path)
    print(json.dumps(summary, indent=2))
    if args.check:
        for delta, offsets in zip((0., 1.5, -1., 0.), rows['observations'], strict=True):
            require(offsets == [x for x in OFFSETS if x - delta <= 32], ('Unexpected horizontal range', delta, offsets))
        for n, side in rows['resized'].items():
            require(side['chunks'] == {'2': 49, '3': 81}[n], ('Unexpected view size', n, side))
            for key, delta in [('shifted', .25), ('back', 0.)]:
                expected = [x for x in OFFSETS if x - delta <= int(n) * 16]
                require(side[key] == expected, ('Unexpected resized range', n, key, side[key]))


if __name__ == '__main__':
    main()
