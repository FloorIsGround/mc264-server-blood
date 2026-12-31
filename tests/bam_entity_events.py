#!/usr/bin/env python3
"""Measure real death packets, TNT chains and client-visible block changes on protocol 779."""
from contextlib import closing
from io import BytesIO
from time import monotonic,sleep
import json
import struct

from anvil import _state
from bam_mob_encounters import Arena
from bam_navigation import run_probe
from beichen_data import FULL
from beichen_placements import changes
from protocol import read_var,var


CELLS = [(x,y,z) for x in range(1,8) for z in range(-3,4) for y in range(157,161)]


class Witness(Arena):
    def __init__(self, addr, console):
        super().__init__(addr,console)
        self.species = {'cow','pig','tnt'}
        self.timeline = []
        self.changed = set()

    def recv(self):
        kind,data = super().recv()
        if self.state!='play':
            return kind,data
        src = BytesIO(data)
        t = monotonic()
        if kind==35:
            eid,code = struct.unpack('>iB',data)
            if eid in self.actors:
                self.timeline.append((t,eid,'event',code))
        elif kind==102:
            eid = read_var(src.read)
            if eid in self.actors:
                self.timeline.append((t,eid,'meta',src.read().hex()))
        elif kind==79:
            for _ in range(read_var(src.read)):
                eid = read_var(src.read)
                if eid in self.actors:
                    self.timeline.append((t,eid,'removed',None))
        elif kind in (9,87):
            for x,y,z,state in changes(kind,data):
                if state==0:
                    self.changed.add((x,y,z))
        return kind,data

    def watch(self, seconds):
        end = monotonic()+seconds
        while monotonic()<end:
            sleep(.04)
            self.fence()

    def deaths(self, species):
        found = []
        for i,a in self.actors.items():
            if a['mob']!=species:
                continue
            events = [(t,k,v) for t,eid,k,v in self.timeline if eid==i]
            start = next((t for t,k,v in events if k=='event' and v==3),None)
            found.append(dict(death=start is not None,events=[
                [round(t-(start if start is not None else a['born']),3),k,v]
                for t,k,v in events if start is None or t>=start-.03]))
        return found


def kill(c):
    c.issue('summon minecraft:cow 2.5 160 0.5 {NoAI:1b,PersistenceRequired:1b}')
    c.wait_for(lambda:any(a['mob']=='cow' for a in c.actors.values()),'cow')
    c.watch(.3)
    c.issue('kill @e[type=minecraft:cow]')
    c.watch(1.55)
    return c.deaths('cow')


def ignite(c):
    c.switch(True)
    items = json.loads((FULL/'data/items.json').read_bytes())['items']
    flint = next(i['id'] for i in items if i['name'].split(':')[-1]=='flint_and_steel')
    c.send(57,struct.pack('>h',36)+var(1)+var(flint)+bytes(2))
    c.send(54,struct.pack('>h',0))
    c.send(13)
    c.issue('fill 1 156 -3 7 156 3 obsidian')
    c.issue('fill 1 157 -3 7 159 3 dirt')
    c.issue('fill 3 160 0 4 160 0 tnt')
    c.issue('summon minecraft:pig 3.5 160 1.5 {NoAI:1b,PersistenceRequired:1b}')
    c.wait_for(lambda:any(a['mob']=='pig' for a in c.actors.values()),'pig')
    c.watch(.3)
    before = {p:c.state_at(p) for p in CELLS}
    assert before[3,160,0]==before[4,160,0]==_state('minecraft:tnt')
    assert all(before[x,y,z]==_state('minecraft:dirt') for x,y,z in CELLS if y<160)
    c.changed.clear()
    origin = monotonic()
    c.click((3,160,0))
    c.watch(7.6)
    seen = {p:c.state_at(p) for p in CELLS}
    primed = [round(a['born']-origin,3) for a in c.actors.values() if a['mob']=='tnt']
    blasts = [round(t-origin,3) for t in c.explosions]
    return before,seen,dict(primed=primed,explosions=blasts,pig=c.deaths('pig'),
                            air_updates=len(c.changed.intersection(CELLS)))


def capture(addr,console,labels,repeat):
    rows = {label:[] for label in labels}
    for _ in range(repeat):
        with closing(Witness(addr,console)) as c:
            c.setup(8)
            if 'kill' in labels:
                cow = kill(c)
                rows['kill'].append(cow)
                print('cow',cow,flush=True)
            if 'tnt' not in labels:
                continue
            before,seen,result = ignite(c)
            print('live',result,flush=True)
        sleep(1)
        with closing(Witness(addr,console)) as other:
            other.login()
            other.phase('rejoin')
            other.warp(0,160,0)
            after = {p:other.state_at(p, fresh=True) for p in CELLS}
        removed = [p for p in CELLS if before[p]!=0 and after[p]==0]
        result.update(broken=len(removed), visible=sum(seen[p]==0 for p in removed),
                      stale=sum(seen[p]!=after[p] for p in CELLS))
        rows['tnt'].append(result)
        print('reloaded',result,flush=True)
    return rows


if __name__=='__main__':
    run_probe(__doc__,('kill','tnt'),capture)
