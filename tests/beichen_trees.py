#!/usr/bin/env python3
"""Compare paired flat-site tree trials by family, geometry, state and random endpoint."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from beichen_dimension_columns import block_names


def read(path):
    result = {}
    for line in path.read_text().splitlines():
        if 'tree minecraft:' not in line:
            continue
        tree, seed, ok, end, *data = line.partition('tree minecraft:')[2].split()
        voxels = {}
        for item in data:
            x, y, z, state = map(int, item.split(','))
            voxels[x, y, z] = state
        assert (tree, seed) not in result
        result[tree, seed] = ok, end, voxels
    return result


def skeleton(positions, name):
    result = {}
    for pos, state in positions.items():
        block = name(state)
        if block.endswith(('_log', '_leaves', '_stem', '_roots', '_wood')) or block in ('bee_nest','creaking_heart'):
            result[pos] = block
    return result


def compare(java, blood):
    a, b = read(java), read(blood)
    assert len(a) == 204 and a.keys() == b.keys(), (len(a),len(b),list(a.keys()^b.keys())[:3])
    name = block_names()
    totals = Counter()
    for tree in sorted(set(k[0] for k in a)):
        matches = Counter()
        for seed in ('1','34','88','1234'):
            ok, rng, av = a[tree, seed]
            other, saved, bv = b[tree, seed]
            aa, bb = skeleton(av, name), skeleton(bv, name)
            matches.update(success=int(ok == other), rng=int(rng == saved), full=int(av == bv),
                           shape=int(aa == bb), java=len(aa), native=len(bb),
                           same=sum(aa[k] == bb.get(k) for k in aa))
        totals.update(matches)
        print(f"{tree:34s}", *(matches[k] for k in ('success','rng','full','shape','java','native','same')))
    print('Tests', len(a), dict(totals))
    return totals


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('java', type=Path)
    p.add_argument('native', type=Path)
    p.add_argument('--check', action='store_true', help='Require all 204 placements, block states and random endpoints')
    args = p.parse_args()
    print('Tree                               ok rng full shape Java native common')
    if not __debug__:
        p.error('Run with assertions enabled')
    totals = compare(args.java, args.native)
    if args.check:
        assert all(totals[k] == 204 for k in ('success', 'rng', 'full', 'shape')), totals
