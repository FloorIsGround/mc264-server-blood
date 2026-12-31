#!/usr/bin/env python3
"""Compare two view-8 candidates against the same five Java repetitions."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import mean
import csv
import json

from bam_holdout import PLAN
from bam_holdout_score import PAIRS, pool, range_stats
from reference import BUNDLE_DIGEST, digest


def load(folder, seed):
    data = json.loads((folder/f'{seed}.json').read_bytes())
    assert data['seed']==int(seed) and data['bundle']==BUNDLE_DIGEST and data['plan']==digest(PLAN)
    # Only the original frozen study stores its ARM captures under arm/.
    role = 'candidate' if 'baseline' in data else 'arm'
    proof = json.loads((folder/seed/role/'complete.json').read_bytes())
    assert proof['seed']==int(seed) and proof['binary']==data['arm'] and proof['role']==role
    assert proof['plan']==data['plan'] and proof['bundle']==data['bundle']
    assert proof['settings']['simulation']==3 and proof['settings']['workers']==4
    assert proof['stats']['save_images']['failed']==0
    return data,proof['settings']


def comparison(a,b):
    assert a['world']==b['world'] and a['center']==b['center']
    assert len(a['pairs'])==len(b['pairs'])==len(PAIRS)==15
    assert a['pairs'][:10]==b['pairs'][:10], 'Java controls changed'
    assert all(v['chunks']==329 for r in (a,b) for v in r['pairs'])
    first,second = range_stats(a),range_stats(b)
    lo,hi = first['java_min'],first['java_max']
    def stats(r):
        rates = [100*v.get('wrong',0)/v['filled'] for v in r['pairs'][10:]]
        return dict(in_range=sum(lo<=x<=hi for x in rates),
                    exact=mean(v['exact'] for v in r['pairs'][10:]),
                    unanimous=r['unanimous'],
                    biomes=min(v['biome_chunks'] for v in r['pairs'][10:]))
    fields = {k:v for k,v in first.items() if k.startswith('java_')}
    for tag,r,v in [('before',a,first),('after',b,second)]:
        for k in ['min','mean','max']:
            fields[tag+'_'+k]=v['bam_'+k]
        fields[tag+'_band']=v['band']
        fields.update({tag+'_'+k:n for k,n in stats(r).items()})
    return fields


def report(before,after,seeds):
    plan = json.loads(PLAN.read_bytes())
    assert plan['distance']==8 and len(seeds)==len(set(seeds))
    rows = []
    old,new = [],[]
    binaries = set()
    for seed in seeds:
        a,settings = load(before,seed)
        b,other = load(after,seed)
        assert settings==other and a['arm']!=b['arm']
        assert a.get('baseline',a['arm'])==b['baseline']==plan['arm_sha256']
        binaries.add((a['arm'],b['arm']))
        for (label,dim),center in zip(plan['route'],plan['seeds'][seed],strict=True):
            left,right = a['sites'][label],b['sites'][label]
            assert left['world']==dim and left['center']==center
            old.append(left)
            new.append(right)
            rows.append(dict(seed=seed,target=label,x=center[0],z=center[1],**comparison(left,right)))
    assert len(binaries)==1
    print('Server hashes',*next(iter(binaries)))
    for label,values in [('before',old),('after',new)]:
        combined = pool(values)
        def rate(p):
            return 100*sum(v.get('wrong',0) for v in p)/sum(v['filled'] for v in p)
        print(label, 'Java', rate(combined['pairs'][:10]), 'BAM',rate(combined['pairs'][10:]),
              'unanimous differences',combined['unanimous'],
              'exact chunks',mean(v['exact']for v in combined['pairs'][10:]),
              'above',sum(r[label+'_band']=='above'for r in rows),
              'pairings inside',sum(r[label+'_in_range']for r in rows))
    return rows


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('before',type=Path)
    cli.add_argument('after',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('seeds',nargs='+',type=int)
    args=cli.parse_args()
    if not __debug__ or args.output.exists():
        cli.error('Use assertions and a new CSV path')
    rows=report(args.before,args.after,list(map(str,args.seeds)))
    with args.output.open('x',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=rows[0].keys(),lineterminator='\n')
        writer.writeheader()
        for row in rows:
            writer.writerow({k:round(v,7) if isinstance(v,float) else v for k,v in row.items()})
