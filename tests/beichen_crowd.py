#!/usr/bin/env python3
"""Compare stationary herd collisions and entity cramming in disposable 779 worlds."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
import struct
import subprocess

from anvil import read_entities
from beichen import REPORT, candidate, fixture
import beichen_data
from beichen_redstone import tick_operator
from presentation import Listener
from protocol import unvar
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from travel import command

PENS = [(3.5, 3.5, 24), (10.5, 3.5, 36), (3.5, 10.5, 2), (10.5, 10.5, 1)]


def inspect(folder):
    mobs = [r for r in read_entities(folder, 0, 0)
            if r['id'] == 'minecraft:pig' and r['Pos'][1] > 193]
    rows = []
    for x, z, size in PENS:
        group = [m for m in mobs if abs(m['Pos'][0]-x) < 2 and abs(m['Pos'][2]-z) < 2]
        offsets = [abs(m['Motion'][i]) for m in group for i in (0, 2)]
        rows.append(dict(initial=size, count=len(group), hp=sorted(m['Health'] for m in group),
                         peak=max(offsets, default=0)))
    print('Pens', rows, flush=True)
    return rows


class Keeper(Listener):
    def recv(self):
        kind, raw = super().recv()
        if self.state == 'play':
            if kind == 131:
                self.frozen = struct.unpack('>f?', raw)[1]
            if kind == 132:
                self.remaining = unvar(raw)[0]
            if kind == 1:
                data = unvar(raw)[1][16:]
                _, body = unvar(data)
                x, y, z = struct.unpack_from('>ddd', body)
                if y == 201 and 1 <= x <= 13 and 1 <= z <= 13:
                    self.spawns += 1
        return kind, raw


def exercise(endpoint, console, threshold):
    with closing(Keeper(endpoint, PROBE)) as c:
        c.frozen, c.remaining, c.spawns = False, -1, 0
        c.login()
        c.phase('join')
        c.move(7.5, 201., 7.5)
        c.phase('pens', (0, 0))
        issue = console if console else lambda text: command(c, text)
        serial = 0

        def until(predicate, message):
            nonlocal serial
            stop = monotonic()+15
            while not predicate():
                sleep(.1)
                serial += 1
                c.fence(serial)
                assert monotonic() < stop, (message, c.frozen, c.spawns, c.remaining)

        issue('tick freeze')
        until(lambda: c.frozen, 'freeze')
        if threshold != 24:
            issue(f'gamerule minecraft:max_entity_cramming {threshold}')
        issue('fill 1 200 1 13 200 13 stone')
        for x, z, size in PENS:
            for i in range(size):
                tag = 'NoAI:1b,PersistenceRequired:1b'
                if size == 1:
                    tag += ',Motion:[11.0d,0.0d,-3.5d]'
                issue(f'summon minecraft:pig {x} 201 {z} ' + '{'+tag+'}')
            if not console:
                c.send(13)
            sleep(.24)
        until(lambda: c.spawns >= sum(n for _, _, n in PENS), 'herd spawn')
        issue('tick step 40')
        until(lambda: c.remaining >= 0, 'step')
        sleep(2.4)
        c.fence(serial+1)
        print('spawned', c.spawns, 'step', c.remaining, flush=True)


def main():
    p = ArgumentParser(description=__doc__)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument('--java', action='store_true')
    src.add_argument('--host')
    p.add_argument('--exe', type=Path, default=REPORT.parent/'bam-arm64')
    p.add_argument('--runtime', type=Path, default=beichen_data.FULL)
    p.add_argument('--threshold', type=int, choices=(0, 24), default=24)
    p.add_argument('--report-only', action='store_true')
    p.add_argument('output', type=Path)
    args = p.parse_args()
    assert __debug__
    rows = []
    if args.java:
        def scan(world):
            rows.extend(inspect(world/'dimensions/minecraft/overworld/entities'))
        with vanilla(distance=3, on_saved=scan) as pair:
            exercise(*pair, args.threshold)
    else:
        if not args.host or args.host.startswith('-'):
            p.error('Invalid candidate host')
        ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
        beichen_data.FULL = args.runtime.resolve(strict=True)
        with fixture(ssh, full=True) as work:
            tick_operator(ssh, work[0])
            with candidate(args.host, 'vanilla', 4, 3, full=True, reuse=work, workers=4, simulation=3,
                           workshop=True, worker_sky=True, share_terrain=3, stage_regions=True, trace_flight=False,
                           save_batch_frames=16, terrain_lanes=8, flight_lead=2, batch_light=True, smooth_unload=True,
                           executable=args.exe, arenas=8, guard=True) as endpoint:
                exercise(endpoint, None, args.threshold)
            with TemporaryDirectory(dir=REPORT) as tmp:
                name = 'r.0.0.mca'
                with (Path(tmp)/name).open('xb') as out:
                    subprocess.run(ssh+[f'cat {work[0]}/world/dimensions/minecraft/overworld/entities/{name}'],
                                   stdout=out, check=True)
                rows.extend(inspect(Path(tmp)))
    binary = BUNDLE_DIGEST if args.java else digest(args.exe)
    args.output.write_text(json.dumps(dict(binary=binary, limit=args.threshold, pens=rows), indent=2)+'\n')
    if not args.report_only:
        a, b, pair, single = rows
        assert a['count'] == 24 and pair['count'] == 2 and single['count'] == 1
        assert a['peak'] == pair['peak'] == b['peak'] == 0
        assert b['count'] <= 24 if args.threshold else b['count'] == 36


if __name__ == '__main__':
    main()
