#!/usr/bin/env python3
"""Compare live ground navigation from protocol 779 movement and swing packets."""
from argparse import ArgumentParser
from contextlib import closing
from math import hypot, prod
from pathlib import Path
from time import monotonic, sleep
import json

from anvil import _registries, _state
from bam_mob_encounters import Arena
from beichen import candidate, fixture
from beichen_reference import write_test_operator
from reference import BUNDLE_DIGEST, digest, vanilla


# x, y, first and last z, material. Leave the eye line open for acquisition.
# Some courses change after the zombie moves at least one block.
def slit(x, start, end):
    return [(x,y,start,end,'stone') for y in (160,162)]


COURSES = {
    'straight': [],
    'step': [(5,160,-5,5,'stone')],
    'slab': [(5,160,-5,5,'stone_slab')],
    'fence': [(5,160,-2,4,'oak_fence')],
    'gate': [(5,160,-6,-1,'stone'),(5,160,1,6,'stone'),
             (5,160,0,0,'oak_fence_gate[facing=east,open=true]')],
    'low_barrier': slit(5,-2,4),
    'switchback': slit(7,-6,1)+slit(3,-1,6),
    'detour': slit(5,-5,7),
    'magma': [(5,159,-2,4,'magma_block')],
    'bridge': [(x,159,-6,2,'air') for x in (4,5,6)],
    'chasm': [(x,159,-14,14,'air') for x in (4,5,6)],
    'new_wall': [],
    'low_roof': [],
    'baby_tunnel': [],
}
CHANGES = {
    'new_wall': [(4,160,-2,4,'obsidian'),(4,161,-2,4,'obsidian')],
    'low_roof': [(4,161,-2,4,'stone')],
    'baby_tunnel': [(4,161,-2,4,'stone')],
}
LIMIT = 12


def install(c, parts):
    for x,y,z0,z1,spec in parts:
        c.issue(f'fill {x} {y} {z0} {x} {y} {z1} {spec}')
    if parts:
        sleep(.12)
        c.fence()
    for x,y,z0,z1,spec in parts:
        name,_,props = spec.partition('[')
        if name == 'oak_fence':
            # Connections change with neighbors. Accept only this block's own states.
            base,_,fields = _registries()[0]['minecraft:'+name]
            states = range(base,base+prod(len(values) for _,values in fields.values()))
        else:
            states = (_state(dict(id='minecraft:'+name,
                             properties=dict(p.split('=') for p in props.rstrip(']').split(',') if p))),)
        for z in {z0,z1,(z0+z1)//2}:
            point = (x,y,z)
            c.wait_for(lambda: c.state_at(point) in states,(point,spec,states,c.state_at(point)))


def trial(c, label, previous):
    c.clear()
    if previous:
        install(c, [(x,y,z0,z1,'obsidian' if y==159 else 'air') for x,y,z0,z1,_ in previous])
    install(c, COURSES[label])
    c.issue('difficulty normal')
    baby = 'IsBaby:1b,' if label=='baby_tunnel' else ''
    c.issue('summon minecraft:zombie 10.5 160 0.5 {'+baby+'PersistenceRequired:1b}')
    c.wait_for(lambda: bool(c.actors), label)
    assert len(c.actors)==1
    actor = next(iter(c.actors.values()))
    assert actor['mob']=='zombie' and actor['path'][0][1:]==(10.5,160.,.5)
    start = actor['born']
    changed = None
    while monotonic()-start < LIMIT and not actor['removed'] and not actor['swings']:
        c.observe()
        if label in CHANGES and changed is None and actor['path'][-1][1] <= 9.5:
            changed = round(monotonic()-start,3)
            install(c,CHANGES[label])
    c.fence()
    if label in CHANGES:
        assert changed is not None, ('no pursuit',label)
    times = [t-start for t in actor['swings'] if t-start<=LIMIT]
    end = times[0] if times else LIMIT
    path = [[round(t-start,3),round(x-.5,4),round(y-160,4),round(z-.5,4)]
            for t,x,y,z in actor['path'] if t-start<=end]
    near = min(hypot(x,z) for t,x,y,z in path)
    crossing = next((z for _,x,y,z in path if x<=5),None)
    length = sum(hypot(b[1]-a[1],b[3]-a[3]) for a,b in zip(path,path[1:]))
    row = dict(hit=bool(times),first_s=round(times[0],3) if times else None,
               closest=round(near,3),along=round(length,3),crossing=crossing,
               max_y=max(p[2] for p in path),min_y=min(p[2] for p in path),change_s=changed)
    print(label,row,flush=True)
    return dict(**row,path=path)


def capture(addr,console,labels,repeat):
    with closing(Arena(addr,console)) as c:
        c.setup(8)
        previous = []
        rows = {label:[] for label in labels}
        for _ in range(repeat):
            for label in labels:
                rows[label].append(trial(c,label,previous))
                previous = COURSES[label]+CHANGES.get(label,[])
        return rows


def run_probe(description, courses, capture):
    p = ArgumentParser(description=description)
    role = p.add_mutually_exclusive_group(required=True)
    role.add_argument('--reference',action='store_true')
    role.add_argument('--host')
    p.add_argument('--exe',type=Path)
    p.add_argument('--case',choices=courses,action='append')
    p.add_argument('--repeat',choices=(1,2),type=int,default=1)
    p.add_argument('output',type=Path)
    args = p.parse_args()
    if not __debug__ or args.output.exists() or bool(args.host)!=bool(args.exe):
        p.error('Use assertions, a new output and a staged executable with --host')
    labels = args.case or list(courses)
    stats = {}
    if args.reference:
        with vanilla(distance=8,simulation=3,processors=4) as (addr,console):
            rows = capture(addr,console,labels,args.repeat)
        binary = BUNDLE_DIGEST
    else:
        ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=7',args.host]
        binary = digest(args.exe)
        with fixture(ssh,full=True) as work:
            write_test_operator(ssh,work[0])
            with candidate(args.host,'vanilla',4,8,simulation=3,full=True,reuse=work,
                           workers=4,workshop=True,worker_sky=True,share_terrain=3,stage_regions=True,
                           save_batch_frames=16,terrain_lanes=8,flight_lead=2,batch_light=True,
                           smooth_unload=True,arenas=8,guard=True,metrics=stats,executable=args.exe) as addr:
                rows = capture(addr,None,labels,args.repeat)
        assert digest(args.exe)==binary and stats['save_images']['failed']==0
    with args.output.open('x') as out:
        json.dump(dict(binary=binary,repeat=args.repeat,rows=rows,stats=stats),out,indent=2)


if __name__=='__main__':
    run_probe(__doc__,COURSES,capture)
