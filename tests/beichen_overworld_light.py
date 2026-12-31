#!/usr/bin/env python3
"""Replay both light channels after startup, cold travel, edits and eviction on ARM."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from statistics import median
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_nether_light import DARK, read_light
from beichen_route import Traveler
from light_compare import skip_tag
from protocol import read_var, signed, unvar, window
from reference import PROBE, digest
from travel import block_state, command


VIEWS = ('spawn', 'lamp', 'clear', 'north', 'east', 'home')
SECTIONS = 26
TARGET = (2, 66, 2)


@contextmanager
def light_world(host, frozen, **kwargs):
    if not host or host.startswith('-'):
        raise ValueError('Invalid host')
    if not frozen:
        with candidate(host, 'vanilla', 4, full=True, **kwargs) as addr:
            yield addr
        return
    from beichen_redstone import tick_operator
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    with fixture(ssh, full=True) as folder:
        tick_operator(ssh, folder[0])
        with candidate(host, 'vanilla', 4, full=True, reuse=folder, **kwargs) as addr:
            yield addr


class LightVisitor(Traveler):
    def __init__(self, address, trace=None, *, frozen=False):
        super().__init__(address, trace, name=PROBE if frozen else 'ArmTraveler')
        self.freeze_requested = frozen
        self.stopped = False

    def recv(self):
        kind, raw = super().recv()
        if self.state == 'play' and self.freeze_requested:
            if kind == 51:
                # Freeze before loading the rest of the view. Eviction
                # otherwise captures a different number of fluid ticks.
                command(self, 'tick freeze')
                self.send(13)
            elif kind == 131 and raw == struct.pack('>f?', 20., True):
                self.stopped = True
        return kind, raw

    def settle(self, label):
        if not self.freeze_requested:
            self.phase(label, self.center)
            return
        # No periodic world time arrives on a frozen server. Fence
        # pending updates with two independent command round trips.
        for _ in range(2):
            self.stopped = False
            command(self, 'tick freeze')
            self.send(13)
            self.wait_for(lambda: self.stopped, 'awaiting light updates', 10)
        assert self.batch is None and self.loaded.keys() == window(self.center, self.radius)

    def travel_to(self, label, *args, **kwargs):
        result = super().travel_to(label, *args, **kwargs)
        if label == 'login' and self.freeze_requested:
            self.wait_for(lambda: self.stopped, 'world clock was never frozen', 10)
        return result


def record(host, baseline, i, worker_sky, frozen):
    serial = baseline and not worker_sky
    daylight = worker_sky and not baseline
    label = ('sky-control' if baseline else 'sky-workers') if worker_sky else (
        'serial' if serial else 'workers')
    path = REPORT / f'overworld-{label}-{i}.txt'
    metrics = {}
    with light_world(host, frozen, distance=3, metrics=metrics, serial_light=serial,
                     worker_sky=daylight) as endpoint:
        with path.open('w') as trace, closing(LightVisitor(endpoint, trace, frozen=frozen)) as c:
            def settle(label):
                c.record = []
                c.settle(label)
                c.record = None
                print('snapshot', label, *c.center, file=trace)

            c.travel_to('login')
            settle('spawn')
            c.travel_to('origin', (0, 0), y=66.)
            assert block_state(c.loaded[0, 0], *TARGET) == 0
            c.edit(TARGET, 457, 9099, 1)
            settle('lamp')
            c.edit(TARGET, None, 0, 2)
            settle('clear')
            for name, center in zip(VIEWS[3:], [(-32, -32), (64, 32), (0, 0)], strict=True):
                c.travel_to(name, center)
                settle(name)
            metrics['travel'] = c.stats
    assert metrics['block_light_workers'] is (not serial)
    if worker_sky or 'sky_light_workers' in metrics:
        assert metrics['sky_light_workers'] is daylight
    assert metrics['overworld_us']['total'] > 0 and metrics['stream']['generated'] >= 98
    return path, metrics


def apply_packet(active, kind, data):
    """Apply one decoded play packet. Return one for a visible light update."""
    if kind == 39:
        z, x = struct.unpack('>ii', data)
        del active[x, z]
    elif kind == 47:
        p = struct.unpack('>ii', data[:8])
        assert p not in active
        src = BytesIO(data[8:])
        for _ in range(read_var(src.read)):
            read_var(src.read)
            src.read(read_var(src.read) * 8)
        body = sha256(src.read(read_var(src.read))).hexdigest()
        for _ in range(read_var(src.read)):
            src.read(3)
            read_var(src.read)
            skip_tag(src, src.read(1)[0])
        block, sky = [DARK] * SECTIONS, [DARK] * SECTIONS
        read_light(src, block, sky)
        active[p] = body, block, sky
    elif kind == 50:
        x, tail = signed(data)
        z, tail = signed(tail)
        if (x, z) in active:
            _, block, sky = active[x, z]
            read_light(BytesIO(tail), block, sky)
            return 1
    return 0


def snapshots(path):
    active = {}
    updates = 0
    with path.open() as out:
        for line in out:
            if line.startswith('snapshot '):
                _, name, x, z = line.split()
                assert active.keys() == window((int(x), int(z)), 2)
                yield name, updates, {p: (body, tuple(b), tuple(s)) for p, (body, b, s) in active.items()}
                continue
            if not line.startswith('play '):
                continue
            kind, data = unvar(bytes.fromhex(line.split()[1]))
            updates += apply_packet(active, kind, data)


def lamp(view):
    x, y, z = TARGET
    layer = (y + 80) // 16
    offset = ((y % 16) << 8) + (z << 4) + x
    byte = view[0, 0][1][layer][offset // 2]
    return byte >> (4 * (offset % 2)) & 15


def compare(a, b):
    results = {}
    for left, right in zip(snapshots(a), snapshots(b), strict=True):
        name, before, first = left
        other, after, second = right
        assert name == other and first.keys() == second.keys() and name not in results
        row = dict(updates=[before, after], sections=len(first) * SECTIONS, blocks=0, sky=0, terrain=0, first=[])
        if name in ('lamp', 'clear', 'home'):
            row['lamp'] = [lamp(first), lamp(second)]
        for p, old in first.items():
            new = second[p]
            row['terrain'] += old[0] != new[0]
            for k, mode in enumerate(('blocks', 'sky'), 1):
                for layer, (one, two) in enumerate(zip(old[k], new[k], strict=True)):
                    if one == two:
                        continue
                    for j, (u, v) in enumerate(zip(one, two, strict=True)):
                        if u == v:
                            continue
                        for half in (0, 1):
                            a1, b1 = u >> (4*half) & 15, v >> (4*half) & 15
                            if a1 != b1:
                                row[mode] += 1
                                if len(row['first']) < 5:
                                    n = j*2 + half
                                    pos = (p[0]*16 + n%16, layer*16-80 + (n>>8), p[1]*16 + (n>>4)%16)
                                    row['first'].append((mode, pos, a1, b1))
        results[name] = row
        print(name, row, flush=True)
    assert tuple(results) == VIEWS
    return results


def check(results):
    for name, entry in results.items():
        assert not entry['blocks'] and not entry['sky'] and not entry['terrain'], (name, entry)
    assert results['lamp']['lamp'] == [15, 15]
    assert results['clear']['lamp'] == results['home']['lamp']
    assert max(results['home']['lamp']) < 15


def verify(host, repeats, worker_sky, frozen):
    binary = digest(REPORT.parent / 'bam-arm64')
    modes = ('block_workers', 'both_workers') if worker_sky else ('serial', 'workers')
    out = REPORT / ('overworld-sky.json' if worker_sky else 'overworld-light.json')
    report = dict(binary=binary, runs=[], modes=modes, frozen=frozen)
    for i in range(repeats):
        paths = {baseline: record(host, baseline, i, worker_sky, frozen)
                 for baseline in ((True, False) if i%2 == 0 else (False, True))}
        assert binary == digest(REPORT.parent / 'bam-arm64')
        results = compare(paths[True][0], paths[False][0])
        report['runs'].append({modes[0]: paths[True][1], modes[1]: paths[False][1], 'views': results})
        out.write_text(json.dumps(report, indent=2)+'\n')
        check(results)
    for mode in modes:
        cases = [trial[mode] for trial in report['runs']]
        print(mode, 'median us', {k: median(c['overworld_us'][k] for c in cases)
                                 for k in cases[0]['overworld_us']}, 'peak period us',
              median(c['period_us']['active_max'] for c in cases))
    print('PASS', len(VIEWS) * 49 * SECTIONS * 4096, 'values per channel per run')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument('--host')
    which.add_argument('--traces', nargs=2, type=Path)
    parser.add_argument('--repeat', type=int, choices=(1, 2, 3), default=1)
    parser.add_argument('--worker-sky', action='store_true',
                        help='Compare isolated daylight with worker block light common to both sides')
    parser.add_argument('--before-flow', action='store_true', help='Freeze both worlds at login')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with assertions enabled')
    if args.host:
        verify(args.host, args.repeat, args.worker_sky, args.before_flow)
    else:
        check(compare(*args.traces))
