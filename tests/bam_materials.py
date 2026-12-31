#!/usr/bin/env python3
"""Resolve exact state matches by block for native delivery and a second Java traversal."""
from argparse import ArgumentParser
from collections import Counter
from io import BytesIO
from pathlib import Path
import json

from beichen_dimension_columns import block_names
from beichen_generation_trace import read_view
from protocol import read_var
from reference import BUNDLE_DIGEST
from terrain_report import palette


def sections(packet, count):
    # Compare the block states in client packets. Skip heights and biomes,
    # which have their own independent checks in the traversal report.
    source = BytesIO(packet)
    source.seek(8)
    for _ in range(read_var(source.read)):
        read_var(source.read)
        length = read_var(source.read)
        assert length == 37
        source.seek(8*length, 1)
    data = BytesIO(source.read(read_var(source.read)))
    for _ in range(count):
        data.seek(4, 1)
        yield palette(data, False)
        bits = data.read(1)[0]
        if not bits:
            read_var(data.read)
        else:
            if bits <= 8:
                for _ in range(read_var(data.read)):
                    read_var(data.read)
            per = 64 // bits
            data.seek(8*((4096 + per - 1)//per), 1)
    assert data.tell() == len(data.getbuffer())


def differences(a, b, count):
    population, missing, added = Counter(), Counter(), Counter()
    for pos, raw in a.items():
        for left, right in zip(sections(raw, count), sections(b[pos], count), strict=True):
            if left[0] == left[-1] and left.count(left[0]) == 4096:
                population[left[0]] += 4096
            else:
                population.update(left)
            if left != right:
                for x, y in zip(left, right, strict=True):
                    if x != y:
                        missing[x] += 1
                        added[y] += 1
    return population, missing, added


def merge(into, key, values):
    row = into.setdefault(key, [0] * len(values))
    for i, value in enumerate(values):
        row[i] += value


def compare(a, b, native, pair):
    report = json.loads((native/'summary.json').read_bytes())
    check = json.loads(pair.read_bytes())['report']
    seed = report['seed']
    assert report['bundle'] == check['bundle'] == BUNDLE_DIGEST
    assert report['binary'] == check['binary'] and seed == check['seed']
    plan = json.loads((a/'targets.json').read_bytes())
    assert a.resolve() != b.resolve() and plan == json.loads((b/'targets.json').read_bytes())
    assert len(plan) == 67 and plan.keys() == report['sites'].keys() == check['sites'].keys()
    kinds, total = block_names(), {}
    for index, (label, (batch, *pos)) in enumerate(plan.items()):
        sample = report['sites'][label]
        assert sample['point'] == pos == check['sites'][label]['point']
        first, _, left = read_view(a/batch, *pos)
        second, _, right = read_view(b/batch, *pos)
        assert first == second == seed and left['packets'].keys() == right['packets'].keys()
        assert len(left['packets']) == 49
        count = 24 if pos[0] == 'minecraft:overworld' else 16
        hist, missing, added = differences(left['packets'], right['packets'], count)
        assert sum(missing.values()) == check['sites'][label]['pair']['differences']
        assert sum(hist.values()) == 49*count*4096
        reference = Counter()
        control = Counter()
        surplus = Counter()
        for k, n in hist.items():
            reference[kinds(k)] += n
        for k, n in missing.items():
            control[kinds(k)] += n
        for k, n in added.items():
            surplus[kinds(k)] += n
        material = sample['packets']['blocks']
        assert dict(reference) == {k:v[0] for k,v in material.items() if v[0]}, (label, seed)
        for k in sorted(material.keys() | surplus.keys()):
            n, other, exact = material.get(k, (0,0,0))
            merge(total, k, (n, other, exact, n-control[k]+surplus[k], n-control[k]))
        if (index+1)%15 == 0:
            print('Compared', seed, index+1, 'views', flush=True)
    return seed, report['binary'], total


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('output', type=Path)
    p.add_argument('--group', action='append', required=True, type=Path, nargs=4,
                   metavar=('JAVA', 'REPEAT', 'NATIVE', 'PAIR_REPORT'))
    a = p.parse_args()
    if not __debug__ or a.output.exists():
        p.error('Use assertions and a new output file')
    totals, seeds, hashes = {}, {}, set()
    for group in a.group:
        seed, binary, rows = compare(*group)
        assert seed not in seeds
        hashes.add(binary)
        seeds[seed] = rows
        for key, values in rows.items():
            merge(totals, key, values)
        print('Confirmed', seed, len(rows), 'block names', flush=True)
    assert len(hashes) == 1
    columns = ['java', 'native', 'native_exact', 'java_repeat', 'java_repeat_exact']
    with a.output.open('x') as out:
        json.dump(dict(bundle=BUNDLE_DIGEST, binary=hashes.pop(), columns=columns,
                       totals=totals, seeds=seeds), out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    main()
