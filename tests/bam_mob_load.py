#!/usr/bin/env python3
"""Measure active hostile AI, tick work and packet delivery at view 8 on ARM64."""
from argparse import ArgumentParser
from contextlib import closing
from math import cos, pi, sin
from pathlib import Path
from time import monotonic, sleep
import json
import struct

from bam_specialists import Observer
from anvil import _state
from beichen import candidate, fixture
from beichen_reference import write_test_operator
from beichen_view import duration_stats,interval_detail,timing
from protocol import string
from reference import PROBE, digest


POPULATIONS = {
    'standard': ('skeleton','zombie','zombie','zombie'),
    'land': ('spider','cave_spider','vex','villager','zombie','skeleton','spider','zombie'),
    'pool': ('drowned','guardian','drowned','drowned'),
}


class LoadObserver(Observer):
    def __init__(self, addr, console):
        super().__init__(addr,console)
        self.minimum_health = None
        self.health_updates = 0
        self.floor_begin=None
        self.floor_trace={}

    def issue(self,cmd):
        if cmd=='fill -14 159 -14 23 159 14 obsidian':
            self.floor_begin=monotonic()
            self.floor_trace=dict(before_age=self.clocks[-1][0] if self.clocks else None)
        return super().issue(cmd)

    def recv(self):
        kind,raw = super().recv()
        if self.state=='play':
            if self.floor_begin is not None:
                # Observe existing block packets without a new synchronization
                # point between the platform edit and the view expansion.
                if kind in (9,87) and (0,159,0) in self.overlay and 'first_ms' not in self.floor_trace:
                    self.floor_trace.update(first_ms=round((monotonic()-self.floor_begin)*1000,2),
                                            update_age=self.clocks[-1][0] if self.clocks else None)
                if kind==116 and 'first_ms' in self.floor_trace:
                    self.floor_trace['after_age']=self.clocks[-1][0]
                    self.floor_begin=None
            if kind==107:
                hp = struct.unpack_from('>f',raw)[0]
                self.health_updates += 1
                if self.minimum_health is None or hp<self.minimum_health:
                    self.minimum_health = hp
                    if hp<20:
                        print('Player health',hp,'updates',self.health_updates,flush=True)
                assert hp>0, 'Load target died'
            if kind==70:
                raise AssertionError('Load target received a death packet')
        return kind,raw


def grow(c, goal, population):
    for i in range(len(c.actors),goal):
        angle = (i%16)*pi/8
        radius = 9 + i//16
        x,z = (round(radius*f(angle),3) for f in (cos,sin))
        name = population[i%len(population)]
        y = 164 if name=='vex' else 163 if name=='guardian' else 160
        gear = ',equipment:{mainhand:{id:"minecraft:bow",count:1}}' if name=='skeleton' else ''
        data = '{PersistenceRequired:1b,Invulnerable:1b'+gear+'}'
        c.send(7,string(f'summon minecraft:{name} {x+.5} {y} {z+.5} {data}'))
        if i%4==3:
            c.fence()
            sleep(.2)
    c.wait_for(lambda: len(c.actors)>=goal,'spawns')
    assert len(c.actors)==goal and all(not a['removed'] for a in c.actors.values())


def leg(c, goal, seconds, profile):
    population = POPULATIONS[profile]
    grow(c,goal,population)
    for species in sorted(set(population)):
        c.issue('effect give @e[type=minecraft:'+species+'] resistance 300 4 true')
    # Drain ages buffered during effect setup. Start motion and tick timing
    # from the same fresh clock even when one read delivers several ages.
    c.fence()
    c.clocks.clear()
    c.wait_for(lambda: c.clocks,'first age')
    c.clocks[:] = c.clocks[-1:]
    start = c.clocks[0][0]
    n = len(c.teleports)
    wire_start = c.wire
    origin = monotonic()
    response_ns=[]
    while c.clocks[-1][0] < start+seconds*20:
        now = monotonic()
        assert now-origin < 2*seconds+5
        angle = (now-origin)*pi/5
        c.send(31,struct.pack('>dddffB',.5+5*sin(angle),160.,.5+5*cos(angle),0.,0.,1))
        c.fence()
        # The existing ping follows the movement on the same connection.
        # This includes transport and client reads, and excludes rendering.
        elapsed=monotonic()-now
        response_ns.append(round(elapsed*1e9))
        sleep(max(0.,.05-elapsed))
    assert len(c.teleports)==n and len(c.actors)==goal
    missing = [(a['mob'], a['path'][-1][1:]) for a in c.actors.values() if a['removed']]
    assert not missing, (goal, missing)
    values = list(c.actors.values())
    active = sum(any(t>=origin for t,*_ in mob['path']) for mob in values)
    def events(name):
        return sum(t>=origin for mob in values for t in mob[name])
    updates = sum(t >= origin for mob in values for t,*_ in mob['path'])
    row = dict(mobs=goal, moving=active, arrows=events('shots'), swings=events('swings'),
               wire_bytes=c.wire-wire_start, position_updates=updates,
               clocks=[(t-origin, age) for age,t in c.clocks])
    row['move_to_pong'] = dict(samples=len(response_ns),**duration_stats(response_ns))
    row['minimum_health'] = c.minimum_health
    row['health_updates'] = c.health_updates
    row['beams'] = sum(t>=origin and name=='beam' for t,_,name in c.signals)
    row['by_type'] = {}
    for name in sorted(set(population)):
        matching = [a for a in values if a['mob']==name]
        assert len(matching)==goal*population.count(name)//len(population)
        row['by_type'][name] = dict(count=len(matching),
            moving=sum(any(t>=origin for t,*_ in mob['path']) for mob in matching))
    print('Activity',goal,active,row['arrows'],row['swings'],row['beams'],row['by_type'],flush=True)
    assert active>=goal//2 and row['swings'], 'Expected active navigation and melee'
    assert (row['beams'] if profile=='pool' else row['arrows']), 'Expected ranged attackers'
    return row


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--host',required=True)
    p.add_argument('--exe',required=True,type=Path)
    p.add_argument('--obstacles',action='store_true',
                   help='Require mobs to route around four low barriers with a sight line')
    p.add_argument('--profile',choices=POPULATIONS,default='standard')
    p.add_argument('--seconds',type=int,default=20,choices=range(10,61))
    args = p.parse_args()
    if args.profile=='pool' and args.obstacles:
        p.error('Use the open tank for the pool workload')
    if not __debug__ or args.output.exists() or args.host.startswith('-'):
        p.error('Enable assertions and use a trusted host and a fresh output')
    binary = digest(args.exe)
    stats = {}
    ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=7',args.host]
    with fixture(ssh,full=True) as work:
        write_test_operator(ssh,work[0])
        with candidate(args.host,'vanilla',4,8,simulation=3,full=True,reuse=work,workers=4,
                       workshop=True,worker_sky=True,share_terrain=3,stage_regions=True,
                       save_batch_frames=16,terrain_lanes=8,flight_lead=2,batch_light=True,
                       smooth_unload=True,arenas=8,guard=True,trace_flight=True,
                       metrics=stats,executable=args.exe) as addr, closing(LoadObserver(addr,None)) as c:
            c.setup(8)
            arena_ready = c.clocks[-1][0]
            stats['floor_update']=c.floor_trace
            c.floor_begin=None
            for box in ('-14 160 -14 -14 164 14','14 160 -14 14 164 14',
                        '-14 160 -14 14 164 -14','-14 160 14 14 164 14'):
                c.issue('fill '+box+' obsidian')
            c.species = set(POPULATIONS[args.profile])
            if args.profile=='pool':
                c.issue(f'effect give {PROBE} water_breathing 600 0 true')
                c.box('-13 160 -13 13 164 13','water',(0,161,0))
                assert c.state_at((0,161,0))==_state('minecraft:water')
            if args.obstacles:
                from bam_navigation import install, slit
                # Four walls around the moving player. The four diagonal exits
                # stay open and an eye-height slit preserves initial detection.
                sides = slit(6,-4,4) + slit(-6,-4,4)
                install(c,sides)
                for z in (-6,6):
                    for y in (160,162):
                        c.issue(f'fill -4 {y} {z} 4 {y} {z} stone')
                c.wait_for(lambda: all(c.state_at((0,y,z))==c.state_at((6,y,0))
                                       for z in (-6,6) for y in (160,162)), 'barriers')
            c.issue('difficulty normal')
            rows = [leg(c,n,args.seconds,args.profile) for n in (16,32,64)]
    trace = stats['flight_ns']
    assert len(trace)==stats['all_ticks']['count'] and stats['save_images']['failed']==0
    # Preserve the worst start-to-start gap outside the measured legs too.
    stats['longest_interval'] = dict(**interval_detail(trace),
                                     arena_ready=arena_ready, first_leg=rows[0]['clocks'][0][1])
    for row in rows:
        row['server'] = timing(trace,row['clocks'])
        assert row['server']['ticks']>=args.seconds*20
        print(row['mobs'],row['server'],flush=True)
    assert digest(args.exe)==binary
    with args.output.open('x') as out:
        json.dump(dict(binary=binary,rows=rows,profile=args.profile,obstacles=args.obstacles,stats=stats),out,indent=2)


if __name__=='__main__':
    main()
