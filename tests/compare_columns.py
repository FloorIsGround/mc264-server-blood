#!/usr/bin/env python3
"""Compare spawn and travel packet contents against the saved seed 34 reference."""
from argparse import ArgumentParser
from array import array
from collections import Counter
from operator import eq
from pathlib import Path
import json
import struct

from anvil import _registries, read_column
from protocol import unvar
from reference import read_table
from region_transport import DEFAULT
from terrain_report import column


def captured(trace):
    _, biomes = _registries()
    ids = None
    seen = set()
    with trace.open() as packets:
        for line in packets:
            if line.startswith('configuration 07'):
                key, values = read_table(unvar(bytes.fromhex(line.split()[1]))[1])
                if key == 'minecraft:worldgen/biome':
                    ids = [biomes[key] for key in values]
            if not line.startswith('play 2f'):
                continue
            assert ids is not None, 'Missing biome registry'
            data = unvar(bytes.fromhex(line.split()[1]))[1]
            key = struct.unpack('>ii', data[:8])
            if key not in seen:
                seen.add(key)
                yield key, column(data, ids)


def compare(trace, reference=DEFAULT):
    return compare_records(captured(trace), reference)


def compare_records(records, reference=DEFAULT):
    counts = Counter()
    blocks, _ = _registries()
    air = {blocks['minecraft:' + name][1] for name in ('air', 'cave_air', 'void_air')}
    for key, data in records:
        expected = read_column(reference, *key)
        counts['unique_chunks'] += 1
        if expected is None:
            continue
        a, b = expected
        states, biomes = array('H', data['states']), bytes(data['biomes'])
        counts['compared'] += 1
        counts['exact_block_chunks'] += int(a == states)
        counts['exact_biome_chunks'] += int(b == biomes)
        counts['states_matched'] += len(a) if a == states else sum(map(eq, a, states))
        # Avoid counting empty sky as agreement on physical terrain.
        # Keep extra native blocks as a separate measure as well.
        occupied = sum(v not in air for v in a)
        counts['java_non_air'] += occupied
        matches = extra = missing = 0
        if a == states:
            matches = occupied
        else:
            for java, native in zip(a, states, strict=True):
                if java in air:
                    if native not in air:
                        extra += 1
                elif java == native:
                    matches += 1
                elif native in air:
                    missing += 1
        counts['matched_java_non_air'] += matches
        counts['extra_blocks'] += extra
        counts['missing_blocks'] += missing
        counts['biomes_matched'] += len(b) if b == biomes else sum(map(eq, b, biomes))
        counts['cells'] += len(a)
        for index, y in enumerate(data['surface']):
            top = next((k - 64 for k in range(383, -1, -1) if a[index + 256*k] not in air), -65)
            counts['columns'] += 1
            counts['height_matches'] += int(y == top)
            counts['absolute'] += abs(y - top)
            counts['signed'] += y - top
    if not counts['compared']:
        raise ValueError('Trace and reference have no common full columns')
    return dict(non_air_percent=round(100 * counts['matched_java_non_air'] / max(1, counts['java_non_air']), 4),
                occupied_union_percent=round(100 * counts['matched_java_non_air'] /
                                             max(1, counts['java_non_air'] + counts['extra_blocks']), 4),
                mean_height_delta=round(counts.pop('signed') / counts['columns'], 4),
                mean_absolute_height_delta=round(counts.pop('absolute') / counts['columns'], 4),
                **counts)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    parser.add_argument('--reference', type=Path, default=DEFAULT)
    parser.add_argument('--exact', action='store_true')
    args = parser.parse_args()
    summary = compare(args.trace, args.reference)
    print(json.dumps(summary, indent=2))
    if args.exact:
        assert summary['compared'] == summary['exact_block_chunks'] == summary['exact_biome_chunks']
        assert summary['height_matches'] == summary['columns']
