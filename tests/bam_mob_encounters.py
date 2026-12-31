#!/usr/bin/env python3
"""Observe mob paths and combat packets in separate 26.4.1 and native worlds."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from math import hypot
from pathlib import Path
from time import monotonic, sleep
import json
import struct

from beichen import candidate, fixture
from beichen_blazes import vector
from beichen_data import FULL
from beichen_mobs import movement
from beichen_placements import Builder
from beichen_reference import write_test_operator
from protocol import read_var, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla


# Each trial starts with one newly spawned actor and an undamaged obsidian arena.
# Distances, durations and scoring are shared by the two servers.
CASES = {
    'creeper_far': ('creeper', 12, 8),
    'creeper_close': ('creeper', 2, 4),
    'creeper_wall': ('creeper', 12, 4),
    'zombie_open': ('zombie', 12, 8),
    'spider_night': ('spider', 9, 7),
    'spider_day': ('spider', 9, 4),
    'skeleton_far': ('skeleton', 12, 7),
    'skeleton_close': ('skeleton', 4, 6),
    'skeleton_wall': ('skeleton', 12, 4),
    'stray_open': ('stray', 12, 7),
    'bogged_open': ('bogged', 12, 7),
    'slime_open': ('slime', 6, 5),
    'magma_open': ('magma_cube', 6, 6),
}
BOW = {'skeleton', 'stray', 'bogged', 'parched'}


class Arena(Builder):
    def __init__(self, address, console):
        super().__init__(address, None, console)
        registry = json.loads((FULL/'data/registries.json').read_bytes())
        def names(key):
            return {v['protocol_id']: k.removeprefix('minecraft:')
                    for k,v in registry['minecraft:'+key]['entries'].items()}
        self.types = names('entity_type')
        self.sounds = names('sound_event')
        self.species = SPECIES
        self.actors = {}
        self.clocks = []
        self.explosions = []
        self.ping = 0
        self.pong = None

    def recv(self):
        kind, raw = super().recv()
        if self.state != 'play':
            return kind,raw
        now = monotonic()
        src = BytesIO(raw)
        if kind == 64:
            self.pong = raw
        elif kind == 116:
            self.clocks.append((struct.unpack_from('>q',raw)[0],now))
        elif kind == 1:
            eid = read_var(src.read)
            src.read(16)
            name = self.types[read_var(src.read)]
            x,y,z = struct.unpack('>ddd',src.read(24))
            if name == 'arrow':
                vector(src)
                src.read(3)
                owner = read_var(src.read)
                if owner in self.actors:
                    self.actors[owner]['shots'].append(now)
            elif name in self.species and 158 <= y <= 165:
                self.actors[eid] = dict(mob=name, born=now, path=[(now,x,y,z)],
                                        shots=[], swings=[], sounds=[], removed=False)
        elif kind in (36,55,56):
            eid = read_var(src.read)
            if eid in self.actors:
                path = self.actors[eid]['path']
                path.append((now,*movement(kind,src,path[-1][1:])))
        elif kind == 124:
            eid = read_var(src.read)
            if eid in self.actors:
                self.actors[eid]['swings'].append(now)
        elif kind == 37:
            self.explosions.append(now)
        elif kind == 79:
            for _ in range(read_var(src.read)):
                eid = read_var(src.read)
                if eid in self.actors:
                    self.actors[eid]['removed'] = True
        elif kind == 120:
            sound = read_var(src.read)
            name = self.sounds.get(sound-1) if sound else src.read(read_var(src.read)).decode().removeprefix('minecraft:')
            if name == 'entity.creeper.primed':
                for a in self.actors.values():
                    if a['mob']=='creeper' and not a['removed']:
                        a['sounds'].append(now)
        return kind,raw

    def fence(self):
        self.ping += 1
        tag = struct.pack('>Q',self.ping)
        self.send(13)
        self.send(38,tag)
        stop = monotonic()+12
        while self.pong != tag:
            self.observe()
            assert monotonic() < stop, 'ping timed out'

    def wait_for(self, test, label):
        stop = monotonic()+12
        while not test():
            sleep(.1)
            self.fence()
            assert monotonic() < stop, (label,len(self.actors))

    def setup(self, distance):
        self.login()
        self.phase('login')
        self.warp(0,160,0)
        for cmd in ['gamerule minecraft:spawn_mobs false','time set midnight',
                    'weather clear', 'fill -14 159 -14 23 159 14 obsidian',
                    f'effect give {PROBE} resistance 600 4 true']:
            self.issue(cmd)
        self.settings(distance)
        self.phase('arena')
        assert self.radius == distance
        self.switch(False)

    def clear(self):
        self.issue('difficulty peaceful')
        self.wait_for(lambda: all(a['removed'] for a in self.actors.values()), 'remove old mobs')
        self.actors.clear()
        self.explosions.clear()

    def spawn(self, name, x, z):
        extra = ''
        if name in BOW:
            extra = ',equipment:{mainhand:{id:"minecraft:bow",count:1}}'
        if name in ('slime','magma_cube'):
            extra = ',Size:1'
        self.issue(f'summon minecraft:{name} {x+.5} 160 {z+.5} '+ '{PersistenceRequired:1b'+extra+'}')


SPECIES = {v[0] for v in CASES.values()}


def trial(c, label):
    name, distance, seconds = CASES[label]
    c.clear()
    if name == 'spider' or label == 'skeleton_far':
        c.issue('time set '+('noon' if label=='spider_day' else 'midnight'))
    c.issue('fill 6 160 -12 6 164 12 '+('obsidian' if label.endswith('_wall') else 'air'))
    c.issue('difficulty normal')
    c.spawn(name,distance,0)
    c.wait_for(lambda: c.actors, label)
    assert len(c.actors)==1
    a = next(iter(c.actors.values()))
    assert a['mob']==name and a['path'][0][1:]==(distance+.5,160.,.5)
    start = a['born']
    stop = start+seconds
    while monotonic() < stop and not a['removed']:
        c.observe()
    c.fence()
    path = [(round(t-start,3),round(x-.5,4),round(y-160,4),round(z-.5,4))
            for t,x,y,z in a['path'] if t<=stop]
    def times(events):
        return [round(t-start,3) for t in events if start<=t<=stop]
    row = dict(min_distance=round(min(hypot(x,z) for t,x,y,z in path),3),
               lateral=round(max(abs(z) for t,x,y,z in path),3),
               height=round(max(y for t,x,y,z in path),3),
               shots=times(a['shots']), swings=times(a['swings']),
               prime=times(a['sounds']), blast=times(c.explosions))
    print(label,row,flush=True)
    return dict(**row,path=path)


FOOD = {'cow': 'wheat', 'sheep': 'wheat', 'pig': 'carrot', 'chicken': 'wheat_seeds'}


def pasture(c, repeats):
    items = {r['name'].split(':')[-1]: r['id']
             for r in json.loads((FULL/'data/items.json').read_bytes())['items']}
    c.switch(True)
    for slot,food in enumerate(FOOD.values()):
        c.send(57,struct.pack('>h',36+slot)+var(1)+var(items[food])+bytes(2))
    c.send(13)
    c.switch(False)
    rows = {k: [] for k in FOOD}
    for _ in range(repeats):
        for slot,(species,food) in enumerate(FOOD.items()):
            c.send(54,struct.pack('>h',slot))
            c.fence()
            c.spawn(species,7,0)
            c.wait_for(lambda: c.actors,species)
            assert len(c.actors)==1
            actor = next(iter(c.actors.values()))
            assert actor['mob']==species
            start = actor['born']
            while monotonic()-start < 6:
                c.observe()
            path = [[round(t-start,3),round(hypot(x-.5,z-.5),4)]
                    for t,x,y,z in actor['path'] if t<=start+6]
            assert path[0][1]==7.
            near = next((t for t,d in path if d<3),None)
            rows[species].append(dict(food=food,near=near,closest=min(d for t,d in path),path=path))
            print(species,food,near,path[-1],flush=True)
            c.send(54,struct.pack('>h',8))
            c.issue('kill @e[type=minecraft:'+species+']')
            c.wait_for(lambda: actor['removed'],'remove '+species)
            c.actors.clear()
    return rows


def capture(addr, console, labels, repeats, distance):
    with closing(Arena(addr,console)) as c:
        c.setup(distance)
        if labels is None:
            c.species = set(FOOD)
            return pasture(c, repeats)
        rows = {label: [] for label in labels}
        for _ in range(repeats):
            for label in labels:
                rows[label].append(trial(c,label))
        return rows


def main():
    cli = ArgumentParser(description=__doc__)
    role = cli.add_mutually_exclusive_group(required=True)
    role.add_argument('--reference',action='store_true')
    role.add_argument('--host')
    cli.add_argument('--exe',type=Path)
    cases = cli.add_mutually_exclusive_group()
    cases.add_argument('--case',choices=CASES,action='append')
    cases.add_argument('--farm',action='store_true')
    cli.add_argument('--repeat',type=int,choices=(1,2,3),default=1)
    cli.add_argument('--distance',type=int,choices=(3,8),default=8)
    cli.add_argument('output',type=Path)
    args = cli.parse_args()
    if not __debug__ or args.output.exists() or bool(args.exe)!=bool(args.host):
        cli.error('Use a new output, assertions and a staged binary with --host')
    labels = None if args.farm else args.case or list(CASES)
    stats = {}
    if args.reference:
        with vanilla(distance=args.distance,simulation=3,processors=4) as (addr,console):
            rows = capture(addr,console,labels,args.repeat,args.distance)
        binary = BUNDLE_DIGEST
    else:
        binary = digest(args.exe)
        ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=7',args.host]
        with fixture(ssh,full=True) as work:
            write_test_operator(ssh, work[0])
            with candidate(args.host,'vanilla',4,args.distance,simulation=3,full=True,reuse=work,
                           workers=4,workshop=True,worker_sky=True,share_terrain=3,stage_regions=True,
                           save_batch_frames=16,terrain_lanes=8,flight_lead=2,batch_light=True,
                           smooth_unload=True,arenas=8,guard=True,metrics=stats,executable=args.exe) as addr:
                rows = capture(addr,None,labels,args.repeat,args.distance)
        assert binary==digest(args.exe) and stats['save_images']['failed']==0
    with args.output.open('x') as out:
        json.dump(dict(binary=binary,distance=args.distance,repeat=args.repeat,rows=rows,stats=stats),out,indent=2)


if __name__=='__main__':
    main()
