#!/usr/bin/env python3
"""Compare two independent Java traversals with a measured native client run.

A report is a seed, not an average across biomes. Count exact states at the
same coordinates and report decoration order separately from the live pool.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import json

from anvil import _registries
from beichen_dimensions import HOME, decode
from beichen_generation_trace import read_view
from reference import BUNDLE_DIGEST


def pair(first, second, dim, x, z, air):
    a,names,left = read_view(first,dim,x,z)
    b,lookup,right = read_view(second,dim,x,z)
    assert a==b and left['packets'].keys()==right['packets'].keys() and len(left['packets'])==49
    return volume(dim, left, names, right, lookup, air)


def volume(dim, left, names, right, lookup, air):
    """Compare captured or generated packets including all block properties."""
    assert left['packets'] and left['packets'].keys() == right['packets'].keys()
    sections = 24 if dim==HOME else 16
    result=Counter()
    for pos,raw in left['packets'].items():
        one,bio,levels=decode(raw,names,sections)
        two,biomes,heights=decode(right['packets'][pos],lookup,sections)
        assert len(one)==len(two)==sections*4096
        result['cells']+=len(one)
        result['chunks']+=1
        result['exact_biome_chunks']+=bio==biomes
        result['absolute_height_error']+=sum(abs(i-j) for i,j in zip(levels,heights,strict=True))
        result['exact_chunks']+=one==two
        filled=len(one)-sum(one.count(i) for i in air)
        matches=union=filled
        if one!=two:
            for start in range(0,len(one),4096):
                lhs=one[start:start+4096]
                rhs=two[start:start+4096]
                if lhs==rhs:
                    continue
                for j,k in zip(lhs,rhs,strict=True):
                    if j==k:
                        continue
                    result['differences']+=1
                    if j not in air:
                        matches-=1
                    elif k not in air:
                        union+=1
        result['occupied_matches']+=matches
        result['occupied_union']+=union
    return result


def stats(rows):
    result={key:sum(r.get(key,0) for r in rows) for key in
            ('cells','chunks','exact_biome_chunks','absolute_height_error','exact_chunks',
             'differences','occupied_matches','occupied_union')}
    assert result['cells'] and result['occupied_union']
    result['occupied_percent']=100*result['occupied_matches']/result['occupied_union']
    result['height_mae']=result['absolute_height_error']/(result['chunks']*256)
    return result


def measure(a,b,snapshot):
    report=json.loads((snapshot/'summary.json').read_bytes())
    assert report['bundle']==BUNDLE_DIGEST and report['history']
    plan=json.loads((a/'targets.json').read_bytes())
    assert len(plan)==67 and plan==json.loads((b/'targets.json').read_bytes())
    assert plan.keys()==report['sites'].keys() and a.resolve()!=b.resolve()
    for batch in {r[0]for r in plan.values()}:
        for root in [a,b]:
            meta=json.loads((root/batch/'index.json').read_bytes())
            assert meta['seed']==report['seed'] and meta['bundle']==BUNDLE_DIGEST and meta['history']
    registry=_registries()[0]
    air={registry['minecraft:'+k][1] for k in ('air','void_air','cave_air')}
    sites={}
    for label,(batch,dim,x,z) in plan.items():
        sample=report['sites'][label]
        assert sample['point']==[dim,x,z]
        native=sample['packets']
        obs=sample['stages']
        control=pair(a/batch,b/batch,dim,x,z,air)
        assert control['cells']==native['cells'] and control['chunks']==native['chunks']==49
        assert obs['replay']['sampled']==49 and obs['replay']['mismatch']==0
        sites[label]=dict(point=sample['point'],pair=stats([control]),native=stats([native]),
                          bare=obs['bare'],ordered=obs['ordered'],earlier=obs['prior_owners'])
        print(label,control['differences'],native['differences'],obs['ordered'],flush=True)
    return dict(binary=report['binary'],seed=report['seed'],bundle=report['bundle'],sites=sites)


def totals(reports):
    assert len({r['seed']for r in reports})==len(reports)
    assert len({r['binary']for r in reports})==1
    groups=defaultdict(list)
    for r in reports:
        for label,item in r['sites'].items():
            groups[item['point'][0]].append(item)
            groups['all'].append(item)
    result={}
    for key,items in groups.items():
        rows={field:stats([s[field] for s in items]) for field in ('pair','native')}
        rows['stages']=dict(views=len(items),noise_cells=sum(s['pair']['cells']//49*81 for s in items),
                            bare=sum(s['bare']for s in items),ordered=sum(s['ordered']for s in items),
                            earlier=sum(s['earlier']for s in items))
        result[key]=rows
    return result


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--measure',nargs=3,metavar=('REFERENCE','REPEAT','SURVEY'),type=Path)
    parser.add_argument('--merge',nargs='+',type=Path)
    args=parser.parse_args()
    if not __debug__ or bool(args.measure)==bool(args.merge) or args.output.exists():
        parser.error('Choose one operation and a new output, with assertions enabled')
    reports=([measure(*args.measure)] if args.measure else
             [json.loads(p.read_bytes())['report'] for p in args.merge])
    summary=totals(reports)
    print('All dimensions',summary['all'])
    value={'totals':summary,'report':reports[0]} if args.measure else {
        'totals':summary,'seeds':[r['seed'] for r in reports],'binary':reports[0]['binary'],
        'bundle':BUNDLE_DIGEST}
    with args.output.open('x') as out:
        json.dump(value,out,indent=2)
        out.write('\n')
