#!/usr/bin/env python3
"""Controlled Survival hits and merchant transactions on isolated protocol 779 servers."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from io import BytesIO
from math import hypot
from time import monotonic
import struct

from bam_inventory import Player
from bam_session import add_arguments,compare,worlds
from beichen_mobs import movement
from protocol import read_var,var
from reference import PROBE


class Visitor(Player):
    def __init__(self,addr,name):
        super().__init__(addr)
        self.name=name
        self.paths={}
        self.hurt=Counter()
        self.offers=[]
        self.merchant=None
        self.drops={}
        self.clocks=[]

    def recv(self):
        k,b=super().recv()
        if self.state!='play':return k,b
        src=BytesIO(b)
        num=lambda:read_var(src.read)
        if k==1:
            eid=num()
            src.read(16)
            num()
            if eid in self.actors:
                self.paths[eid]=[(monotonic(),*struct.unpack('>ddd',src.read(24)))]
        elif k in (36,55,56):
            eid=num()
            if eid in self.paths:
                path=self.paths[eid]
                path.append((monotonic(),*movement(k,src,path[-1][1:])))
        elif k==116:self.clocks.append((monotonic(),self.age))
        elif k==26:self.hurt[num()]+=1
        elif k==79:
            for _ in range(num()):self.actors.pop(num(),None)
        elif k==102:
            eid=num()
            if self.actors.get(eid)=='item':
                while (idx:=src.read(1)) and idx!=bytes([255]):
                    typ=num()
                    if idx==bytes([8]) and typ==7:
                        stack=self.stack(src)
                        if stack:self.drops[eid]=stack[:2]
                        break
                    if typ in (0,8):src.read(1)
                    elif typ in (1,20):num()
                    else:break
        elif k==54:
            self.offers=[]
            cid=num()
            def payment():
                name,count=self.names[num()],num()
                assert num()==0
                return [name,count]
            for _ in range(num()):
                a=payment()
                item=self.stack(src)
                second=payment() if src.read(1)==b'\x01' else None
                locked,uses,limit,xp,special,scale,demand=struct.unpack('>?iiiifi',src.read(25))
                self.offers.append([a,item,second,locked,uses,limit,xp,special,round(scale,4),demand])
            self.merchant=[num(),num(),*struct.unpack('>??',src.read(2))]
            assert not src.read() and cid==self.menu
        return k,b

    def open_shop(self,eid):
        self.offers=[]
        self.send(26,var(eid)+bytes(3))
        self.settle(.38)
        return bool(self.menu and self.menu in self.windows and self.offers)

    def select_offer(self,n):
        self.send(52,var(n))
        self.settle(.28)

    def snap(self):
        stacks=self.windows[self.menu]
        inv=Counter()
        for stack in (stacks[3:] if self.menu else stacks[9:45]):
            if stack:inv[stack[0]]+=stack[1]
        return [stacks[:3] if self.menu else [],dict(inv),self.cursor]


def add_guest(admin,c,x):
    c.join()
    admin.issue(f'gamemode survival {c.name}')
    admin.issue(f'tp {c.name} {x} 160 0.5')
    c.phase(c.name,(0,0),(x,160.,.5))
    c.wait(lambda:c.gamemode==0,'Survival')
    assert c.op==0


def summon(admin,c,kind,nbt):
    seen=set(c.actors)
    admin.issue(f'summon {kind} 2.5 160 0.5 '+nbt)
    def found():
        return [i for i,k in c.actors.items() if k==kind and i not in seen]
    c.wait(found,(kind,admin.feedback[-1:]))
    return found()[0]


def animals(admin,c,out,creative):
    c.settings(8)
    c.phase("full animal view")
    admin.fence()
    if creative:
        admin.issue(f'gamemode creative {c.name}')
        c.wait(lambda:c.gamemode==1,'creative')
    admin.issue('fill -16 159 -16 20 159 16 obsidian')
    admin.issue(f'tp {PROBE} -12.5 160 -12.5')
    c.settle(.55)
    c.clocks.clear()
    for kind in ('cow','sheep','pig','chicken','villager','rabbit','horse','cow_static'):
        eid=summon(admin,c,kind.split('_')[0],'{PersistenceRequired:1b'+(',NoAI:1b' if kind.endswith('_static') else '')+'}')
        c.settle(.21)
        start=monotonic()
        _,x,y,z=c.paths[eid][-1]
        c.send(1,var(eid))
        c.settle(2.55)
        admin.fence()
        c.settle(2.6)
        path=[(t-start,px,pz) for t,px,_,pz in c.paths[eid] if t>=start]
        samples=[(0,x,z),*path]
        def at(time):
            return next((u,v) for t,u,v in reversed(samples) if t<=time)
        travel=sum(hypot(u-a,v-b)for (t,u,v),(_,a,b) in zip(samples[1:],samples) if t>.65)
        out[kind]=dict(hits=c.hurt[eid],after_push=round(travel,2),
                       displacements=[round(hypot(u-x,v-z),2) for u,v in map(at,(.65,1,2,3,4,5))])
        print(kind,out[kind],flush=True)
        admin.issue(f'kill @e[type={kind.split("_")[0]},distance=..65]')
        c.settle(.24)
    if len(c.clocks)>1:
        (start,a),(end,b)=c.clocks[0],c.clocks[-1]
        print('clock',b-a,'ticks in',round(end-start,3),'seconds,',round((b-a)/(end-start),3),'TPS',flush=True)
    # Random routes differ between runs. Require a real hit and motion
    # after the initial impulse, with the stationary control unchanged.
    for kind,sample in out.items():
        assert sample['hits']==1,(kind,sample)
        if kind=='cow_static':assert sample['after_push']==0,sample
        else:assert sample['after_push']>1.0,(kind,sample)


OFFERS=('{NoAI:1b,PersistenceRequired:1b,VillagerData:{type:"minecraft:plains",profession:"minecraft:farmer",level:1},'
        'Offers:{Recipes:[{buy:{id:"minecraft:wheat",count:4},sell:{id:"minecraft:emerald",count:1},maxUses:2,xp:2,priceMultiplier:0.05f},'
        '{buy:{id:"minecraft:emerald",count:2},buyB:{id:"minecraft:book",count:1},sell:{id:"minecraft:bookshelf",count:1},maxUses:8,xp:1}]}}')


def shop(admin,c,b,out):
    eid=summon(admin,c,'villager',OFFERS)
    for item,count in [('wheat',13),('emerald',7),('book',4)]:
        admin.issue(f'give {c.name} {item} {count}')
    c.settle(.42)
    assert c.open_shop(eid),(c.menu,c.offers,c.feedback[-1:],admin.feedback[-1:])
    def record(key,v):
        out[key]=v
        print(key,v,flush=True)
    record('opening',[c.screen,c.merchant,c.offers])
    b.settle(.15)
    record('busy',b.open_shop(eid))
    if b.menu:b.close_menu()
    # Manual entry with the secondary payment first, without a selection hint.
    def find(key):
        return next(i for i,row in enumerate(c.windows[c.menu]) if i>=3 and row and row[0]==key)
    c.inputs(find('book'),0)
    c.inputs(find('emerald'),1)
    record('backwards',c.snap())
    c.close_menu()
    assert c.open_shop(eid)
    c.select_offer(0)
    record('wheat',c.snap())
    c.select_offer(1)
    record('switch',c.snap())
    c.inputs((2,0,1))
    record('two costs',c.snap())
    c.select_offer(0)
    c.inputs((2,0,1))
    record('limited',c.snap())
    c.close_menu()
    c.inputs((1,2,3))
    record('refund',c.snap())
    assert c.open_shop(eid)
    record('reopen',[c.merchant,c.offers])
    c.select_offer(1)
    record('refill',c.snap())
    c.close_menu()


def reopened(launch,out):
    with launch() as (addr,console),closing(Player(addr)) as admin,closing(Visitor(addr,'VisitorOne')) as c:
        admin.join(console,operator=True)
        c.join()
        assert not c.op
        c.wait(lambda:'villager' in c.actors.values(),'merchant survives')
        eid=next(i for i,k in c.actors.items() if k=='villager')
        assert c.open_shop(eid)
        out['restart']=[c.merchant,c.offers,c.snap()]
        print('restart',out['restart'],flush=True)
        c.close_menu()
        admin.issue(f'clear {c.name}')
        admin.issue(f'give {c.name} emerald 8')
        admin.issue(f'give {c.name} book 4')
        admin.issue(f'give {c.name} stone 2176')
        c.settle(.6)
        assert c.open_shop(eid)
        def half(name,dest):
            slot=next(i for i,r in enumerate(c.windows[c.menu]) if i>=3 and r and r[0]==name)
            c.inputs((slot,1,0),dest)
        half('emerald',0)
        half('book',1)
        out['full before']=c.snap()
        c.inputs((2,0,1))
        out['full after']=c.snap()
        print('full before/after',out['full before'],out['full after'],flush=True)
        c.close_menu()
        c.inputs((1,2,3))
        out['full refund']=c.snap()
        admin.issue(f'clear {c.name}')
        admin.issue('kill @e[type=villager,distance=..32]')
        c.settle(.5)
        farmer=summon(admin,c,'villager','{NoAI:1b,PersistenceRequired:1b,VillagerData:{type:"minecraft:plains",profession:"minecraft:farmer",level:1}}')
        assert c.open_shop(farmer),('generated farmer',c.offers)
        allowed={'wheat','potato','carrot','beetroot','emerald'}
        out['generated novice']=[c.merchant,len(c.offers),all(row[0][0] in allowed for row in c.offers)]
        print('generated farmer',c.offers,flush=True)
        c.close_menu()


def reputation(admin,a,b,out):
    eid=summon(admin,a,'villager',OFFERS)
    b.settle(.25)
    admin.issue(f'give {b.name} wheat 8')
    b.settle(.3)
    assert b.open_shop(eid)
    b.select_offer(0)
    out['before']=b.offers[0][7]
    # The attack is by an independent customer with an empty hand.
    a.send(1,var(eid))
    a.settle(.75)
    b.settle(.2)
    out['interrupted']=[a.hurt[eid],bool(b.menu)]
    if b.menu:b.close_menu()
    b.inputs((1,2,3))
    out['returned']=b.snap()
    assert a.open_shop(eid)
    out['attacker']=a.offers[0][7]
    a.close_menu()
    assert b.open_shop(eid)
    out['other']=b.offers[0][7]
    b.close_menu()
    print('reputation',out,flush=True)


def standing(launch,out):
    with launch() as (addr,console),closing(Player(addr)) as admin,closing(Visitor(addr,'VisitorOne')) as c:
        admin.join(console,operator=True)
        c.join()
        c.wait(lambda:'villager' in c.actors.values(),'merchant reload')
        eid=next(i for i,k in c.actors.items() if k=='villager')
        assert c.open_shop(eid)
        out['persisted']=c.offers[0][7]
        c.close_menu()
        admin.issue('kill @e[type=villager,distance=..32]')
        c.settle(.45)
        # A naturally ticking villager can take a profession at the composter.
        admin.issue('time set 3000')
        admin.issue('setblock 3 160 0 composter')
        admin.issue('setblock 2 160 1 glass')
        admin.issue('setblock 2 160 -1 glass')
        admin.issue('setblock 1 160 0 glass')
        admin.issue('setblock 2 162 0 glass')
        admin.issue('setblock 1 162 0 glass')
        admin.issue('setblock 3 162 0 glass')
        admin.issue(f'tp {c.name} 2.5 160 2.5')
        c.phase('customer',(0,0),(2.5,160.,2.5))
        farmer=summon(admin,c,'villager','{PersistenceRequired:1b}')
        c.settle(4.0)
        out['composter']=c.open_shop(farmer)
        print('workstation',out,'offers',c.offers,flush=True)
        if c.menu:c.close_menu()


def interrupted(addr,admin,c,out):
    eid=summon(admin,c,'villager',OFFERS)
    admin.issue(f'give {c.name} emerald 10')
    admin.issue(f'give {c.name} book 5')
    admin.issue(f'effect give {c.name} hero_of_the_village 120 0 true')
    c.settle(.55)
    assert c.open_shop(eid)
    c.select_offer(1)
    out['hero']=[row[7] for row in c.offers]
    out['payment']=c.snap()
    # Simulate a lost connection, without sending a container-close packet.
    admin.fence()
    admin.drops.clear()
    c.close()
    admin.settle(.8)
    out['recoverable']=sorted(admin.drops.values())
    with closing(Visitor(addr,c.name)) as again:
        again.join()
        again.settle(1.4)
        again.inputs((1,2,3))
        out['rejoin']=again.snap()
        out['shop free']=again.open_shop(eid)
        print('lost connection',out,flush=True)
        if again.menu:again.close_menu()


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Visitor(addr,PROBE)) as admin,closing(Visitor(addr,'VisitorOne')) as a:
            admin.join(console,operator=True)
            admin.setup()
            add_guest(admin,a,.5)
            admin.issue(f'tp {PROBE} -5.5 160 -4.5')
            if args.interrupted:interrupted(addr,admin,a,out)
            elif args.animals or args.creative:animals(admin,a,out,args.creative)
            else:
                with closing(Visitor(addr,'VisitorTwo')) as b:
                    add_guest(admin,b,1.5)
                    if args.reputation:reputation(admin,a,b,out)
                    else:shop(admin,a,b,out)
        if args.reputation:standing(launch,out)
        elif not args.animals and not args.creative and not args.interrupted:reopened(launch,out)
    return out


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--animals',action='store_true')
    modes.add_argument('--creative',action='store_true')
    modes.add_argument('--interrupted',action='store_true')
    modes.add_argument('--reputation',action='store_true')
    compare(add_arguments(parser),exam)
