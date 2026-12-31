#!/usr/bin/env python3
"""Sample all natural 26.4.1 biome entries. Compare stages separately from actual client delivery."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from anvil import _registries
from beichen import REPORT
from beichen_columns import registry_map,sample
from beichen_data import FULL
from beichen_dimensions import HOME,NETHER,END
from beichen_generation_trace import capture,read_view
from beichen_stage_diff import compare as stages
from beichen_worldgen_audit import compare
from reference import BUNDLE_DIGEST,digest


def locations(lines, seed=34):
    choices=defaultdict(list)
    dimensions={}
    for line in lines:
        fields=line.split()
        if line.startswith(f'site {seed} '):
            _,_,key,x,z,_,_=fields
            point=int(x),int(z)
            if point not in choices[key]:
                choices[key].append(point)
        elif line.startswith('other '):
            # Older scout logs sampled the secondary dimensions only at seed 34.
            if len(fields)==5:
                fields.insert(1,'34')
            _,world_seed,dim,key,x,z=fields
            if int(world_seed)!=seed:
                continue
            dimensions[key]=('minecraft:'+dim,int(x),int(z))
    # Each climate is a target independent of its actual abundance.
    # Prefer disjoint client views, choose nearby sites to break ties.
    selected={}
    for label,candidates in sorted(choices.items(),key=lambda item:len(item[1])):
        def rank(pos):
            dist=min((max(abs(pos[0]-x),abs(pos[1]-z)) for dim,x,z in selected.values()),default=12)
            return min(12,dist), -hypot(*pos)
        selected[label]=(HOME,*max(candidates,key=rank))
    selected.update(dimensions)
    expected={key.removeprefix('minecraft:') for key in _registries()[1]}
    assert expected-set(selected)=={'the_void'} and len(set(selected.values()))==len(selected)==67
    owners={(dim,x+i,z+j) for dim,x,z in selected.values() for i in range(-3,4) for j in range(-3,4)}
    assert len(owners)==49*len(selected)
    return selected


def record(path,scout,seed=34,history=False):
    selected=locations(scout.read_text().splitlines(),seed)
    path.mkdir(parents=True,exist_ok=True)
    index=path/'targets.json'
    plan={key:[f'part-{i//15}',*pos] for i,(key,pos) in enumerate(selected.items())}
    if index.exists():
        assert json.loads(index.read_text())==plan
    else:
        with index.open('x') as f:
            json.dump(plan,f,indent=2)
    for batch in sorted({v[0] for v in plan.values()}):
        folder=path/batch
        points=[v[1:] for v in plan.values() if v[0]==batch]
        if folder.exists():
            prior=json.loads((folder/'index.json').read_text())
            assert prior['points']==points and prior['seed']==seed and prior['bundle']==BUNDLE_DIGEST
            if prior.get('history',False)!=history:
                raise ValueError(f"History mode differs from {batch}. Use a new recording folder.")
            for point in points:
                read_view(folder,*point)
            continue
        print('Survey',batch,len(points),'views',flush=True)
        # Publish whole batches only. An interruption cannot leave a partial
        # trace that later looks like a successful Java capture.
        with TemporaryDirectory(dir=path) as temp:
            stage=Path(temp).resolve()/'recording'
            origins=('delta','large_basalt_columns','small_basalt_columns','trees_badlands',
                     'trees_old_growth_spruce_taiga','trees_old_growth_pine_taiga',
                     'lush_caves_ceiling_vegetation','sculk_patch_deep_dark') if history else ()
            capture(stage,seed,points,placements=origins,materials=True,views=True,
                    settle_end=True,history=history)
            stage.rename(folder)
    print('Recorded',len(plan),'target biomes',flush=True)


def inspect(args):
    exe=args.exe.resolve(strict=True)
    data=args.runtime.resolve(strict=True)
    root=args.folder.resolve(strict=True)
    plan=json.loads((root/'targets.json').read_text())
    reg={i:k for k,i in _registries()[1].items()}
    mapping={i:reg[code] for i,code in registry_map().items()}
    seeds=set()
    modes=set()
    for key in {v[0] for v in plan.values()}:
        index=json.loads((root/key/'index.json').read_text())
        assert index['bundle']==BUNDLE_DIGEST
        seeds.add(index['seed'])
        modes.add(index.get('history',False))
    assert len(seeds)==len(modes)==1
    summary=dict(bundle=BUNDLE_DIGEST,seed=seeds.pop(),history=modes.pop(),binary=digest(exe),sites={})
    unknown=set(args.sites or ())-plan.keys()
    if unknown:
        raise ValueError(f'Use biome names from targets.json. Unknown names {sorted(unknown)}')
    report=args.output.resolve()
    report.mkdir(parents=True,exist_ok=False)
    for label,(batch,dim,x,z) in plan.items():
        if args.sites and label not in args.sites:
            continue
        row=dict(point=[dim,x,z])
        if not args.packets_only:
            result=stages(exe,data,root/batch,(dim,x,z),report)
            row['stages']={k:result[k] for k in ('bare','exact_terrain','ordered','exact_final','prior_owners','causes','replay','contents')}
        if not args.stages_only:
            seed,names,site=read_view(root/batch,dim,x,z)
            assert seed==summary['seed'] and len(site['packets'])==49
            with TemporaryDirectory(dir=REPORT) as tmp:
                output=sample(exe,list(site['packets']),Path(tmp),'survey',seed=seed,
                              world=dim.split(':')[-1],runtime=data,center=(x,z))
                group={HOME:'overworld',NETHER:'nether',END:'end'}[dim]
                packet=compare(group,site,names,output,mapping)
                row['packets']=packet
                print(label,group,'target cells',packet['java_biomes'].get('minecraft:'+label,0),
                      'occupied',packet['occupied_percent'],'blocks',packet['differences'],
                      'biomes',packet['exact_biome_chunks'],flush=True)
        summary['sites'][label]=row
    assert summary['sites'] and digest(exe)==summary['binary']
    if not args.sites:
        assert set(plan)==summary['sites'].keys() and len(plan)==67
    if not args.stages_only:
        actual=Counter()
        for row in summary['sites'].values():
            actual.update(row['packets']['java_biomes'])
        summary['missing_biomes']=sorted(set(reg.values())-actual.keys())
        print('Observed',len(actual),'distinct biome IDs, missing',summary['missing_biomes'])
    with (report/'summary.json').open('x') as f:
        json.dump(summary,f,indent=2)
        f.write('\n')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--record',type=Path,metavar='SCOUT',help='Record from tests/compat/check.sh --terrain-scout output')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--runtime',type=Path,default=FULL)
    parser.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    parser.add_argument('--seed',type=int,default=34,help='Seed in the scout log when recording')
    parser.add_argument('--history',action='store_true',help='Record earlier spawn and travel decorators in each batch')
    parser.add_argument('--sites',nargs='+')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--packets-only',action='store_true')
    group.add_argument('--stages-only',action='store_true')
    args=parser.parse_args()
    if not __debug__ or (not args.output and not args.record):
        parser.error('Enable assertions and specify --record or --output')
    if args.record:
        record(args.folder,args.record,args.seed,args.history)
    if args.output:
        inspect(args)
