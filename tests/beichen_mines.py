#!/usr/bin/env python3
"""Compare only voxels inside full and neighboring Java mineshaft starts."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import struct

from anvil import _registries, read_column, read_record
from beichen import REPORT
from beichen_columns import registry_map, sample
from reference import digest
from region_transport import DEFAULT
from terrain_report import column


def footprint(folder, radius):
    names = ('minecraft:mineshaft', 'minecraft:mineshaft_mesa')
    roots = set()
    for z in range(-radius, radius + 1):
        for x in range(-radius, radius + 1):
            record = read_record(folder, x, z)
            if not record or record.get('status') != 'minecraft:full':
                continue
            structures = record['structures']
            for name in names:
                if name in structures['starts']:
                    roots.add((name, x, z))
                for rz, rx in struct.iter_unpack('>ii', structures['References'].get(name, b'')):
                    assert abs(rx - x) <= 8 and abs(rz - z) <= 8
                    roots.add((name, rx, rz))
    cells = defaultdict(dict)
    boxes = []
    for name, rx, rz in sorted(roots):
        root = read_record(folder, rx, rz)
        start = root['structures']['starts'][name]
        assert (start['ChunkX'], start['ChunkZ']) == (rx, rz)
        for piece in start['Children']:
            x0, y0, z0, x1, y1, z1 = struct.unpack('>6i', piece['BB'])
            assert 0 <= x1 - x0 <= 64 and 0 <= z1 - z0 <= 64
            assert -64 <= y0 <= y1 < 320
            lower, upper = -16 * radius, 16 * (radius + 1)
            if x0 >= upper or z0 >= upper or x1 < lower or z1 < lower:
                continue
            boxes.append((rx, rz, piece['id']))
            for z in range(max(lower, z0), min(upper, z1+1)):
                for x in range(max(lower, x0), min(upper, x1+1)):
                    records = cells[x // 16, z // 16]
                    for y in range(y0, y1+1):
                        offset = ((y + 64) << 8) | ((z & 15) << 4) | (x & 15)
                        records[offset] = piece['id'].removeprefix('minecraft:')
    if not cells:
        raise ValueError('No mineshaft references in this area')
    return cells, boxes


def names_by_state():
    result = {}
    for name, (first, _, props) in _registries()[0].items():
        n = 1
        for _, choices in props.values():
            n *= len(choices)
        for i in range(first, first+n):
            result[i] = name.removeprefix('minecraft:')
    return result


def analyze(exe, cells, boxes, folder=DEFAULT):
    mapping, names = registry_map(), names_by_state()
    with TemporaryDirectory(dir=REPORT) as tmp:
        values = sample(exe, sorted(cells), Path(tmp), 'mine')
    matches, expected, placed, mistakes = Counter(), Counter(), Counter(), Counter()
    exact, total, by_chunk = Counter(), Counter(), Counter()
    samples = []
    for key, packet in values.items():
        native = column(packet, mapping)['states']
        java = read_column(folder, *key)[0]
        for i, kind in sorted(cells[key].items()):
            actual, goal = names[native[i]], names[java[i]]
            expected[goal] += 1
            placed[actual] += 1
            total[kind] += 1
            if java[i] == native[i]:
                matches[goal] += 1
                exact[kind] += 1
            else:
                by_chunk[str(key)] += 1
                mistakes[goal + ' / ' + actual] += 1
                if len(samples) < 24:
                    x, y, z = 16 * key[0] + (i & 15), (i >> 8) - 64, 16 * key[1] + ((i >> 4) & 15)
                    samples.append([x, y, z, kind, goal, java[i], actual, native[i]])
    return dict(binary=digest(exe), starts=len({(x, z) for x, z, _ in boxes}),
                chunks=len(cells), pieces=len(boxes), cells=total.total(), exact_states=matches.total(),
                percent=round(100 * matches.total()/total.total(), 4),
                parts={key: [exact[key], n] for key, n in total.most_common()},
                states={key: [matches[key], n, placed[key]] for key, n in expected.most_common()},
                mismatches=dict(mistakes.most_common(30)), worst=dict(by_chunk.most_common(10)), first=samples)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, default=REPORT / 'bam_columns-amd64')
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--radius', type=int, default=10, choices=range(1, 11))
    args = parser.parse_args()
    areas, pieces = footprint(DEFAULT, args.radius)
    result = analyze(args.exe.resolve(strict=True), areas, pieces)
    if args.baseline:
        baseline = analyze(args.baseline.resolve(strict=True), areas, pieces)
        result['baseline'] = {k: baseline[k] for k in ('binary', 'exact_states', 'percent', 'parts')}
    print(json.dumps(result, indent=2))
    if args.radius == 10:
        assert (result['starts'], result['chunks'], result['pieces'], result['cells']) == (5, 73, 158, 18604)
    if args.baseline:
        assert result['exact_states'] > baseline['exact_states']
