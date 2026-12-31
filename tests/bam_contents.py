#!/usr/bin/env python3
"""Recheck native marker streams against fresh 779 generation and later saved inventories."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import json
import struct

from beichen_generation_trace import key, terrain
from beichen_stage_diff import inventory_at, read_native
from reference import BUNDLE_DIGEST, digest


def audit_window(archive, trace, name, location, stamp):
    dim, cx, cz = location
    label = key(dim,cx,cz)
    path = archive/label
    stage = json.loads(path.with_suffix('.json').read_bytes())
    assert stage['region']==location and stage['binary']==stamp and stage['bundle']==BUNDLE_DIGEST
    assert stage['replay']==dict(sampled=49,mismatch=0)
    order = [tuple(k) for k in stage['order']]
    assert order==list(struct.iter_unpack('>ii',path.with_suffix('.keys').read_bytes()))
    interior = {(cx+x,cz+z) for x in range(-3,4) for z in range(-3,4)}
    assert interior.issubset(order)
    markers = []
    low = -64 if dim=='minecraft:overworld' else 0
    with path.with_suffix('.raw').open('rb') as data:
        bare, _, final = read_native(data,order,98304 if low else 65536,markers=markers)
    del bare
    values = inventory_at(trace,label,markers,final,low,interior)
    if 'initial' not in values:
        raise ValueError(f'{name} needs a pre-tick capture made with --history')
    for (x,y,z),table,seed,block in values['initial']['overwritten']:
        p = x>>4,z>>4
        cell = (y-low)*256+(z&15)*16+(x&15)
        # Independently confirm the reported overwrite in the finished Java column.
        if terrain(trace/(key(dim,*p)+'.complete'))[cell]!=final[p][cell]:
            raise ValueError(f'{table} overwrite at {(x,y,z)} differs from Java')
    return values


def audit(reference, archive, binary):
    plan = json.loads((reference/'targets.json').read_bytes())
    report = json.loads((archive/'summary.json').read_bytes())
    assert report['history'] and report['bundle']==BUNDLE_DIGEST and report['binary']==binary
    assert len(plan)==67 and plan.keys()==report['sites'].keys()
    for part in {coords[0] for coords in plan.values()}:
        header = json.loads((reference/part/'index.json').read_bytes())
        assert header['bundle']==BUNDLE_DIGEST and header['history'] and header['seed']==report['seed']
    counts = Counter()
    observed = {}
    for name,(part,*point) in plan.items():
        assert report['sites'][name]['point']==point
        data = audit_window(archive,reference/part,name,point,binary)
        observed[name] = data
        counts['views'] += 1
        for prefix,row in [('fresh',data['initial']),('saved',data)]:
            for field in ['java','native','matched','nests']:
                counts[prefix+'_'+field] += row[field]
            counts[prefix+'_nest_errors'] += len(row['nest_mismatches'])
        counts['overwritten'] += len(data['initial']['overwritten'])
        for actor,rows in data['entities'].items():
            counts[actor+'_java'] += rows['java']
            counts[actor+'_native'] += rows['native']
            counts[actor+'_exact'] += rows['java']-len(rows['missing'])
            if actor=='chest_minecart':
                # Log vertical motion between generation and shutdown separately.
                remaining = Counter((x,z,seed) for x,y,z,seed in rows['extra'])
                for x,y,z,seed in rows['missing']:
                    if remaining[x,z,seed]:
                        remaining[x,z,seed]-=1
                        counts['cart_y_only']+=1
    print(report['seed'],dict(counts),flush=True)
    return report['seed'],counts,observed


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--exe',type=Path,required=True)
    p.add_argument('--pair',nargs=2,type=Path,metavar=('REFERENCE','SURVEY'),action='append',required=True)
    p.add_argument('--check',action='store_true')
    p.add_argument('output',type=Path)
    args = p.parse_args()
    if not __debug__ or args.output.exists():
        p.error('Use assertions and a new report file')
    stamp = digest(args.exe)
    totals = Counter()
    seeds = {}
    for pair in args.pair:
        seed,counts,detail = audit(*pair,stamp)
        assert seed not in seeds
        totals.update(counts)
        seeds[seed] = dict(totals=counts,sites=detail)
    assert digest(args.exe)==stamp
    with args.output.open('x') as f:
        json.dump(dict(binary=stamp,bundle=BUNDLE_DIGEST,totals=totals,seeds=seeds),f,indent=2)
        f.write('\n')
    print('Combined',dict(totals))
    if args.check:
        assert totals['fresh_matched']==totals['fresh_native']==totals['fresh_java']
        assert totals['fresh_nest_errors']==0
        assert totals['end_crystal_java']==totals['end_crystal_native']==totals['end_crystal_exact']
        assert totals['chest_minecart_java']==totals['chest_minecart_native']==(
            totals['chest_minecart_exact']+totals['cart_y_only'])


if __name__=='__main__':
    main()
