#!/usr/bin/env python3
"""Assert protocol 779 stream windows, travel edits and shutdown recovery on ARM64."""
from argparse import ArgumentParser
from contextlib import closing
from time import monotonic
import json
import struct

from beichen import REPORT, candidate, fixture
from packs import creative
from protocol import block, string, unvar, var, window
from reference import Observer, digest
from travel import block_state


class Traveler(Observer):
    def __init__(self, address, trace=None, *, name='ArmTraveler'):
        super().__init__(address, trace)
        self.name = name
        self.changes = []
        self.stats = []
        self.brand = None
        self.self_fields = []

    def hello(self, unused):
        return super().hello(self.name)

    def recv(self):
        kind, raw = super().recv()
        if self.state == 'configuration' and kind == 1 and raw.startswith(string('minecraft:brand')):
            self.brand = raw
        if self.state == 'play':
            if kind == 51:
                self.ident, = struct.unpack('>i', raw[:4])
            if kind == 9:
                self.changes.append((raw[:8], unvar(raw[8:])[0]))
            if kind == 102:
                actor, data = unvar(raw)
                if actor == self.ident:
                    self.self_fields.append(data)
        return kind, raw

    def wait_for(self, predicate, label, seconds=30):
        deadline = monotonic() + seconds
        while not predicate():
            self.observe()
            if monotonic() > deadline:
                raise AssertionError((label, self.center, len(self.loaded), self.pos, self.packets[-12:]))

    def travel_to(self, label, center=None, distance=None, y=175.0):
        old = set(self.loaded)
        start = monotonic()
        sent, gone = len(self.received), len(self.forgotten)
        events = 0 if label == 'login' else len(self.events)
        if label == 'login':
            self.login()
            assert len(self.tables) == 34 and len(self.tags) == 807
            assert self.brand == string('minecraft:brand') + string('mc264-server-blood')
            self.wait_for(lambda: self.center is not None and self.pos is not None, 'initial position')
            center = self.center
        elif distance is not None:
            self.settings(distance)
            center = self.center
        else:
            self.move(center[0] * 16 + .5, y, center[1] * 16 + .5)
        wanted = window(center, self.radius)
        self.wait_for(lambda: self.batch is None and self.center == center and self.loaded.keys() == wanted,
                      label, 50)
        elapsed = (monotonic() - start) * 1000
        received = self.received[sent:]
        forgotten = self.forgotten[gone:]
        assert set(received) == wanted - old and len(received) == len(set(received)), (label, received)
        assert set(forgotten) == old - wanted and len(forgotten) == len(set(forgotten)), (label, forgotten)
        if center not in old:
            assert received[0] == center, ('not center first', label, center, received[:4])
        movement = self.events[events:]
        if forgotten and 'center' in movement:
            assert movement.index('center') > len(movement) - 1 - movement[::-1].index('forget'), movement
        row = dict(phase=label, center=center, distance=self.radius, loaded=len(wanted),
                   sent=len(received), forgotten=len(forgotten), milliseconds=round(elapsed, 2))
        print(row, flush=True)
        self.stats.append(row)
        return self.loaded

    def edit(self, target, item, state, seq):
        self.changes.clear()
        if item is None:
            self.send(41, b'\0' + block(*target) + b'\1' + var(seq))
        else:
            creative(self, 36, item, 1)
            self.send(54, bytes(2))
            support = block(target[0], target[1] - 1, target[2])
            self.send(66, b'\0' + support + b'\1' + struct.pack('>fffBB', .5, 1., .5, 0, 0) + var(seq))
        self.send(13)
        self.record = []
        self.wait_for(lambda: (5, var(seq)) in self.record and (block(*target), state) in self.changes,
                      ('block edit', target, state, self.changes), 8)
        self.record = None


def run(host, threads=4, region=False, distance=4, travel_only=False, output=REPORT, workers=None):
    if not host or host.startswith('-'):
        raise ValueError('Invalid host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    label = ('region' if region else 'fresh') + f'-{threads}' + (f'-w{workers}' if workers else '')
    results = []
    metrics = []
    binary = digest(REPORT.parent / 'bam-arm64')
    log = output / f'route-{label}.txt'
    with fixture(ssh, region, full=True) as directory, log.open('w') as trace:
        def launch():
            metrics.append({})
            return candidate(host, 'vanilla', threads, distance, region, True, directory, metrics=metrics[-1],
                             workers=workers)

        with launch() as endpoint, closing(Traveler(endpoint, trace)) as a:
            a.travel_to('login')
            assert any(b'\x0f\x2a\x01\x10\x00\x7f' in row for row in a.self_fields), a.self_fields
            a.travel_to('origin', (0, 0), y=66.)
            target = (2, 66, 2)
            if not travel_only:
                assert block_state(a.loaded[0, 0], *target) == 0
                a.edit(target, 1657, 34973, 17)
            a.travel_to('negative', (-1, -1))
            a.travel_to('expand', distance=distance)
            a.travel_to('shrink', distance=2)
            a.travel_to('positive', (6, 6))
            a.travel_to('reverse', (-6, -6))
            a.travel_to('home', (0, 0), y=66.)
            if not travel_only:
                assert block_state(a.loaded[0, 0], *target) == 34973
            results += a.stats
            if not travel_only:
                with closing(Traveler(endpoint, name='ObserverTwo')) as watcher:
                    watcher.travel_to('login')
                    assert block_state(watcher.loaded[0, 0], *target) == 34973
                    a.edit(target, None, 0, 18)
                    watcher.wait_for(lambda: (block(*target), 0) in watcher.changes, 'two clients')
                    a.edit(target, 1657, 34973, 19)
                    watcher.wait_for(lambda: (block(*target), 34973) in watcher.changes, 'replace')
        if not travel_only:
            with launch() as endpoint, closing(Traveler(endpoint, trace)) as a:
                a.travel_to('login')
                assert block_state(a.loaded[0, 0], *target) == 34973
                a.travel_to('return after restart', (0, 0), y=66.)
                a.edit(target, None, 0, 20)
                results += a.stats
            with launch() as endpoint, closing(Traveler(endpoint, trace)) as a:
                a.travel_to('login')
                assert block_state(a.loaded[0, 0], *target) == 0
                results += a.stats
    assert binary == digest(REPORT.parent / 'bam-arm64'), 'Test executable changed'
    report = dict(binary=binary, threads=threads, workers=workers, region=region, sessions=metrics,
                  restarts=0 if travel_only else 2, stages=results)
    (output / f'route-{label}.json').write_text(json.dumps(report, indent=2) + '\n')
    print('Session metrics', metrics)
    if region and distance <= 6:
        # The entire route is inside the 21x21 complete reference area.
        # Reach the far corners without sending saved terrain through worldgen.
        stream = metrics[0]['stream']
        assert stream['restored'] > 0 and stream['generated'] == 0, stream
    print('PASS verified ARM64 view windows and traffic', 'with edits and two restarts' if not travel_only else '')
    return report, log


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('--threads', type=int, choices=range(1, 5), default=4)
    parser.add_argument('--region', action='store_true')
    parser.add_argument('--distance', type=int, choices=range(3, 9), default=4)
    parser.add_argument('--travel-only', action='store_true')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    args = parser.parse_args()
    run(args.host, args.threads, args.region, args.distance, args.travel_only, workers=args.workers)
