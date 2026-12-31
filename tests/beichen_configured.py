#!/usr/bin/env python3
"""Compare configured features on identical synthetic surfaces. Check states, positions and RNG."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path


def read(path):
    result = {}
    for line in path.read_text().splitlines():
        if 'feature minecraft:' not in line:
            continue
        feature, seed, ok, end, *data = line.partition('feature minecraft:')[2].split()
        voxels = {}
        for item in data:
            x, y, z, state = map(int, item.split(','))
            assert (x,y,z) not in voxels
            voxels[x,y,z] = state
        assert (feature, seed) not in result and ok in ('true','false')
        result[feature,seed] = ok, int(end), voxels
    return result


def placements(java, native, reefs):
    ref,test = read(java),read(native)
    assert ref.keys()==test.keys()
    if reefs:
        assert set(ref)=={('warm_ocean_vegetation',str(i)) for i in range(1,257)}
    else:
        assert len(ref)==2048 and len({k for k,_ in ref})==48
        assert sum(k.startswith('ice_cave_ore_') for k,_ in ref)==512
    totals = Counter()
    bad = Counter()
    for key,(ok,r,cells) in ref.items():
        accepted,end,writes=test[key]
        totals.update(success=accepted==ok, rng=end==r, placements=writes==cells, changes=len(cells),
                      same=sum(writes.get(pos)==state for pos,state in cells.items()))
        if (accepted,end,writes)!=(ok,r,cells):
            if not bad[key[0]]:
                print(key, (ok,r,len(cells)),(accepted,end,len(writes)),
                      sorted(cells.items()^writes.items())[:3])
            bad[key[0]]+=1
    print('Reef checks' if reefs else 'Ore checks',dict(totals),dict(bad))
    assert not bad


def compare(java, native, require=()):
    a, b = read(java), read(native)
    assert len(a)==96 and a.keys()==b.keys(), (len(a),len(b),sorted(a.keys()^b.keys())[:3])
    print('Feature                       OK RNG all   Java Blood   same')
    exact = set()
    for key in sorted({k for k,_ in a}):
        totals = Counter()
        for seed in ('1','34','88','1234'):
            x, r, cells = a[key,seed]
            y, s, other = b[key,seed]
            totals.update(ok=x==y, rng=r==s, all=cells==other, java=len(cells), native=len(other),
                          same=sum(other.get(p)==state for p,state in cells.items()))
        print(f'{key:29s}',*(f'{totals[k]:3d}' for k in ('ok','rng','all')),
              *(f'{totals[k]:5d}' for k in ('java','native','same')))
        if totals['ok']==totals['rng']==totals['all']==4:
            exact.add(key)
    bad = set(require)-exact
    if bad:
        raise AssertionError('Feature mismatch: '+', '.join(sorted(bad)))
    return exact


if __name__=='__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('java', type=Path)
    p.add_argument('native', type=Path)
    p.add_argument('--require',nargs='+',default=[])
    group=p.add_mutually_exclusive_group()
    group.add_argument('--ores',action='store_true')
    group.add_argument('--reefs',action='store_true')
    args = p.parse_args()
    if not __debug__:
        p.error('Use assertions')
    if args.ores or args.reefs:
        placements(args.java,args.native,args.reefs)
    else:
        compare(args.java,args.native,args.require)
