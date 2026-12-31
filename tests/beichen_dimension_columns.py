#!/usr/bin/env python3
"""Compare decorated Blood columns to the same Java and ARM dimension recordings."""
from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import struct

from anvil import _registries
from beichen import REPORT
from beichen_columns import registry_map, sample
from beichen_dimensions import HOME, NETHER, END, compare_dimensions, decode, opening
from protocol import unvar
from beichen_reference import read_capture
from reference import BUNDLE_DIGEST, digest


WORLDS = [HOME, NETHER, END]


def block_names():
    starts = sorted((record[0], name.removeprefix('minecraft:')) for name, record in _registries()[0].items())
    ids = [base for base, _ in starts]
    return lambda value: starts[bisect_right(ids, value) - 1][1]


def generate(exe, java, reverse, seed=34):
    by_number = {index: name for name, index in _registries()[1].items()}
    names = {k: by_number[v] for k, v in registry_map().items()}
    dimensions = {}
    with TemporaryDirectory(dir=REPORT) as folder:
        for key in WORLDS:
            which = key.split(':')[1]
            expected = java['dimensions'][key]
            ordered = sorted(expected['packets'])
            assert len(ordered) == 49
            def take(path, coordinates):
                return sample(exe, coordinates, Path(folder), path, world=which, seed=seed)
            data = take(which, ordered)
            if reverse:
                other = take(which+'-backward', ordered[::-1])
                if other != data:
                    layers = 24 if key == HOME else 16
                    for pos in ordered:
                        if data[pos] != other[pos]:
                            assert decode(data[pos], names, layers) == decode(other[pos], names, layers), (
                                'Order changed world contents', key, pos)
            dimensions[key] = dict(packets=data, center=expected['center'], elapsed_ms=None)
    return dict(names=names, dimensions=dimensions)


def errors(world, target, generated, name):
    layers = 24 if world == HOME else 16
    first_y = -64 if world == HOME else 0
    cases = Counter()
    examples = []
    for (x, z), raw in target['dimensions'][world]['packets'].items():
        a = decode(raw, target['names'], layers)[0]
        b = decode(generated['dimensions'][world]['packets'][x, z], generated['names'], layers)[0]
        if a == b:
            continue
        for index, (expected, actual) in enumerate(zip(a, b, strict=True)):
            if expected != actual:
                cases[f'{name(expected)} / {name(actual)}'] += 1
                if len(examples) < 5:
                    pos = x*16 + (index & 15), first_y + index//256, z*16 + (index//16 & 15)
                    examples.append(dict(position=pos, expected=expected, actual=actual))
    return dict(total=cases.total(), expected_vs_actual=dict(cases.most_common(25)), first=examples)


def fresh_overworld(arm, trace):
    """Compare only first delivery for the same 49 columns, and audit return changes separately."""
    start = opening(trace)
    area = arm['dimensions'][HOME]
    current = area['packets']
    common = start.keys() & current.keys()
    assert len(common) >= 36 and len(current) == 49
    # Verify the return payload from the very same log before using its
    # initial window. This also rejects a partially overwritten recording.
    active = False
    actual = {}
    with trace.open() as file:
        for line in file:
            if line.startswith('play 55'):
                _, payload = unvar(bytes.fromhex(line.split()[1]))
                _, tail = unvar(payload)
                size, tail = unvar(tail)
                active = tail[:size].decode() == HOME
            elif active and line.startswith('play 2f'):
                _, raw = unvar(bytes.fromhex(line.split()[1]))
                position = struct.unpack('>ii', raw[:8])
                assert position not in actual
                actual[position] = raw
    assert actual == current
    changed = Counter()
    name = block_names()
    for cp in common:
        first = decode(start[cp], arm['names'], 24)[0]
        last = decode(current[cp], arm['names'], 24)[0]
        if first != last:
            for a, b in zip(first, last, strict=True):
                if a != b:
                    changed[name(a)+' / '+name(b)] += 1
        current[cp] = start[cp]
    return dict(revisited=len(common), changes=changed.total(), initial_vs_return=changed)


def report(exe, reverse, arm, require_end, initial=False):
    java = read_capture('dimensions-java')
    before = digest(exe)
    result = generate(exe, java, reverse)
    assert digest(exe) == before
    name = block_names()
    sources = {'java': java}
    summary = dict(exe=before, bundle=BUNDLE_DIGEST, seed=34, both_orders=reverse, comparisons={})
    if arm:
        sources['arm64'] = read_capture('dimensions-arm64')
        summary['server'] = sources['arm64']['binary']
        if initial:
            summary['revisit'] = fresh_overworld(sources['arm64'], REPORT / 'dimensions-arm64.txt')
            print('First delivery mode', summary['revisit'])
    for label, target in sources.items():
        rows = compare_dimensions(target, result)
        summary['comparisons'][label] = rows
        for world, row in rows.items():
            del row['travel_ms']
            row['differences'] = errors(world, target, result, name)
            assert row['differences']['total'] == row['cells'] - row['states']
            print(label, world, 'mismatch count', row['differences']['total'], 'height MAE',
                  row['height_mae'], 'occupied %', row['occupied_percent'], 'exact chunks', row['exact_block_chunks'])
    filename = 'dimension-initial.json' if initial else 'dimension-columns.json'
    (REPORT / filename).write_text(json.dumps(summary, indent=2) + '\n')
    for label, worlds in summary['comparisons'].items():
        for world, row in worlds.items():
            assert row['biomes'] == row['cells'], ('Biome cells', label, world, row['biomes'])
            if label == 'arm64' or (require_end and world == END):
                assert row['exact_block_chunks'] == row['chunks'], (label, world, row['differences'])
                assert row['height_mae'] == 0, (label, world, row['height_mae'])


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, default=REPORT / 'bam_columns-amd64')
    parser.add_argument('--both-orders', action='store_true', help='Generate the same views in reverse')
    parser.add_argument('--check-arm', action='store_true', help='Require identical live ARM state and height packets')
    parser.add_argument('--check-end', action='store_true', help='Require all End states and heights to match Java')
    parser.add_argument('--initial-arm', action='store_true',
                        help='Require exact first-visit ARM generation and report subsequent changes separately')
    args = parser.parse_args()
    if args.initial_arm and args.check_arm:
        parser.error('Use either first-visit or return-visit verification per run')
    report(args.exe.resolve(strict=True), args.both_orders, args.check_arm or args.initial_arm,
           args.check_end, args.initial_arm)
