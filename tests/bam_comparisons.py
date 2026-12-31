#!/usr/bin/env python3
"""Run or audit the paired 26.4.1 packet probes in series, keeping per-case results."""
from argparse import ArgumentParser
from pathlib import Path
import json
import os
import re
import subprocess
import sys

from reference import BUNDLE_DIGEST, ROOT, digest


CLOCKS={'saved_ticks_'+world:world for world in ('overworld','the_nether','the_end')}

GROUPS={
    'rules':dict(rules=375,rule_behaviors=15,crafting=24,limits=13,blast_loot=7),
    'survival':dict(journey=15,damage_types=91,contacts=17,gate_rules=14,snow_drops=10,tag_queries=9),
    'commands':dict(command_blocks=34,command_circuits=18,command_limits=98,clone_data=13,fill_light=10),
    'movement':dict(movement_checks=27,spectator_chunks=6),
    'network':dict(join_policy=12,status_policy=20,join_clock=11),
    'identity':dict(online_gate=7),
    'inventory':dict(click_modes=39,shared_storage=22,slot_acks=22),
    'recipe_book':dict(recipe_catalog=1800,knowledge=26,book_grid=49),
    'game_modes':dict(adventure=46),
    'mining':dict(break_timing=60,ore_drops=20),
    'prediction':dict(break_delivery=6),
    'drops':dict(inventory_drops=9),
    'idle':dict(empty_pause=13),
    'hardcore':dict(hardcore=20),
    'death_recovery':dict(death_rejoin=12,death_restart=10),
    'recovery':dict(pickup_order=28,food_cycle=44),
    'furnaces':dict(furnace_cycle=190),
    'persistence':dict(save_pressure=13,**dict.fromkeys(CLOCKS,25)),
    'world_rules':dict(environment_rules=21,shriekers=13,raid_rules=10,neutral_rules=8,shot_shapes=23,link_states=26),
}


def read_case(path,name,binary,size):
    obj=json.loads(path.read_bytes())
    if obj['binary']!=binary or obj.get('exam') not in ('__main__','bam_'+name):
        raise ValueError(f'Unexpected executable or probe in {path.name}')
    values=obj['result']
    if not isinstance(values,dict) or len(values)!=size:
        raise ValueError(f'Expected {size} observations in {path.name}')
    return values


def run(args,spawn=None):
    from bam_spawn_fixture import environment
    if not args.verify:
        args.directory.mkdir(mode=0o700,parents=True)
    binary=BUNDLE_DIGEST if args.reference else digest(args.exe)
    groups=args.groups or list(GROUPS)
    selected={k:n for group in groups for k,n in GROUPS[group].items()}
    failures={}
    cached=[]
    by_case={name:group for group in groups for name in GROUPS[group]}
    passed=0
    for name,size in selected.items():
        probe='saved_ticks' if name in CLOCKS else name
        script=ROOT/'tests'/f'bam_{probe}.py'
        target=args.directory/(name+'.json')
        try:
            if not args.reference:
                expected=read_case(args.against/target.name,name,BUNDLE_DIGEST,size)
            if not args.verify:
                cmd=[sys.executable,'-Bu',str(script),str(target)]
                if name in CLOCKS:
                    cmd+=['--dimension',CLOCKS[name]]
                if args.reference:
                    cmd+=['--reference']
                else:
                    cmd+=['--exe',str(args.exe),'--against',str(args.against/target.name)]
                    if args.host:
                        cmd+=['--host',args.host,'--distance','8']
                print('Running',name,flush=True)
                with target.with_suffix('.log').open('xb') as stream:
                    code=subprocess.call(cmd,stdout=stream,stderr=subprocess.STDOUT,
                                         env=environment(by_case[name],spawn))
                if spawn and b'Isolated copy of empty ARM64 spawn verified' in target.with_suffix('.log').read_bytes():
                    cached.append(name)
                if code:
                    raise ValueError(f'Probe exited with {code}. See {target.with_suffix(".log").name}')
            values=read_case(target,name,binary,size)
            if name=='recipe_catalog':
                body=target.with_suffix('.add0').read_bytes()
                if len(body)!=100394 or (not args.reference and body!=(args.against/target.with_suffix('.add0').name).read_bytes()):
                    raise ValueError('Recipe catalog bytes differ')
            if not args.reference:
                missing=sorted(set(values)^set(expected))
                wrong=sorted(k for k in expected.keys()&values.keys() if values[k]!=expected[k])
                if missing or wrong:
                    raise ValueError(f'Missing or extra {missing}, different {wrong}')
        except (ValueError,KeyError,TypeError,OSError) as error:
            failures[name]=str(error)
            print('FAILED',name,error,flush=True)
        else:
            passed+=size
            print('OK',name,size,flush=True)
    if not args.reference and binary!=digest(args.exe):
        raise RuntimeError('Executable changed during comparisons')
    report=dict(binary=binary,groups=groups,expected=sum(selected.values()),matched=passed,
                failed=failures,reference=BUNDLE_DIGEST)
    if not args.verify:
        if spawn:
            report['prepared_spawn']=cached
            print('Prepared spawn used by',len(cached),'probes',flush=True)
        with (args.directory/'summary.json').open('x') as stream:
            json.dump(report,stream,indent=2)
    verb='Recorded' if args.reference else 'Matched'
    print(verb,passed,'of',sum(selected.values()),'observations,',len(failures),'failed probes')
    if failures:
        raise SystemExit(1)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    source=parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--exe',type=Path)
    source.add_argument('--reference',action='store_true')
    parser.add_argument('--against',type=Path)
    parser.add_argument('--host')
    parser.add_argument('--groups',choices=GROUPS,nargs='+')
    parser.add_argument('--verify',action='store_true',help='Audit existing JSON without starting servers')
    parser.add_argument('--reuse-spawn',action='store_true',
                        help='Copy a freshly saved, empty ARM64 spawn for compatible packet tests')
    args=parser.parse_args()
    if not __debug__ or (not args.verify and args.directory.exists()):
        parser.error('Enable assertions and use a new directory for each run')
    if args.reference and (args.host or args.against):
        parser.error('Reference runs are local')
    if args.exe and (not args.against or not args.against.is_dir()):
        parser.error('Supply a Java comparison directory')
    if args.host and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.@-]*',args.host):
        parser.error('Invalid host')
    os.umask(0o077)
    if args.reuse_spawn and (args.verify or not args.host):
        parser.error('Use --reuse-spawn only for a live ARM64 comparison')
    from bam_spawn_fixture import prepared
    with prepared(args) as spawn:
        run(args,spawn)
