#!/usr/bin/env python3
"""Exercise live dimension ownership, signed movement, view sizes and restart on ARM64."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path

import beichen_data
from time import monotonic
import json

from anvil import _state
from beichen import REPORT, candidate, fixture
from beichen_dimensions import HOME, NETHER, END, Visitor, decode
from beichen_reference import write_test_operator
from protocol import read_var, window
from reference import PROBE, digest, text_field
from reference_water import changes
from travel import command


NEAR = (-1, -1)
FAR = (7, 7)
MARK = (-1, 204, -1)
MATERIAL = {NETHER: 'minecraft:diamond_block', END: 'minecraft:emerald_block', HOME: 'minecraft:air'}


class Reader(Visitor):
    def __init__(self, endpoint, trace=None, name=PROBE):
        super().__init__(endpoint, trace)
        self.name = name
        self.updates = []
        self.steps = []

    def hello(self, unused):
        return super().hello(self.name)

    def recv(self):
        kind, raw = super().recv()
        if self.state == 'play' and kind == 51:
            src = BytesIO(raw)
            src.read(5)
            for _ in range(read_var(src.read)):
                text_field(src)
            for _ in range(3):
                read_var(src.read)
            src.read(3)
            dim_id = read_var(src.read)
            self.world = text_field(src)
            assert self.world == self.tables['minecraft:dimension_type'][dim_id]
        if self.state == 'play' and kind in (9, 87):
            for x, y, z, state in changes(kind, raw):
                if (x, y, z) == MARK:
                    self.updates.append((self.world, state))
        return kind, raw

    def await_result(self, test, label, timeout=40):
        end = monotonic()+timeout
        while not test():
            self.observe()
            if monotonic() > end:
                raise AssertionError((label, self.world, self.center, self.pos, len(self.loaded),
                                      self.feedback[-3:], self.packets[-12:]))

    def issue(self, text):
        command(self, text)
        self.send(13)

    def preview_home(self):
        assert self.world == NETHER
        self.feedback.clear()
        self.issue('chunks')
        self.await_result(lambda: any(b'Nether |' in m and b'loaded' in m for m in self.feedback),
                          'ordinary viewer sees their own dimension', 6)
        self.issue('wild')
        self.await_result(lambda: any(b'creative Overworld' in m for m in self.feedback),
                          'Overworld-only exploration', 6)
        self.issue('spawn')
        expected = window((0, 0), self.radius)
        self.await_result(lambda: self.world == HOME and not self.waiting_loaded and
                          self.center == (0, 0) and self.batch is None and self.loaded.keys() == expected,
                          'ordinary viewer returns over a dimension boundary')
        assert self.pos == (.5, 66., .5), self.pos
        self.issue('chunks')
        self.await_result(lambda: any(b'Overworld |' in m and b'loaded' in m for m in self.feedback),
                          'ordinary viewer sees Overworld after return', 6)
        print('PASS dismounted creative /spawn and current-dimension /chunks without operator permissions')

    def read_marker(self):
        assert NEAR in self.loaded
        names = self.tables['minecraft:worldgen/biome']
        cells = decode(self.loaded[NEAR], names, 24 if self.world == HOME else 16)[0]
        x, y, z = MARK
        idx = (y + (64 if self.world == HOME else 0))*256 + (z%16)*16 + x%16
        return cells[idx]

    def check_marker(self, expected=None):
        expected = expected or MATERIAL[self.world]
        actual = self.read_marker()
        assert actual == _state(expected), ('marker', self.world, expected, actual, self.pos)
        print('Read', self.world, MARK, expected, flush=True)

    def place(self, watcher=None):
        item = MATERIAL[self.world]
        before = len(self.updates)
        if watcher:
            count = len(watcher.updates)
        x, y, z = MARK
        self.issue(f'execute in {self.world} run setblock {x} {y} {z} {item}')
        state = (self.world, _state(item))
        self.await_result(lambda: state in self.updates[before:], 'marker update', 9)
        if watcher:
            watcher.await_result(lambda: state in watcher.updates[count:], 'second client marker', 9)

    def travel(self, label, dest=None, center=None, radius=None, controller=None):
        old = set(self.loaded)
        before = len(self.received), len(self.forgotten), len(self.respawns)
        t0 = monotonic()
        if label == 'join':
            self.login()
            self.await_result(lambda: self.pos and self.center is not None, 'initial view')
            if center is None:
                center = self.center
        elif radius is not None:
            self.settings(radius)
            center = self.center
        elif dest is not None:
            assert self.world != dest
            x, z = center
            old.clear()
            (controller or self).issue(f'execute in {dest} run tp {self.name} {16*x+15.5} 205 {16*z+15.5}')
        else:
            x, z = center
            self.move(16*x+15.5, 205., 16*z+15.5)
        target = window(center, self.radius)
        self.await_result(lambda: (not dest or self.world == dest) and self.center == center
                          and self.pos is not None and self.batch is None and target == self.loaded.keys(), label, 65)
        elapsed = round(1000*(monotonic()-t0), 2)
        got = self.received[before[0]:]
        lost = self.forgotten[before[1]:]
        assert set(got) == target - old and len(got) == len(target - old), ('loads', label, len(got))
        assert set(lost) == old - target and len(lost) == len(old - target), ('forgets', label, len(lost))
        if center not in old:
            assert got[0] == center, ('first', label, got[:3], center)
        if dest and label != 'join':
            assert len(self.respawns) == before[2] + 1
            assert not self.waiting_loaded
        stage = dict(label=label, world=self.world, center=center, radius=self.radius, ms=elapsed,
                     loaded=len(self.loaded), sent=len(got), forgotten=len(lost))
        self.steps.append(stage)
        print(self.name, stage, flush=True)


def run(host, workers, preview=False, *, executable=None, output=REPORT, primary=False):
    if not host or host.startswith('-'):
        raise ValueError('Invalid host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    executable = (executable or REPORT.parent/'bam-arm64').resolve(strict=True)
    binary = digest(executable)
    output.mkdir(parents=True, exist_ok=True)
    options = dict(worker_sky=True, share_terrain=3, stage_regions=True, save_batch_frames=16,
                   terrain_lanes=8, flight_lead=2, batch_light=True, smooth_unload=True,
                   arenas=8, guard=True, simulation=3) if primary else {}
    records, sessions = [], []
    with fixture(ssh, full=True) as work, (output/'dimension-route.txt').open('w') as out:
        write_test_operator(ssh, work[0])

        def launch():
            sessions.append({})
            return candidate(host, 'vanilla', 4, 3, full=True, reuse=work, workers=workers,
                             metrics=sessions[-1], workshop=preview, executable=executable, **options)

        with launch() as address, closing(Reader(address, out)) as actor:
            actor.travel('join', HOME)
            actor.travel('enter', NETHER, NEAR)
            actor.check_marker('minecraft:air')
            with closing(Reader(address, name='OtherViewer')) as peer:
                peer.travel('join', HOME)
                peer.travel('share', NETHER, NEAR, controller=actor)
                actor.place(peer)
                actor.travel('expand', radius=3)
                actor.travel('shrink', radius=2)
                actor.travel('depart', center=FAR)
                actor.travel('return to shared terrain', center=NEAR)
                actor.check_marker()
                actor.travel('same coordinates in another world', END, NEAR)
                actor.check_marker('minecraft:air')
                actor.place()
                peer.travel('while End is active', center=FAR)
                peer.travel('Nether revisit', center=NEAR)
                peer.check_marker()
                assert not any(row[1] == _state(MATERIAL[END]) for row in peer.updates)
                if preview:
                    peer.preview_home()
                records += peer.steps
            actor.travel('End out', center=FAR)
            actor.travel('End in', center=NEAR)
            actor.check_marker()
            actor.travel('Overworld untouched', HOME, NEAR)
            actor.check_marker()
            actor.travel('return before shutdown', NETHER, NEAR)
            actor.check_marker()
            records += actor.steps
        with launch() as address, closing(Reader(address, out)) as actor:
            actor.travel('join', NETHER, NEAR)
            actor.check_marker()
            actor.travel('End after restart', END, NEAR)
            actor.check_marker()
            actor.travel('Overworld after restart', HOME, NEAR)
            actor.check_marker()
            records += actor.steps
    assert digest(executable) == binary
    report = dict(binary=binary, workers=workers, sessions=sessions, steps=records, preview=preview, primary_flags=primary)
    (output/'dimension-route.json').write_text(json.dumps(report, indent=2) + '\n')
    print('PASS two-viewer dimension isolation, view changes, block persistence and saved dimension login')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--preview', action='store_true', help='Check creative shortcuts as an ordinary second player')
    parser.add_argument('--primary-flags', action='store_true', help='Use primary worker settings and resource guards on the isolated server')
    parser.add_argument('--exe', type=Path, help='Installed ARM64 executable to verify before promotion')
    parser.add_argument('--runtime', type=Path, default=beichen_data.FULL)
    parser.add_argument('--output', type=Path, default=REPORT)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Enable assertions')
    beichen_data.FULL=args.runtime.resolve(strict=True)
    run(args.host, args.workers, args.preview, executable=args.exe, output=args.output, primary=args.primary_flags)
