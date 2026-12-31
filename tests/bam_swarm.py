#!/usr/bin/env python3
"""Paired protocol 779 probes for selectors, consumables and Survival landings."""
from argparse import ArgumentParser
from contextlib import closing
from time import sleep
from io import BytesIO
import struct

from anvil import _state
from bam_market import Visitor, add_guest
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from protocol import read_var, var
from reference import PROBE


class Explorer(Visitor,Inspector):
    speed=False
    fall_cm=0
    responses=0

    def recv(self):
        kind,data=super().recv()
        if self.state=='play' and kind in (80,136):
            src=BytesIO(data)
            if read_var(src.read)==self.eid and read_var(src.read)==0:
                self.speed=kind==136
        if self.state=='play' and kind==4:
            src=BytesIO(data)
            num=lambda:read_var(src.read)
            for _ in range(num()):
                category,stat,value=num(),num(),num()
                if (category,stat)==(8,10):
                    self.fall_cm=value
            assert not src.read()
            self.responses+=1
        return kind,data

    def distance_fallen(self):
        prev=self.responses
        self.send(12,var(1))
        self.wait(lambda:self.responses>prev,'statistics')
        return self.fall_cm

    def stack(self,src):
        # This fixture uses a nested item template with one scalar stack-size patch.
        start=src.tell()
        num=lambda:read_var(src.read)
        count=num()
        if count:
            item,added,removed=num(),num(),num()
            if added==1 and removed==0 and num()==25:
                assert self.names[item]=='honey_bottle'
                assert self.names[num()]=='glass_bottle'
                payload=[num() for _ in range(5)]
                assert payload==[3,1,0,1,16],payload
                return ['honey_bottle',count,0]
        src.seek(start)
        return super().stack(src)

    def use_main(self):
        self.seq+=1
        self.send(67,var(0)+var(self.seq)+struct.pack('>ff',0.,0.))

    def warp(self,x,y,z):
        dest=(x+.5,float(y),z+.5)
        n=len(self.teleports)
        self.issue('tp '+PROBE+' '+' '.join(map(str,dest)))
        self.wait(lambda:len(self.teleports)>n and self.pos==dest,('warp',dest))
        self.settle(.15)


def levels(c,out):
    c.issue('experience set '+PROBE+' 7 levels')
    c.wait(lambda:c.xp[1]==7,'level setup')
    controls=['@a','@a[level=7]','@p[level=5..7]','@e[level=7..]','@s[level=..6]',
              '@a[level=8..]','@a[level=..-1]','@a[level=7,level=7]']
    for x,sel in enumerate(controls):
        c.issue(f'execute if entity {sel} run setblock {x} 160 3 gold_block')
    c.settle(.6)
    for x,sel in enumerate(controls):
        out['execute '+sel]=c.state_at(x,160,3)==_state('minecraft:gold_block')
    assert out['execute @a'],c.feedback[-3:]


def meals(addr,admin,out):
    # Join after switching away from Peaceful. Peaceful adds one saturation point
    # per second, so measuring the original player's absolute value is racy.
    with closing(Explorer(addr,'MealGuest')) as guest:
        guest.join()
        admin.issue('tp MealGuest 3.5 160 2.5')
        guest.phase('diner',(0,0),(3.5,160.,2.5))
        eat(admin,guest,out)
    admin.issue('gamemode survival '+PROBE)
    admin.wait(lambda:admin.gamemode==0,'Survival')


def eat(admin,c,out):
    # A custom component supplied through a real creative slot, then used in Survival.
    nested=var(c.items['glass_bottle'])+bytes([3,1,0,1,16])
    patch=bytes([1,0,25])+var(len(nested))+nested
    c.send(57,struct.pack('>h',36)+var(1)+var(c.items['honey_bottle'])+patch)
    c.set_slot(37,'golden_apple')
    c.choose(0)
    admin.issue('gamemode survival '+c.name)
    c.wait(lambda:c.gamemode==0,'Survival')
    c.inputs(1)
    start=admin.query(c.eid)
    out['initial food']=[start['foodLevel'],round(struct.unpack('>f',start['foodSaturationLevel'])[0],3)]
    assert c.windows[0][36][:2]==['honey_bottle',1],c.sparse()
    for slot,item in enumerate(['honey_bottle','golden_apple']):
        c.choose(slot)
        c.use_main()
        c.settle(2.4)
        c.inputs(1)
        stack=c.windows[0][36+slot]
        assert not stack or stack[0]!=item,c.sparse()
        out['remaining '+item]=stack
        tags=admin.query(c.eid)
        out['food '+item]=[tags['foodLevel'],round(struct.unpack('>f',tags['foodSaturationLevel'])[0],3)]


def falls(c,out):
    for x,support,sneak in [(1,'obsidian',False),(2,'slime_block',False),(3,'slime_block',True)]:
        c.issue(f'setblock {x} 159 -2 {support}')
        c.issue('effect give '+PROBE+' instant_health 1 4 true')
        c.wait(lambda:c.health and c.health[0]==20,'heal')
        c.warp(x,168,-2)
        c.send(43,bytes([32 if sneak else 0]))
        c.settle(.2)
        before=c.distance_fallen()
        n=len(c.teleports)
        y,v=168.,0.
        while y>160:
            v=(v-.08)*.98
            y=max(160.,y+v)
            c.send(31,struct.pack('>dddffB',x+.5,y,-1.5,0.,0.,int(y==160)))
            c.send(13)
            sleep(.05)
        c.settle(.5)
        assert len(c.teleports)==n,'fall was corrected'
        out[f'fall {support} sneak={sneak}']=c.health[0]
        out[f'fall cm {support} sneak={sneak}']=c.distance_fallen()-before
        c.send(43,bytes(1))
    assert out['fall obsidian sneak=False']<20


def effects(c,out):
    for amp in (0,32,4):
        c.issue('effect give '+PROBE+' instant_health 1 4 true')
        c.wait(lambda:c.health[0]==20,'heal')
        c.settle(.55)
        c.issue(f'damage {PROBE} 8 minecraft:generic')
        c.wait(lambda:c.health[0]==12,'damage')
        c.issue(f'effect give {PROBE} regeneration 2 {amp} true')
        c.settle(2.45)
        out[f'regeneration {amp}']=c.health[0]
    c.issue('effect clear '+PROBE)
    c.issue('gamemode creative '+PROBE)
    c.wait(lambda:c.gamemode==1,'Creative')


def aquatic(c,out):
    c.issue('weather clear')
    for x,mode in [(6,'dry'),(9,'disabled'),(12,'water')]:
        c.issue(f'fill {x-1} 160 6 {x+1} 162 8 glass')
        c.issue(f'fill {x} 160 7 {x} 162 7 '+('water' if mode=='water' else 'air'))
        seen=set(c.actors)
        ai='1b' if mode=='disabled' else '0b'
        c.issue(f'summon dolphin {x+.5} 160 7.5 {{Moistness:1,NoAI:{ai},PersistenceRequired:1b}}')
        def new_actor():
            return [i for i,k in c.actors.items() if k=='dolphin' and i not in seen]
        c.wait(new_actor,'dolphin')
        eid=new_actor()[0]
        c.settle(.4)
        tags=c.query(eid)
        moisture=tags.get('Moistness')
        out['dolphin moisture '+mode]=None if moisture is None else (
            moisture<=0 if mode=='dry' else moisture==(1 if mode=='disabled' else 2400))
        out['dolphin hurt '+mode]=struct.unpack('>f',tags['Health'])[0]<10


def beam(c,out):
    c.issue('fill -1 159 -1 1 159 1 iron_block')
    c.issue('setblock 0 160 0 beacon{primary_effect:"minecraft:speed"}')
    c.issue('fill 18 159 -1 23 159 1 obsidian')
    for x in (19.,21.5,21.125):
        c.warp(x-.5,160,0)
        c.issue('effect clear '+PROBE)
        c.settle(.35)
        c.settle(4.5)
        out['beacon '+str(x)]=c.speed
    c.issue('setblock 0 160 0 air')
    c.warp(1,160,7)


def disconnect(addr,admin,out):
    admin.issue('setblock 2 160 0 crafting_table')
    admin.settle(.4)
    with closing(Visitor(addr,'GridGuest')) as guest:
        add_guest(admin,guest,.5)
        admin.issue('give GridGuest oak_log 2')
        admin.issue('give GridGuest diamond 3')
        guest.settle(.6)
        guest.open((2,160,0))
        guest.inputs(37,1,38)
        setup=guest.sparse()
        assert guest.windows[guest.menu][0][:2]==['oak_planks',4],setup
        assert guest.cursor[:2]==['diamond',3],setup
        admin.fence()
        admin.drops.clear()
    admin.settle(.85)
    out['abrupt drops']=sorted(admin.drops.values())
    with closing(Visitor(addr,'GridGuest')) as again:
        again.join()
        again.settle(.85)
        again.inputs((1,2,3))
        out['grid rejoin']=again.sparse()


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Explorer(addr,PROBE)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('difficulty normal')
        c.issue('gamerule natural_health_regeneration false')
        c.issue('weather clear')
        c.settle(.3)
        levels(c,out)
        meals(addr,c,out)
        print('meals',list(out.items())[-5:],flush=True)
        for check in (falls,effects,aquatic,beam):
            check(c,out)
            print(check.__name__,list(out.items())[-6:],flush=True)
        disconnect(addr,c,out)
        print('disconnect',out['abrupt drops'],out['grid rejoin'],flush=True)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
