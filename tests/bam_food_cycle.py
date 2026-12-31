#!/usr/bin/env python3
"""Compare Survival food, starvation, recovery and a Peaceful transition with Java 26.4.1."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import struct

from bam_session import add_arguments,compare,worlds
from bam_tag_queries import Inspector
from protocol import read_var
from reference import PROBE


class Diner(Inspector):
    def __init__(self,addr):
        super().__init__(addr)
        self.pulses=[]
        self.difficulty=-1
        self.injuries=[]

    def recv(self):
        k,d=super().recv()
        if self.state!='play':
            return k,d
        if k==107:
            self.pulses.append(self.health.copy())
        elif k==11:
            self.difficulty=d[0]
        elif k==26:
            r=BytesIO(d)
            if read_var(r.read)==self.eid:
                self.injuries.append(self.tables['minecraft:damage_type'][read_var(r.read)].split(':')[-1])
        elif k==79:
            r=BytesIO(d)
            for _ in range(read_var(r.read)):
                self.actors.pop(read_var(r.read),None)
        return k,d

    def mode(self,name):
        self.issue('difficulty '+name)
        self.wait(lambda:self.difficulty==('peaceful','easy','normal','hard').index(name),'difficulty')

    def read_food(self):
        tag=self.query(self.eid)
        assert tag
        return [round(struct.unpack('>f',tag[k])[0],4) for k in
                ('Health','foodSaturationLevel','foodExhaustionLevel')]+[tag['foodLevel']]

    def fast(self):
        self.issue('effect give '+PROBE+' hunger 30 250 true')
        self.wait(lambda:self.health[1]==0,'empty stomach',25)
        self.issue('effect clear '+PROBE+' hunger')
        self.settle(.32)
        print('empty',self.health,flush=True)

    def wound(self,remaining):
        self.issue('effect give '+PROBE+' instant_health 1 4 true')
        self.wait(lambda:self.health[0]==20,'heal')
        self.settle(.22)
        self.issue(f'damage {PROBE} {20-remaining:g} minecraft:generic')
        self.wait(lambda:self.health[0]==remaining,('wound',remaining,self.health))
        self.injuries.clear()


def exam(args):
    out={}
    def record(key,value):
        out[key]=value
        print(key,value,flush=True)

    with worlds(args) as launch,launch() as (addr,console),closing(Diner(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('time set midnight')
        c.issue('weather clear')
        c.mode('normal')
        c.issue('gamemode survival '+PROBE)
        c.wait(lambda:c.gamemode==0 and c.health,'survival')
        c.settle(.7)
        # An operator can spend a variable number of ticks in Peaceful
        # before the arena is ready. Start each trace fully saturated.
        c.issue('effect give '+PROBE+' saturation 1 24 true')
        c.settle(1.3)
        c.issue('effect clear '+PROBE+' saturation')
        c.settle(.18)
        record('ready',c.read_food())
        assert out['ready']==[20.,20.,0.,20],out['ready']
        c.pulses.clear()
        c.issue('damage '+PROBE+' 18 generic')
        c.wait(lambda:c.health[0]==2,'damage')
        c.wait(lambda:c.health[2]==0,'exhausted saturation',17)
        c.settle(.3)
        # A saturation-only notification may be coalesced. Score each distinct
        # health change, keeping the entire trace in the local diagnostic log.
        print('recovery packets',c.pulses,flush=True)
        raised=[]
        for hp,_,_ in c.pulses:
            if hp>=2 and (not raised or hp>raised[-1]):
                raised.append(hp)
        record('recovery',raised)
        record('after recovery',c.read_food())
        c.issue('gamerule natural_health_regeneration false')
        c.mode('easy')
        c.fast()
        for name,hp in [('easy',10.5),('normal',1.5)]:
            c.mode(name)
            c.wound(hp)
            c.settle(4.44)
            record(name+' hit',[c.health[:2],c.injuries.copy()])
            c.settle(4.03)
            record(name+' floor',[c.health[:2],c.injuries.copy()])
        c.mode('peaceful')
        c.settle(1.4)
        record('regen disabled',c.health[:2])
        c.issue('gamerule natural_health_regeneration true')
        c.pulses.clear()
        c.settle(11.1)
        print('peaceful pulses',c.pulses,flush=True)
        record('peaceful restores health',c.health[0]>=10.5)
        record('peaceful restores food',c.health[1])
        record('peaceful food steps',sorted(set(p[1] for p in c.pulses if p[1])))
        c.issue('gamerule natural_health_regeneration false')
        c.mode('hard')
        c.issue('gamemode creative '+PROBE)
        c.settle(.3)
        types=('zombie','creeper','spider','cave_spider','skeleton','stray','wither_skeleton',
               'breeze','drowned','guardian','silverfish','blaze','witch','ravager','pillager',
               'enderman','zombified_piglin','piglin','piglin_brute','hoglin','shulker',
               'zombie_horse','camel_husk','zombie_nautilus','sulfur_cube','slime',
               'magma_cube','iron_golem','snow_golem','cow','wolf','villager')
        for i,mob in enumerate(types):
            pos=(-5.5+2*(i%8),160,2.5+3*(i//8))
            c.issue(f'summon {mob} {pos[0]} {pos[1]} {pos[2]} '
                    '{NoAI:1b,Silent:1b,Invulnerable:1b,PersistenceRequired:1b,IsImmuneToZombification:1b}')
            if i%5==4:
                c.settle(.1)
        c.settle(1.)
        first=set(c.actors.values())
        print('missing on Hard',sorted(set(types)-first),flush=True)
        c.mode('peaceful')
        c.settle(1.2)
        after=set(c.actors.values())
        for mob in types:
            record('presence '+mob,[mob in first,mob in after])
        c.mode('hard')
        c.issue('gamemode survival '+PROBE)
        c.settle(.68)
        c.fast()
        c.wound(1)
        c.settle(4.42)
        record('hard lethal',[c.health[0],c.killed,c.injuries.copy()])
    if args.reference:
        assert out['hard lethal'][1]==1 and len(out['recovery'])>10
        assert out['peaceful restores health'] and out['peaceful restores food']==20
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
