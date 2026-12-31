#!/usr/bin/env python3
"""Step on player and natural shriekers, inspect warnings, then reload the two players."""
from argparse import ArgumentParser
from contextlib import closing
from time import monotonic
import struct

from anvil import _state
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from reference import PROBE


class Visitor(Inspector):
    def __init__(self,addr,name=PROBE):
        super().__init__(addr,name)
        self.shrieks=0

    def recv(self):
        kind,raw=super().recv()
        if self.state=='play' and kind==48 and struct.unpack_from('>i',raw)[0]==3007:
            self.shrieks+=1
        return kind,raw

    def tp(self,x,y,z):
        old=len(self.teleports)
        self.issue(f'tp {self.name} {x} {y} {z}')
        self.wait(lambda:len(self.teleports)>old and self.pos==(x,y,z),'tp')
        self.send(31,struct.pack('>dddffB',x,y,z,0.,0.,1))
        self.settle(.2)

    def tracking(self,eid):
        data=self.query(eid)['warden_spawn_tracker']
        return [data.get('warning_level',0),data.get('cooldown_ticks',0)>0]

    def step(self,x):
        old=self.shrieks
        self.tp(x+.3,160.5,2.5)
        self.send(31,struct.pack('>dddffB',x+.6,160.5,2.5,0.,0.,1))
        self.settle(.27)
        self.tp(.5,160.,.5)
        return self.shrieks-old

    def active(self,x,wild,water=False):
        props=dict(can_summon=str(wild).lower(),shrieking='true',waterlogged=str(water).lower())
        return self.state_at(x,160,2)==_state(dict(id='minecraft:sculk_shrieker',properties=props))

    def rest(self):
        start=monotonic()
        while self.tracking(self.eid)[1]:
            assert monotonic()-start<12,'warning cooldown did not expire'
            self.settle(.4)


def put(c,guest,out,label,x,wild):
    fired=c.step(x)
    row=[fired,c.active(x,wild),c.tracking(c.eid),c.tracking(guest.eid)]
    out[label]=row
    print(label,row,flush=True)


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Visitor(addr)) as c,closing(Visitor(addr,'CaveCheck')) as guest:
            c.join(console,operator=True)
            c.setup()
            c.issue('gamerule random_tick_speed 0')
            c.issue('difficulty normal')
            c.issue('fill -11 159 -10 13 159 12 stone')
            c.issue('gamemode survival')
            c.settle(.3)
            guest.join()
            c.issue(f'tp {guest.name} 8.5 160 0.5')
            guest.settle(.65)
            c.issue('gamerule spawn_wardens false')
            for x in range(1,8):
                wild='true' if x!=1 else 'false'
                c.issue(f'setblock {x} 160 2 sculk_shrieker[can_summon={wild}]')
            c.settle(.55)
            c.tp(1.5,160.,1.5)
            out['walk past']=c.shrieks
            put(c,guest,out,'placed',1,False)
            put(c,guest,out,'disabled',2,True)
            c.issue('gamerule spawn_wardens true')
            c.issue('difficulty peaceful')
            c.settle(.3)
            put(c,guest,out,'peaceful',3,True)
            c.issue('difficulty normal')
            c.settle(.3)
            put(c,guest,out,'first',4,True)
            put(c,guest,out,'cooldown',5,True)
            c.settle(4.6)
            out['placed stays inert']=c.state_at(1,160,2)==_state('minecraft:sculk_shrieker')
            out['darkness']=any(e.get('id')=='minecraft:darkness'
                                for e in c.query(c.eid).get('active_effects',[]))
            c.rest()
            put(c,guest,out,'second',5,True)
        with launch() as (addr,console),closing(Visitor(addr)) as c:
            c.join(console,operator=True)
            c.issue('difficulty normal')
            c.issue('gamerule spawn_wardens true')
            c.issue('gamerule spawn_mobs false')
            c.settle(.5)
            out['reopened']=c.tracking(c.eid)[0]
            print('after reload',out['reopened'],flush=True)
            for name,x in [('third',6),('fourth',7)]:
                c.rest()
                fired=c.step(x)
                out[name]=[fired,c.tracking(c.eid)]
                print(name,out[name],flush=True)
            c.settle(5.3)
            out['wardens']=sum(t=='warden' for t in c.actors.values())
            print('final',out,flush=True)
    if args.reference:
        assert out['walk past']==0 and out['placed stays inert']
        assert out['first'][2:]==[[1,True],[1,True]] and out['cooldown'][0]==0
        assert out['reopened']==2 and out['wardens']==1 and out['darkness']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
