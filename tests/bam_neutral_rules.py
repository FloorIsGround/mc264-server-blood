#!/usr/bin/env python3
"""Compare neutral mob anger memory and target choice through death and respawn."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import struct

from bam_gate_rules import Gate
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from protocol import read_var, var
from reference import PROBE


class Fighter(Gate,Inspector):
    def __init__(self,addr,name=PROBE):
        super().__init__(addr,name)
        self.hit_by=[]

    def recv(self):
        kind,data=super().recv()
        if self.state=='play' and kind==26:
            b=BytesIO(data)
            who,_,cause=[read_var(b.read) for _ in range(3)]
            if who==self.eid:
                self.hit_by.append(cause-1)
        return kind,data

    def memory(self,mob):
        tag=self.query(mob)
        angry=tag.get('angry_at')
        target='none' if angry is None else 'player' if angry==self.identity else 'other'
        return [tag.get('anger_end_time',-1)>self.age,target]

    def die(self):
        n=self.killed
        self.issue('kill '+self.name)
        self.wait(lambda:self.killed==n+1,'killed')
        self.settle(.25)
        m=len(self.transitions)
        self.send(12,var(0))
        self.wait(lambda:len(self.transitions)>m,'respawn')
        self.settle(.45)

    def strike(self,kind):
        self.actors.clear()
        self.issue(f'summon {kind} 0.5 160 2.7 {{PersistenceRequired:1b,Tags:["victim"]}}')
        self.wait(lambda:kind in self.actors.values(),'target')
        mob=next(e for e,k in self.actors.items() if k==kind)
        self.send(1,var(mob))
        self.settle(.57)
        return mob


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Fighter(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('difficulty normal')
        c.issue('time set midnight')
        c.issue(f'spawnpoint {PROBE} 0 160 0')
        c.issue('gamemode survival')
        c.issue('gamerule universal_anger false')
        c.issue('fill -5 160 6 7 162 6 glass')
        c.settle(.5)
        c.identity=c.query(c.eid).get('UUID')
        assert c.identity and len(c.identity)==16
        for animal in ('wolf','zombified_piglin','iron_golem'):
            for forgive in (True,False):
                c.issue('gamerule forgive_dead_players '+str(forgive).lower())
                c.warp(.5,160.,.5)
                c.settle(.4)
                mob=c.strike(animal)
                before=c.memory(mob)
                c.die()
                after=c.memory(mob)
                c.issue('kill @e[tag=victim]')
                c.settle(.28)
                label=f'{animal} forgive={forgive}'
                out[label]=[before,after]
                print(label,out[label],flush=True)
        c.issue('gamerule forgive_dead_players true')
        with closing(Fighter(addr,'NearbyGuest')) as guest:
            guest.join()
            c.issue(f'gamemode survival {guest.name}')
            c.issue(f'tp {guest.name} 0.5 160 4.5')
            guest.wait(lambda:guest.pos==(.5,160.,4.5),'bystander')
            for enabled in (False,True):
                c.issue('gamerule universal_anger '+str(enabled).lower())
                c.warp(.5,160.,.5)
                c.settle(.5)
                guest.hit_by.clear()
                mob=c.strike('zombified_piglin')
                c.die()
                c.issue('gamemode spectator')
                c.settle(2.6)
                guest.settle(.24)
                out[f'bystander attacked={enabled}']=mob in guest.hit_by
                print('guest hit',enabled,guest.hit_by,mob,flush=True)
                c.issue('kill @e[tag=victim]')
                c.issue('gamemode survival')
                c.settle(.5)
    if args.reference:
        assert all(out[f'wolf forgive={v}'][0][0] for v in (False,True))
        assert out['wolf forgive=False'][1][0] and not out['wolf forgive=True'][1][0]
        assert not out['bystander attacked=False'] and out['bystander attacked=True']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
