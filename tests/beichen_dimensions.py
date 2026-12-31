#!/usr/bin/env python3
"""Compare travel into both secondary dimensions using stock command and chunk packets."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from time import monotonic
from operator import eq
import json
import struct

from anvil import _registries
from beichen import REPORT, candidate, fixture
from beichen_arrival import Arrival, compare_respawns, default_spawn
from beichen_reference import read_capture, write_capture, write_test_operator
from protocol import read_var, unvar, window
from reference import BUNDLE_DIGEST, PROBE, Observer, digest, vanilla
from terrain_report import palette, unpack
from travel import command


NETHER = 'minecraft:the_nether'
END = 'minecraft:the_end'
HOME = 'minecraft:overworld'
SPOTS = [(NETHER, -1, 154, -1), (END, 100, 154, 0), (HOME, 0, 154, 0)]


class Visitor(Observer):
    def __init__(self, address, trace):
        super().__init__(address, trace)
        self.world = HOME
        self.respawns = []
        self.feedback = []
        self.readiness = Arrival()
        self.waiting_loaded = False

    def recv(self):
        kind, data = super().recv()
        if self.state != 'play':
            return kind, data
        self.readiness.packet(kind, data)
        if kind == 85:
            self.waiting_loaded = True
            assert self.batch is None
            dim_id, rest = unvar(data)
            n, rest = unvar(rest)
            self.world = rest[:n].decode()
            dimension_type = self.tables['minecraft:dimension_type'][dim_id]
            assert dimension_type == self.world, (self.world, dimension_type)
            self.respawns.append(self.world)
            self.loaded.clear()
            self.center = self.pos = None
        if kind == 125:
            self.feedback.append(data[:180])
        return kind, data

    def observe(self):
        kind = super().observe()
        if self.waiting_loaded and self.readiness.pending is None and self.batch is None and self.center in self.loaded:
            self.send(44)
            self.waiting_loaded = False
        return kind

    def visit(self, dest, console):
        world, x, y, z = dest
        center = x // 16, z // 16
        goal = x + .5, float(y), z + .5
        target = window(center, 2)
        old = len(self.respawns)
        raw = f'execute in {world} run tp {PROBE} {goal[0]} {y} {goal[2]}'
        self.feedback.clear()
        t0 = monotonic()
        if console is None:
            command(self, raw)
            self.send(13)
        else:
            console(raw)
        while True:
            self.observe()
            if len(self.respawns) > old and self.pos == goal and self.center == center:
                if self.batch is None and self.loaded.keys() == target:
                    break
            if monotonic() - t0 > (70 if self.world == world else 15):
                raise AssertionError((raw, self.world, self.pos, self.center, len(self.loaded),
                                      self.respawns, self.feedback[-1:]))
        assert self.world == world and len(self.respawns) == old + 1
        ms = round(1000*(monotonic() - t0), 2)
        print('Entered', world, center, len(self.loaded), 'chunks', ms, 'ms', flush=True)
        return dict(packets=dict(self.loaded), elapsed_ms=ms, center=center)


def capture_dimensions(endpoint, console, label):
    with (REPORT / f'dimensions-{label}.txt').open('w') as out, closing(Visitor(endpoint, out)) as c:
        c.login()
        c.phase('initial Overworld')
        records = {dest[0]: c.visit(dest, console) for dest in SPOTS}
        assert c.respawns == [dest[0] for dest in SPOTS]
        return dict(dimensions=records, names=c.tables['minecraft:worldgen/biome'])


def opening(path):
    packets = {}
    with path.open() as data:
        for line in data:
            if line.startswith('play 55'):
                break
            if line.startswith('play 2f'):
                _, raw = unvar(bytes.fromhex(line.split()[1]))
                pos = struct.unpack('>ii', raw[:8])
                assert pos not in packets
                packets[pos] = raw
    assert len(packets) == 49
    return packets


def decode(data, names, count):
    src = BytesIO(data[8:])
    heights = {}
    for _ in range(read_var(src.read)):
        kind = read_var(src.read)
        assert read_var(src.read) == 37
        heights[kind] = unpack(src, 256, 9)
    assert {1, 4, 5}.issubset(heights)
    body = BytesIO(src.read(read_var(src.read)))
    states, biomes = [], []
    for _ in range(count):
        solid, liquid = struct.unpack('>HH', body.read(4))
        assert 0 <= liquid <= solid <= 4096
        states += palette(body, False)
        biomes += [names[i] for i in palette(body, True)]
    assert not body.read()
    return states, biomes, heights[1]


def compare_dimensions(official, server):
    blocks, _ = _registries()
    air = {blocks['minecraft:'+k][1] for k in ('air', 'cave_air', 'void_air')}
    result = {}
    for world in [NETHER, END, HOME]:
        count = 24 if world == HOME else 16
        a, b = (src['dimensions'][world] for src in (official, server))
        assert a['center'] == b['center'] and a['packets'].keys() == b['packets'].keys()
        cells = terrain = exact = occupied = matching = biome = delta = 0
        for pos in sorted(a['packets']):
            ja, jb, jy = decode(a['packets'][pos], official['names'], count)
            ba, bb, by = decode(b['packets'][pos], server['names'], count)
            assert len(ja) == len(ba) == 4096*count
            cells += len(ja)
            exact += ja == ba
            terrain += sum(map(eq, ja, ba))
            biome += sum(map(eq, jb, bb))
            for j, k in zip(ja, ba, strict=True):
                if j not in air or k not in air:
                    occupied += 1
                    matching += j == k
            delta += sum(abs(x-y) for x, y in zip(jy, by, strict=True))
        result[world] = dict(chunks=len(a['packets']), cells=cells, states=terrain,
                             exact_block_chunks=exact, occupied_union=occupied, exact_occupied=matching,
                             occupied_percent=round(100 * matching / max(1, occupied), 4),
                             biomes=biome, height_mae=round(delta/(len(a['packets'])*256), 4),
                             travel_ms=b['elapsed_ms'])
    return result


def test_native(host, workers):
    if not host or host.startswith('-'):
        raise ValueError('Invalid SSH destination')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    binary = digest(REPORT.parent / 'bam-arm64')
    metrics = {}
    with fixture(ssh, full=True) as directory:
        write_test_operator(ssh, directory[0])
        with candidate(host, 'vanilla', 4, 3, full=True, reuse=directory, metrics=metrics,
                       workers=workers) as endpoint:
            data = capture_dimensions(endpoint, None, 'arm64')
    assert binary == digest(REPORT.parent / 'bam-arm64')
    data.update(binary=binary, metrics=metrics)
    write_capture('dimensions-arm64', data)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--reference', action='store_true')
    parser.add_argument('--host')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--compare', action='store_true')
    parser.add_argument('--check-biomes', action='store_true')
    parser.add_argument('--check-arrivals', action='store_true', help='Compare global spawn and all respawn fields')
    args = parser.parse_args()
    if args.reference:
        with vanilla() as server:
            official = capture_dimensions(*server, 'java')
            write_capture('dimensions-java', official)
    if args.host:
        test_native(args.host, args.workers)
    if args.compare or args.check_biomes:
        arm = read_capture('dimensions-arm64')
        compared = compare_dimensions(read_capture('dimensions-java'), arm)
        report = dict(terrain=compared, binary=arm['binary'], metrics=arm['metrics'], source=BUNDLE_DIGEST)
        (REPORT / 'dimensions.json').write_text(json.dumps(report, indent=2) + '\n')
        for name, row in compared.items():
            print(name, row)
        if args.check_biomes:
            assert all(r['biomes'] == r['cells'] for r in compared.values())
    if args.check_arrivals:
        java, arm = (REPORT / f'dimensions-{name}.txt' for name in ('java', 'arm64'))
        compare_respawns(java, arm, len(SPOTS))
        assert default_spawn(java) == default_spawn(arm), (default_spawn(java), default_spawn(arm))
    if not (args.reference or args.host or args.compare or args.check_biomes or args.check_arrivals):
        parser.error('Choose --reference, --host, or --compare')
