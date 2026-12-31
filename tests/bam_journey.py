#!/usr/bin/env python3
"""Compare the same non-OP Survival journey on two clean protocol 779 servers.

An operator constructs a course and withdraws. From the first log through
the restart only ordinary player packets are used.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from math import ceil, hypot
import struct

from anvil import _state
from bam_inventory import Player
from bam_session import add_arguments, compare, worlds
from beichen_mining import FINISH, START
from protocol import var
from reference import PROBE


BENCH=(-1,160,-3)
OVEN=(1,160,-3)
SPAWN=(.5,160.,.5)
NAME='BamTraveller'


class Traveller(Player):
    def __init__(self,addr):
        super().__init__(addr)
        self.name=NAME
        self.respawns=0
        self.reissue=set()

    def recv(self):
        kind,data=super().recv()
        if self.state=='play' and kind==85:
            self.respawns+=1
            # The dedicated server can resend the current window in the same dimension.
            # Retire each pre-respawn entry at most once, leaving new duplicate checks active.
            self.reissue=set(self.loaded)
            self.send(44)
        elif self.reissue and kind in (39,47):
            first,second=struct.unpack_from('>ii',data)
            key=(second,first) if kind==39 else (first,second)
            if key in self.reissue:
                self.reissue.remove(key)
                if kind==47:
                    self.loaded.pop(key,None)
        return kind,data

    def prepare(self,admin):
        admin.setup()
        for cmd in (
            'difficulty normal','time set noon','weather clear',
            'gamerule natural_health_regeneration false','gamerule keep_inventory false',
            'fill -2 160 -6 4 163 5 air','fill 0 160 -3 0 160 -1 oak_log','fill 0 160 -5 3 160 -4 stone',
            'fill -4 160 1 -4 164 7 glass','fill 4 160 1 4 164 7 glass',
            'fill -4 160 7 4 164 7 glass',
            'fill -4 160 1 -1 164 1 glass','fill 1 160 1 4 164 1 glass',
            'setblock 0 159 3 magma_block',
            'summon pig 2.5 160 -1.5 {NoAI:1b,Health:1.0f,PersistenceRequired:1b}',
            f'spawnpoint {NAME} 0 160 0',f'tp {NAME} 0.5 160 0.5',
            f'gamemode survival {NAME}',f'effect give {NAME} hunger 7 90 true',
            f'tp {PROBE} 5.5 160 5.5',
        ):
            admin.issue(cmd)
        admin.settle(.45)
        self.phase('course',(0,0),SPAWN)
        self.wait(lambda:self.gamemode==0 and 'pig' in self.actors.values(),'ready')
        self.walk(.5,.5)
        assert self.op==0 and not self.bag()
        print('Ready',self.pos,self.health,flush=True)

    def bag(self):
        assert self.menu==0 and not self.cursor,self.sparse()
        return self.counts()

    def counts(self):
        bag=Counter()
        for stack in self.windows[0][1:]:
            if stack:
                name,n,dmg=stack
                bag[name,dmg]+=n
        return bag

    def total(self,name):
        return sum(n for (key,d),n in self.counts().items() if key==name)

    def snapshot(self):
        return [[name,n,d] for (name,d),n in sorted(self.bag().items())]

    def marker(self,out,title):
        assert self.op==0
        rows=self.snapshot()
        print(title,rows,self.health,self.xp[2],flush=True)
        out[title]=rows

    def walk(self,x,z):
        sx,_,sz=self.pos
        n=max(1,ceil(hypot(x-sx,z-sz)/.2))
        for i in range(1,n+1):
            px,pz=sx+(x-sx)*i/n,sz+(z-sz)*i/n
            self.send(31,struct.pack('>dddffB',px,160.,pz,180.,36.,1))
            self.pos=px,160.,pz
            self.settle(.05)
        self.settle(.2)
        assert abs(self.pos[0]-x)<1e-5 and abs(self.pos[2]-z)<1e-5,(self.pos,x,z)

    def mine(self,x,z,kind,item,delay):
        pos=(x,160,z)
        assert self.state_at(*pos)==_state('minecraft:'+kind),pos
        n=self.total(item)
        self.action(START,pos,3)
        self.settle(delay)
        self.action(FINISH,pos,3)
        self.wait(lambda:self.state_at(*pos)==0,('mine',pos,kind),5)
        self.walk(x+.5,z+.5)
        self.wait(lambda:self.total(item)==n+1,('pickup',item,pos),5)

    def index(self,name):
        window=self.windows[self.menu]
        start=len(window)-36 if self.menu else 9
        for i in range(start,start+36):
            if window[i] and window[i][0]==name:
                return i
        raise AssertionError((name,self.sparse()))

    def select(self,name):
        idx=self.index(name)
        if idx<36:
            self.inputs((idx,7,2))
            idx=43
        self.choose(idx-36)

    def place(self,pos,name):
        self.select(name)
        x,y,z=pos
        self.use((x,y-1,z))
        self.wait(lambda:self.state_at(*pos)!=0,('place',name,pos))
        self.wait(lambda:self.total(name)==0,('consume',name))

    def distribute(self,name,slots):
        source=self.index(name)
        n=self.windows[self.menu][source][1]
        assert n>=len(slots),(name,n,slots)
        actions=[source,*[(i,1,0) for i in slots]]
        if n>len(slots):
            actions.append(source)
        self.inputs(*actions)
        assert not self.cursor,self.sparse()

    def make(self,name,*ingredients):
        for item,slots in ingredients:
            self.distribute(item,slots)
        stack=self.windows[self.menu][0]
        assert stack and stack[0]==name,(name,self.sparse())
        self.inputs((0,0,1))
        assert not self.cursor and not self.windows[self.menu][0],self.sparse()

    def tools(self,out):
        for z in (-1,-2,-3):
            self.mine(0,z,'oak_log','oak_log',3.15)
        self.marker(out,'01 wood')
        self.inputs(self.index('oak_log'),1,(0,0,1))
        assert self.total('oak_planks')==12,self.sparse()
        self.make('crafting_table',('oak_planks',[1,2,3,4]))
        self.close_menu()
        self.marker(out,'02 table')
        self.place(BENCH,'crafting_table')
        self.open(BENCH)
        self.make('stick',('oak_planks',[1,4]))
        self.make('wooden_pickaxe',('oak_planks',[1,2,3]),('stick',[5,8]))
        self.close_menu()
        self.marker(out,'03 tools')
        self.select('wooden_pickaxe')
        for z,xs in [(-4,range(4)),(-5,reversed(range(4)))]:
            for x in xs:
                self.mine(x,z,'stone','cobblestone',1.28)
        self.marker(out,'04 stone')
        self.walk(.5,-2.5)
        self.open(BENCH)
        self.make('furnace',('cobblestone',[1,2,3,4,6,7,8,9]))
        self.close_menu()
        self.place(OVEN,'furnace')
        self.marker(out,'05 furnace')

    def meal(self,out):
        self.walk(.5,-1.5)
        pig=next(eid for eid,name in self.actors.items() if name=='pig')
        self.choose(next(i for i in range(9) if not self.windows[0][36+i]))
        self.settle(.6)
        self.send(1,var(pig))
        self.wait(lambda:pig in self.dead,'pig death')
        self.walk(2.5,-1.5)
        self.wait(lambda:self.total('porkchop')>0,'raw drop')
        self.settle(.7)
        pork=self.total('porkchop')
        out['06 hunting']=[1<=pork<=3,self.xp[2]>0]
        print('Hunting',self.snapshot(),self.health,self.xp,flush=True)
        self.open(OVEN)
        self.distribute('porkchop',[0])
        self.distribute('oak_planks',[1])
        self.wait(lambda:self.windows[self.menu][2] is not None,'cooking',18)
        out['07 cooked']=self.windows[self.menu][2]
        self.inputs((2,0,1))
        self.close_menu()
        assert self.total('porkchop')==pork-1 and self.total('cooked_porkchop')==1,self.sparse()
        self.select('cooked_porkchop')
        before=self.health[1]
        out['08 hungry']=0<before<20
        assert before<20,('hunger',self.health)
        self.seq+=1
        self.send(67,bytes(1)+var(self.seq)+struct.pack('>ff',0.,0.))
        self.wait(lambda:self.total('cooked_porkchop')==0,'eat meal',6)
        self.settle(.35)
        out['09 fed']=[self.health[1]==min(before+8,20),self.health[2]>0]
        print('Ate',before,self.health,self.snapshot(),flush=True)

    def recover(self,out):
        self.walk(.5,-1.5)
        self.walk(.5,3.5)
        before=self.snapshot()
        self.wait(lambda:self.killed,'magma death',15)
        self.settle(1.1)
        out['10 death']=[self.killed,self.health[0]]
        print('Death',self.health,self.sparse(),flush=True)
        teleports=len(self.teleports)
        self.send(12,var(0))
        self.wait(lambda:self.respawns and len(self.teleports)>teleports,'respawn')
        self.settle(.7)
        out['11 respawn']=[list(self.pos),self.health[:2]]
        print('Respawn',self.pos,self.health,self.snapshot(),flush=True)
        # Record the exact wire height, including Java's forced-spawn offset.
        assert self.pos[0]==SPAWN[0] and self.pos[2]==SPAWN[2] and 160<=self.pos[1]<161
        # The death scatter is random. Cover the whole floor before
        # reporting a missing item, with a clear line through the doorway.
        self.walk(.5,3.5)
        for z,direction in [(2.5,1),(4.5,-1),(6.5,1)]:
            if self.snapshot()==before:
                break
            self.walk(.5-3*direction,z)
            self.walk(.5+3*direction,z)
        self.walk(.5,2.5)
        self.walk(.5,.5)
        if self.snapshot()!=before:
            self.walk(.5,-2.5)
            self.walk(.5,.5)
        self.settle(.8)
        print('Recovered',self.snapshot(),self.health,flush=True)
        out['12 recovered']=self.snapshot()==before
        assert out['12 recovered'],(before,self.snapshot())
        return before


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console):
            with closing(Traveller(addr)) as c:
                with closing(Player(addr)) as admin:
                    admin.join(console,operator=True)
                    c.join()
                    c.prepare(admin)
                c.tools(out)
                c.meal(out)
                before=c.recover(out)
            with closing(Traveller(addr)) as again:
                again.join()
                out['13 reconnect']=again.snapshot()==before
                print('Reconnect',again.snapshot(),flush=True)
        with launch() as (addr,console),closing(Traveller(addr)) as saved:
            saved.join()
            out['14 restart']=saved.snapshot()==before
            out['15 persisted blocks']=[saved.state_at(*pos) for pos in [BENCH,OVEN]]
            print('Restart',saved.snapshot(),out,flush=True)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
