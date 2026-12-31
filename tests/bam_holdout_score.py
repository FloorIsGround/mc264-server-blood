#!/usr/bin/env python3
"""Compare five independent JVMs and one ARM64 capture at identical coordinates."""
from argparse import ArgumentParser
from collections import Counter
from functools import cache
from itertools import combinations
from pathlib import Path
from statistics import mean
import csv
import json

from anvil import _registries
from bam_holdout import PLAN
from beichen_dimension_columns import block_names
from beichen_dimensions import HOME, decode
from beichen_generation_trace import read_view
from protocol import window
from reference import BUNDLE_DIGEST, digest


JAVA = range(5)
ROLES = [f'java{i+1}' for i in JAVA] + ['arm']
PAIRS = list(combinations(JAVA, 2)) + [(i,5) for i in JAVA]
AIR = {_registries()[0]['minecraft:'+k][1] for k in ('air','void_air','cave_air')}
NAME = cache(block_names())


def packet_rows(columns):
    """Count aligned states once. Constant sections never enter the six-way histogram."""
    hist = Counter()
    shared = 0
    for start in range(0,len(columns[0]),4096):
        sections = [a[start:start+4096] for a in columns]
        head = sections[0]
        if all(s==head for s in sections[1:]):
            shared += len(head)-sum(head.count(air) for air in AIR)
        else:
            hist.update(zip(*sections,strict=True))
    return shared, hist


def add_blocks(pairs, hist, shared, stable, control, transitions):
    """Compare all pairs, excluding air vs air only from occupied-site metrics."""
    for states, n in hist.items():
        if states.count(states[0])==6:
            if states[0] not in AIR:
                shared += n
            continue
        for (i,j), p in zip(PAIRS,pairs,strict=True):
            a,b=states[i],states[j]
            p['different'] += n*(a!=b)
            if a not in AIR or b not in AIR:
                p['filled'] += n
                p['wrong'] += n*(a!=b)
        # A strict five-way discrepancy. A status difference between two
        # air variants stays in the raw full-chunk metric but not here.
        ref = states[:5]
        if len(set(ref))==1:
            if states[0] not in AIR or states[5] not in AIR:
                stable[states[0],states[5]] += n
                transitions['arm'][states[0],states[5]] += len(JAVA)*n
                for i in JAVA:
                    control[i]['arm'] += n
        else:
            # With four other references unanimous there is exactly one
            # odd Java run. Compare it and BAM to those same four runs.
            common = ref[0] if ref.count(ref[0])==4 else ref[1]
            if ref.count(common)==4:
                odd = next(i for i in JAVA if ref[i]!=common)
                if common not in AIR or ref[odd] not in AIR:
                    control[odd]['java'] += n
                    transitions['java'][common,ref[odd]] += n
                if states[5]!=common and (common not in AIR or states[5] not in AIR):
                    control[odd]['arm'] += n
                    transitions['arm'][common,states[5]] += n
    for pair in pairs:
        pair['filled'] += shared


def score_site(inputs, world, center, distance):
    chunks = window(center,distance)
    assert len(inputs)==6 and len(chunks)==329
    assert all(view['packets'].keys()==chunks for names,view in inputs)
    layers = 24 if world==HOME else 16
    floor = -64 if world==HOME else 0
    pairs = [Counter(chunks=len(chunks)) for _ in PAIRS]
    control = [Counter(arm=0,java=0) for _ in JAVA]
    stable, habitats = Counter(), Counter()
    transitions = dict(java=Counter(),arm=Counter())
    different_chunks = []
    stable_chunks = 0
    for key in sorted(chunks):
        parsed = [decode(view['packets'][key],names,layers) for names,view in inputs]
        blocks,biomes,heights = zip(*parsed)
        assert all(len(a)==layers*4096 and len(b)==len(a) and len(h)==256 for a,b,h in parsed)
        habitats.update(biomes[0][(68-floor)*256:(69-floor)*256])
        same_biomes = all(b==biomes[0] for b in biomes[1:])
        for (i,j),p in zip(PAIRS,pairs,strict=True):
            p['exact'] += blocks[i]==blocks[j]
            p['biome_chunks'] += same_biomes or biomes[i]==biomes[j]
            p['height'] += sum(abs(a-b) for a,b in zip(heights[i],heights[j],strict=True))
        shared,hist = packet_rows(blocks)
        local = Counter()
        add_blocks(pairs,hist,shared,local,control,transitions)
        if local:
            stable_chunks += 1
            stable.update(local)
            most,n = local.most_common(1)[0]
            # Representative coordinates, not a conclusion about the generating feature.
            idx = next(i for i,a in enumerate(blocks[0]) if a==most[0] and blocks[5][i]==most[1]
                       and all(b[i]==a for b in blocks[1:5]))
            sample = [16*key[0]+idx%16,floor+idx//256,16*key[1]+(idx//16)%16]
            different_chunks.append(dict(chunk=key,stable=local.total(),xyz=sample,
                                         java=NAME(most[0]),arm=NAME(most[1]),states=most,count=n))
    named = Counter()
    for (x,y),n in stable.items():
        named[NAME(x),NAME(y)] += n
    named_controls = {}
    for role,counts in transitions.items():
        assert counts.total()==sum(entry[role] for entry in control)
        grouped = Counter()
        for (x,y),n in counts.items():
            grouped[NAME(x),NAME(y)] += n
        # Average over five folds with the same four reference runs per comparison.
        named_controls[role]=[[*k,n/len(JAVA)] for k,n in grouped.most_common()]
    return dict(pairs=pairs, leave_one_out=control, unanimous=stable.total(), affected=stable_chunks,
                four_reference_pairs=named_controls,
                pairs_by_name=[[*k,n] for k,n in named.most_common()],
                biomes_y68=habitats.most_common(5),
                largest=sorted(different_chunks,key=lambda r:-r['stable'])[:5])


def read_inputs(root,seed,dim,center,candidate=None):
    inputs=[]
    for role in ROLES:
        base = candidate if role=='arm' and candidate else root/str(seed)/role
        actual,names,site=read_view(base,dim,*center)
        assert actual==seed
        inputs.append((names,site))
    return inputs


def inspect(root, seed, candidate=None):
    plan = json.loads(PLAN.read_bytes())
    report = dict(seed=seed,plan=digest(PLAN),arm=plan['arm_sha256'],bundle=BUNDLE_DIGEST,sites={})
    for role in ROLES:
        proof = json.loads((root/str(seed)/role/'complete.json').read_bytes())
        assert proof['plan']==report['plan'] and proof['seed']==seed and proof['bundle']==BUNDLE_DIGEST
        assert proof['role']==role
        if role=='arm':
            assert proof['binary']==report['arm'] and proof['stats']['save_images']['failed']==0
            assert proof['settings']['simulation']==plan['simulation'] and proof['settings']['workers']==4
    if candidate:
        assert candidate.resolve()!=root.resolve()
        candidate = candidate/str(seed)/'candidate'
        new = json.loads((candidate/'complete.json').read_bytes())
        assert new['role']=='candidate' and new['binary']!=report['arm']
        # Compare candidates only against the same seed, release and settings.
        old = json.loads((root/str(seed)/'arm'/'complete.json').read_bytes())
        for key in ('bundle','plan','seed','settings'):
            assert new[key]==old[key]
        assert new['stats']['save_images']['failed']==0
        report['baseline']=report['arm']
        report['arm']=new['binary']
    for (label,dim), center in zip(plan['route'],plan['seeds'][str(seed)],strict=True):
        inputs = read_inputs(root,seed,dim,center,candidate)
        row=score_site(inputs,dim,tuple(center),plan['distance'])
        report['sites'][label]=dict(world=dim,center=center,**row)
        print(seed,label,'unanimous differences',row['unanimous'],flush=True)
        del inputs
    return report


def range_stats(row):
    rates = [100*p.get('wrong',0)/p['filled'] for p in row['pairs']]
    jj, bj = rates[:10],rates[10:]
    flag = ('above' if min(bj)>max(jj) else 'below' if max(bj)<min(jj) else 'overlap')
    return dict(java_min=min(jj),java_mean=mean(jj),java_max=max(jj),
                bam_min=min(bj),bam_mean=mean(bj),bam_max=max(bj),band=flag)


def pool(rows):
    result = dict(unanimous=sum(r['unanimous'] for r in rows),affected=sum(r['affected'] for r in rows))
    for key in ('pairs','leave_one_out'):
        result[key] = [sum(map(Counter,group),Counter()) for group in zip(*(r[key] for r in rows),strict=True)]
    combined = Counter()
    for row in rows:
        combined.update({(a,b):n for a,b,n in row['pairs_by_name']})
    result['pairs_by_name']=[[*k,n] for k,n in combined.most_common()]
    return result


def summary(seed, label, row):
    p = row['pairs']
    r = range_stats(row)
    controls = row['leave_one_out']
    return dict(seed=seed,target=label,chunks=p[0]['chunks'],**r,
                java_exact=mean(v.get('exact',0) for v in p[:10]),
                bam_exact=mean(v.get('exact',0) for v in p[10:]),
                java4_mean=mean(v.get('java',0) for v in controls),
                bam4_mean=mean(v.get('arm',0) for v in controls),
                unanimous=row['unanimous'],affected=row['affected'])


def merge(root, dest, details=None):
    plan = json.loads(PLAN.read_bytes())
    output,counts = [],[]
    for seed in plan['seeds']:
        s = json.loads((root/f'{seed}.json').read_bytes())
        assert s['plan']==digest(PLAN) and s['seed']==int(seed)
        assert s['bundle']==BUNDLE_DIGEST and s['arm']==plan['arm_sha256']
        assert list(s['sites'])==[label for label,_ in plan['route']]
        for (label,dim),pos in zip(plan['route'],plan['seeds'][seed],strict=True):
            row=s['sites'][label]
            assert row['center']==pos and row['world']==dim and len(row['pairs'])==len(PAIRS)
            assert all(p['chunks']==329 for p in row['pairs'])
            item=summary(seed,label,row)
            item.update(dimension=dim,chunk_x=pos[0],chunk_z=pos[1],
                        common_biome_y68=row['biomes_y68'][0][0],
                        all_biomes_identical=all(p['biome_chunks']==p['chunks'] for p in row['pairs']))
            # Block names collapse property differences only in this diagnostic.
            leading = row['pairs_by_name'][0] if row['pairs_by_name'] else ('','',0)
            sample = row['largest'][0] if row['largest'] else {}
            item.update(top_java=leading[0],top_bam=leading[1],top_count=leading[2],
                        example_xyz=' '.join(map(str,sample.get('xyz',[]))),
                        example_java=sample.get('java',''),example_bam=sample.get('arm',''))
            # Passing this guard checks the aggregate of each matched four-run control.
            for kind in ('java','arm'):
                measured=sum(n for _,_,n in row['four_reference_pairs'][kind])
                expected=mean(v[kind] for v in row['leave_one_out'])
                assert abs(measured-expected)<1e-6
            for (i,j),data in zip(PAIRS,row['pairs'],strict=True):
                counts.append(dict(seed=seed,target=label,left=ROLES[i],right=ROLES[j],
                                   chunks=data['chunks'],exact=data['exact'],exact_biomes=data['biome_chunks'],
                                   different_states=data.get('different',0),occupied=data['filled'],
                                   occupied_mismatches=data.get('wrong',0),sum_abs_height_error=data['height']))
            output.append(item)

    def save(path,rows):
        with path.open('x',newline='') as out:
            writer=csv.DictWriter(out,fieldnames=rows[0].keys(),lineterminator='\n')
            writer.writeheader()
            for row in rows:
                writer.writerow({k:round(v,7) if isinstance(v,float) else v for k,v in row.items()})
    if details is not None:
        save(details,counts)
    save(dest,output)


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('directory',type=Path)
    task=cli.add_mutually_exclusive_group(required=True)
    task.add_argument('--seed',type=int)
    task.add_argument('--merge',type=Path)
    cli.add_argument('--pairs',type=Path,help='Include per-pair counts with --merge')
    cli.add_argument('--candidate', type=Path, help='Rescore a separate --new-build run against the frozen references')
    args=cli.parse_args()
    if args.candidate and args.seed is None:
        cli.error('--candidate requires --seed')
    if not __debug__ or (args.pairs and not args.merge):
        cli.error('Enable assertions and use --pairs only with --merge')
    if args.merge and (args.merge.exists() or
                        (args.pairs and (args.pairs.exists() or args.merge.resolve()==args.pairs.resolve()))):
        cli.error('Use distinct new output files')
    if args.merge:
        merge(args.directory,args.merge,args.pairs)
    else:
        target=(args.candidate or args.directory)/f'{args.seed}.json'
        if target.exists():
            cli.error('Choose a new report path')
        result=inspect(args.directory,args.seed,args.candidate)
        with target.open('x') as f:
            json.dump(result,f,indent=2)
            f.write('\n')
