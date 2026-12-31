#!/usr/bin/env python3
"""Check client death, post-death restrictions and cold joins in isolated Hardcore saves."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import struct

from bam_journey import Traveller
from bam_session import add_arguments,compare,worlds
from bam_tag_queries import Inspector
from protocol import read_var,var
from reference import PROBE


GUEST='LastHeart'
TARGET=(2,160,0)


class Mortal(Traveller):
    def __init__(self,addr):
        super().__init__(addr)
        self.name=GUEST
        self.abilities=None
        self.difficulty=None
        self.modes=[]

    def recv(self):
        k,body=super().recv()
        if self.state!='play':
            return k,body
        if k in (51,85):
            src=BytesIO(body)
            def num():
                return read_var(src.read)
            if k==51:
                src.read(5)
                for _ in range(num()):
                    src.read(num())
                for _ in range(3):
                    num()
                src.read(3)
            num()
            world=src.read(num()).decode()
            self.gamemode=num()
            last=num()-1
            self.modes.append([k,self.gamemode,last,world])
        elif k==66:
            self.abilities=body[0]
        elif k==40 and body[0]==3:
            self.modes.append([k,self.gamemode])
        elif k==11:
            self.difficulty=body[0]
        return k,body

    def summary(self):
        self.settle(.35)
        assert not self.op
        return [self.hardcore,self.difficulty,self.gamemode,self.abilities,self.login_flags[1]]


def exam(args):
    out={}
    def note(name,value):
        out[name]=value
        print(name,value,flush=True)

    with worlds(args,hardcore=True) as launch:
        with launch() as (addr,console),closing(Inspector(addr)) as op:
            op.join(console,operator=True)
            op.issue('gamemode creative '+PROBE)
            op.setup()
            op.issue('time set noon')
            op.issue('gamerule keep_inventory true')
            op.issue('gamerule spectators_generate_chunks true')
            op.issue('setblock 2 160 0 stone')
            op.settle(.45)
            with closing(Mortal(addr)) as c:
                c.join()
                note('login',c.summary())
                note('login history',list(c.modes))
                op.issue('spawnpoint '+GUEST+' 0 160 0')
                op.issue('tp '+GUEST+' 0.5 160 0.5')
                c.phase('arena',(0,0),(.5,160.,.5))
                op.issue('item replace entity '+GUEST+' weapon.mainhand with diamond_pickaxe')
                op.issue('difficulty easy')
                op.settle(.4)
                c.settle(.4)
                note('difficulty after attempt',c.difficulty)
                note('prepared',c.snapshot())
                c.send(12,var(0))
                c.settle(.4)
                note('respawn before death',[c.respawns,c.gamemode])
                op.issue('kill '+GUEST)
                c.wait(lambda:c.killed,'death packet')
                c.settle(.6)
                note('death',[c.killed,c.health[0]])
                teleports=len(c.teleports)
                c.modes.clear()
                c.send(12,var(0))
                c.wait(lambda:c.respawns and len(c.teleports)>teleports,'survival respawn')
                c.settle(.72)
                note('history',c.modes)
                note('respawn',c.summary())
                note('health',c.health[:2])
                note('after death',c.snapshot())
                c.send(31,struct.pack('>dddffB',*c.pos,-90.,0.,1))
                c.action(0,TARGET,4)
                c.settle(.58)
                c.action(3,TARGET,4)
                c.settle(.26)
                op.settle(.15)
                note('block after attempt',[op.state_at(*TARGET),c.state_at(*TARGET)])
                c.send(12,var(0))
                c.settle(.34)
                note('second respawn',[c.respawns,c.gamemode])
            op.settle(.6)
            with closing(Mortal(addr)) as fresh:
                fresh.join()
                note('reconnect',fresh.summary())
                note('reconnect history',fresh.modes)
        for key,force in [('cold',False),('forced',True)]:
            with launch(force_mode=force) as (addr,_),closing(Mortal(addr)) as saved:
                saved.join()
                note(key,saved.summary())
                note(key+' history',saved.modes)
                note(key+' items',saved.snapshot())
        if args.reference:
            assert out['login'][0] and out['login'][2]==0 and out['death']==[1,0]
            assert out['respawn'][2]==out['reconnect'][2]==out['cold'][2]==3
            assert out['block after attempt']==[1,1] and out['forced'][2]==0
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
