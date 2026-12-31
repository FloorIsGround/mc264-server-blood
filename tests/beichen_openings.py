#!/usr/bin/env python3
"""Compare common first-view chunks and report the blocks beneath each global spawn."""
from argparse import ArgumentParser
from collections import Counter
from operator import eq
from pathlib import Path
import json

from anvil import _registries
from beichen import REPORT
from beichen_arrival import default_spawn
from beichen_dimensions import decode, opening
from beichen_dimension_columns import block_names
from beichen_reference import read_capture
from beichen_seeds import ROUTES
from reference import BUNDLE_DIGEST, digest


def sample(seed, label):
    base = f'sweep-{seed}-{label}'
    trace = REPORT / (base+'.txt')
    source = read_capture(base)
    assert source['seed'] == ROUTES[seed][0]
    return dict(packets=opening(trace), names=source['names'], spawn=default_spawn(trace),
                source=source['binary'] if label == 'arm64' else BUNDLE_DIGEST, trace=digest(trace))


def below(data, position, name):
    x, y, z, _, _ = position
    raw = data['packets'].get((x//16, z//16))
    if raw is None:
        return None
    states, _, height = decode(raw, data['names'], 24)
    col = x%16 + 16*(z%16)
    feet = height[col]-64
    profile = {}
    for h in range(max(min(y, feet)-4, -64), min(max(y, feet)+4, 320)):
        state = states[(h+64)*256+col]
        if state:
            profile[h] = name(state)
    return dict(top=feet, profile=profile)


def compare(key):
    name = block_names()
    a, b = sample(key, 'java'), sample(key, 'arm64')
    shared = sorted(a['packets'].keys() & b['packets'].keys())
    assert shared, 'First windows do not intersect'
    blocks, _ = _registries()
    empty = {blocks['minecraft:'+k][1] for k in ('air', 'cave_air', 'void_air')}
    different = Counter()
    union = heights = biome = cells = exact = 0
    for p in shared:
        first, left, ah = decode(a['packets'][p], a['names'], 24)
        second, right, bh = decode(b['packets'][p], b['names'], 24)
        exact += first == second
        biome += sum(map(eq, left, right))
        heights += sum(abs(u-v) for u, v in zip(ah, bh, strict=True))
        cells += len(first)
        for u, v in zip(first, second, strict=True):
            if u not in empty or v not in empty:
                union += 1
                if u != v:
                    different[name(u)+' / '+name(v)] += 1
    total = different.total()
    return dict(seed=ROUTES[key][0], server=b['source'], bundle=a['source'],
                spawn=dict(java=a['spawn'], arm64=b['spawn']), surfaces=dict(
                    java=below(a, a['spawn'], name), arm64_at_java=below(b, a['spawn'], name),
                    arm64=below(b, b['spawn'], name)),
                compared=len(shared), exact=exact, common_occupied_percent=round(100*(union-total)/union, 5),
                occupied_union=union, cells=cells, biomes=biome, mismatches=total,
                height_mae=round(heights/(len(shared)*256), 5), common=dict(different.most_common(20)),
                traces=dict(java=a['trace'], arm64=b['trace']))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--strict', action='store_true', help='Require the full global spawn to match')
    args = parser.parse_args()
    results = {key: compare(key) for key in ROUTES}
    assert len({row['server'] for row in results.values()}) == 1
    (REPORT/'first-views.json').write_text(json.dumps(results, indent=2)+'\n')
    failures = []
    for key, row in results.items():
        different = row['cells'] - row['biomes']
        print(key, 'common chunks', row['compared'], 'occupied %', row['common_occupied_percent'],
              'height MAE', row['height_mae'], 'biome differences', different, 'spawn', row['spawn'])
        if different:
            failures.append((key, 'biome differences', different))
        if args.strict and row['spawn']['java'] != row['spawn']['arm64']:
            failures.append((key, 'spawn', row['spawn']))
    if failures:
        raise AssertionError(failures)
