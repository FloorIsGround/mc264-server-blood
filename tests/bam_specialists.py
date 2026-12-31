#!/usr/bin/env python3
"""Observe target acquisition, flight, climbing, swimming and threat avoidance over protocol 779."""
from contextlib import closing
from io import BytesIO
from math import hypot
from time import monotonic
import struct

from anvil import _state
from bam_mob_encounters import Arena
from bam_navigation import run_probe
from beichen_blazes import vector
from protocol import read_var
from reference import PROBE


# Species, horizontal start, height above the floor, observation duration.
CASES = {
    'spider_day': ('spider',9,0,5),
    'cave_day': ('cave_spider',9,0,5),
    'cave_dark': ('cave_spider',9,0,7),
    'spider_climb': ('spider',11,0,9),
    'villager_threat': ('villager',6,0,7),
    'villager_hidden': ('villager',6,0,7),
    'vex_dive': ('vex',9,5,10),
    'vex_wall': ('vex',9,5,10),
    'blaze_high': ('blaze',11,5,7),
    'ghast_level': ('ghast',14,0,7),
    'ghast_high': ('ghast',14,5,7),
    'drowned_day': ('drowned',8,0,6),
    'drowned_dark': ('drowned',8,0,7),
    'drowned_pool': ('drowned',8,3,9),
    'guardian_pool': ('guardian',9,3,8),
    'guardian_hidden': ('guardian',9,3,6),
}
WET = {'guardian_pool','guardian_hidden','drowned_pool'}


class Observer(Arena):
    def __init__(self, addr, console):
        super().__init__(addr,console)
        self.species = {case[0] for case in CASES.values()} | {'zombie'}
        self.signals = []

    def recv(self):
        kind,raw = super().recv()
        if self.state=='play':
            src = BytesIO(raw)
            if kind==35:
                eid,event = struct.unpack('>iB',raw)
                if eid in self.actors and event==21:
                    self.signals.append((monotonic(),eid,'beam'))
            elif kind==1:
                read_var(src.read)
                src.read(16)
                name = self.types[read_var(src.read)]
                if name in ('small_fireball','fireball'):
                    src.read(24)
                    vector(src)
                    src.read(3)
                    owner = read_var(src.read)
                    if owner in self.actors:
                        self.signals.append((monotonic(),owner,name))
        return kind,raw

    def box(self, bounds, material, point):
        self.issue(f'fill {bounds} {material}')
        state = _state('minecraft:'+material)
        self.wait_for(lambda:self.state_at(point)==state,(bounds,material,point))

    def pool(self, wet):
        if wet:
            for bounds in ('-4 160 -6 15 165 -6','-4 160 6 15 165 6',
                           '-4 160 -5 -4 165 5','15 160 -5 15 165 5'):
                self.issue('fill '+bounds+' obsidian')
            self.box('-3 160 -5 14 165 5','water',(0,161,0))
        else:
            self.box('-4 160 -6 15 165 6','air',(0,161,0))


def trial(c, label):
    name,x,y,seconds = CASES[label]
    c.signals.clear()
    c.issue('time set '+('noon' if label.endswith('_day') or label=='drowned_pool' else 'midnight'))
    c.issue('difficulty normal')
    hidden = label.endswith('_hidden')
    wall = '4 160 -12 4 169 12'
    if hidden:
        c.box(wall,'obsidian',(4,161,0))
    if name=='villager':
        c.issue('summon zombie 1.5 160 0.5 {NoAI:1b,PersistenceRequired:1b}')
        c.wait_for(lambda:any(a['mob']=='zombie' for a in c.actors.values()),'threat')
    c.issue(f'summon minecraft:{name} {x+.5} {160+y} 0.5 '+ '{PersistenceRequired:1b}')
    c.wait_for(lambda:any(a['mob']==name for a in c.actors.values()),label)
    [(eid,actor)] = [(eid,a) for eid,a in c.actors.items() if a['mob']==name]
    start = actor['born']
    assert actor['path'][0][1:]==(x+.5,160+y,.5)
    barrier = None
    if label=='spider_climb':
        barrier = '4 160 -12 4 162 12'
    if label=='vex_wall':
        barrier = wall
    changed = None
    while monotonic()-start<seconds and not actor['removed']:
        c.observe()
        if barrier and changed is None and actor['path'][-1][1]<x:
            c.box(barrier,'obsidian',(4,161,0))
            changed = round(monotonic()-start,3)
    c.fence()
    path = [[round(t-start,3),round(u-.5,4),round(v-160,4),round(w-.5,4)]
            for t,u,v,w in actor['path'] if t-start<=seconds]
    swings = [round(t-start,3) for t in actor['swings'] if t-start<=seconds]
    signals = [(k,round(t-start,3)) for t,i,k in c.signals if i==eid and t-start<=seconds]
    row = dict(near=round(min(hypot(u,w) for _,u,_,w in path),3),
               far=round(max(hypot(u-1,w) for _,u,_,w in path),3),
               low=min(p[2] for p in path),high=max(p[2] for p in path),
               swings=swings,signals=signals,wall_s=changed,removed=actor['removed'])
    print(label,row,flush=True)
    if name=='villager':
        c.issue('kill @e[type=minecraft:villager]')
        c.wait_for(lambda:actor['removed'],'villager removal')
    c.clear()
    if hidden or barrier:
        if label in WET:
            c.pool(False)
        c.box(barrier or wall,'air',(4,161,0))
    return dict(**row,path=path)


def capture(addr,console,labels,repeat):
    with closing(Observer(addr,console)) as c:
        c.setup(8)
        c.issue('gamerule minecraft:mob_griefing false')
        c.issue(f'effect give {PROBE} water_breathing 600 0 true')
        c.issue(f'effect give {PROBE} fire_resistance 600 0 true')
        rows = {k:[] for k in labels}
        wet = False
        for _ in range(repeat):
            for label in labels:
                if wet!=(label in WET):
                    wet = label in WET
                    c.pool(wet)
                rows[label].append(trial(c,label))
                if label=='guardian_hidden':
                    wet = False
        return rows


if __name__=='__main__':
    run_probe(__doc__,CASES,capture)
