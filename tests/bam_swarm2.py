#!/usr/bin/env python3
"""Protocol 779 checks for interrupted menus, mob state, effects and selectors."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import struct
from time import sleep

from anvil import _state
from bam_market import Visitor,add_guest
from bam_session import add_arguments,compare,worlds
from bam_swarm import Explorer
from protocol import read_var,var
from reference import PROBE


class Subject(Explorer):
    flags=None
    climb_cm=0

    def recv(self):
        k,data=super().recv()
        if self.state=='play' and k in (4,136):
            src=BytesIO(data)
            num=lambda:read_var(src.read)
            if k==4:
                for _ in range(num()):
                    category,stat,value=num(),num(),num()
                    if (category,stat)==(8,11):
                        self.climb_cm=value
            elif num()==self.eid and num()==0:
                num()
                num()
                self.flags=src.read(1)[0]&7
        return k,data

    def actor(self,kind,x,z,nbt):
        old=set(self.actors)
        self.issue(f'summon {kind} {x+.5} 160 {z+.5} '+nbt)
        def found():
            return [i for i,t in self.actors.items() if t==kind and i not in old]
        self.wait(found,kind)
        return found()[0]


def rotations(c,out):
    c.issue(f'tp {PROBE} 0.5 160 0.5 170 -30')
    c.settle(.45)
    for n,opts in enumerate(['','y_rotation=170','y_rotation=165..-165','y_rotation=-10..10',
                             'x_rotation=-30','x_rotation=-45..-30','x_rotation=..-31',
                             'x_rotation=..0','y_rotation=170,x_rotation=-30',
                             'x_rotation=-30,x_rotation=-30','y_rotation=169..171,nbt={}']):
        sel='@s'+('['+opts+']' if opts else '')
        c.issue(f'execute if entity {sel} run setblock {n} 160 -5 gold_block')
        c.settle(.09)
        out['rotation '+sel]=c.state_at(n,160,-5)==_state('minecraft:gold_block')
    assert out['rotation @s']


def beacon(c,out):
    c.issue(f'effect give {PROBE} speed 10 0 false')
    c.wait(lambda:c.flags is not None,'normal speed')
    out['command speed flags']=c.flags
    c.issue('effect clear '+PROBE)
    c.wait(lambda:not c.speed,'clear')
    c.flags=None
    c.issue('fill 3 159 -1 5 159 1 iron_block')
    c.issue('setblock 4 160 0 beacon{primary_effect:"minecraft:speed"}')
    c.wait(lambda:c.flags is not None,'beacon speed',10)
    out['beacon speed flags']=c.flags
    c.issue('setblock 4 160 0 air')
    c.issue('effect clear '+PROBE)
    c.settle(.35)


def air(c,out):
    for x,kind,mode in [(1,'axolotl','dry'),(4,'axolotl','water'),(7,'axolotl','disabled'),
                        (10,'turtle','water'),(13,'dolphin','water')]:
        c.issue(f'fill {x-1} 159 7 {x+1} 163 9 glass')
        c.issue(f'fill {x} 160 8 {x} 162 8 '+('water' if mode=='water' else 'air'))
        ai='1b' if mode=='disabled' else '0b'
        eid=c.actor(kind,x,8,f'{{Air:-19s,NoAI:{ai},PersistenceRequired:1b}}')
        c.settle(.40)
        tag=c.query(eid)
        label=kind+' '+mode
        hp=struct.unpack('>f',tag['Health'])[0]
        out['health '+label]=hp
        supply=tag['Air']
        # Air changes each tick. Compare its recovery or depletion band and exact reset.
        if supply in (-19,300,4800,6000):value=supply
        elif -19<supply<=0:value='low'
        elif 0<supply<300:value='recovering'
        else:value=supply
        out['air '+label]=value


def conversion(c,out):
    for x,kind,mode in [(0,'piglin','active'),(3,'hoglin','active'),
                        (6,'piglin_brute','active'),(9,'piglin','immune'),(12,'hoglin','disabled')]:
        # Wide cages avoid suffocation when the replacement is a zoglin.
        c.issue(f'fill {x-1} 160 2 {x+1} 163 6 glass')
        c.issue(f'fill {x} 160 3 {x+1} 162 5 air')
        seen=set(c.actors)
        extra={'active':'','immune':',IsImmuneToZombification:1b','disabled':',NoAI:1b'}[mode]
        eid=c.actor(kind,x,4,'{TimeInOverworld:292,Health:5.0f,PersistenceRequired:1b'+extra+'}')
        c.settle(.95)
        new='zoglin' if kind=='hoglin' else 'zombified_piglin'
        changed=[i for i,k in c.actors.items() if k==new and i not in seen]
        out['conversion '+kind+' '+mode]=bool(changed)
        if mode=='active':
            assert len(changed)<=1
            tags=c.query(changed[0]) if changed else None
            out['converted health '+kind]=struct.unpack('>f',tags['Health'])[0] if tags else None
        if mode!='active':
            tags=c.query(eid)
            out['timer '+mode]=tags.get('TimeInOverworld') if tags else None


def climb(c,out):
    c.issue('fill -4 160 -1 -4 165 -1 obsidian')
    c.issue('fill -4 160 0 -4 165 0 ladder[facing=south]')
    c.issue('gamemode survival '+PROBE)
    c.wait(lambda:c.gamemode==0,'Survival')
    c.warp(-4,160,0)
    c.settle(.3)
    attempts=len(c.teleports)
    for label,steps in [('up',range(1,21)),('down',range(19,-1,-1))]:
        c.distance_fallen()
        before=c.climb_cm
        for step in steps:
            c.send(31,struct.pack('>dddffB',-3.5,160+step*.1,.5,0.,0.,step==0))
            c.send(13)
            sleep(.08)
        c.settle(.35)
        assert len(c.teleports)==attempts
        c.distance_fallen()
        out['climb '+label]=c.climb_cm-before
    c.issue('gamemode creative '+PROBE)
    c.warp(0,160,-3)


def menus(addr,admin,out):
    for n,(block,item,count,slot) in enumerate([
        ('anvil','iron_sword',1,0),('stonecutter','stone',2,0),
        ('enchanting_table','lapis_lazuli',5,1),('grindstone','iron_axe',1,0),
        ('inventory','oak_log',2,1)]):
        name='BenchTest'+str(n)
        admin.issue('kill @e[type=item]')
        admin.issue('setblock 2 160 0 air')
        if block!='inventory':
            admin.issue('setblock 2 160 0 '+block)
        admin.settle(.3)
        with closing(Visitor(addr,name)) as guest:
            add_guest(admin,guest,.5)
            admin.issue(f'give {name} {item} {count}')
            admin.issue(f'give {name} diamond 3')
            guest.settle(.5)
            if block!='inventory':
                guest.open((2,160,0))
                start=len(guest.windows[guest.menu])-9
            else:
                start=36
            guest.inputs(start,slot,start+1)
            placed=guest.windows[guest.menu][slot]
            assert placed and placed[:2]==[item,count],(block,guest.sparse())
            assert guest.cursor and guest.cursor[:2]==['diamond',3],(block,guest.sparse())
            admin.fence()
            admin.drops.clear()
        # Allow the network disconnect to reach the game thread before reading drops.
        admin.settle(1.65)
        out['drops '+block]=sorted(admin.drops.values())
        print(block,out['drops '+block],flush=True)


def targeting(args):
    """Leave the nearest player ineligible so premature limiting is observable."""
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Subject(addr,PROBE)) as c:
        c.join(console,operator=True)
        c.setup()
        with closing(Visitor(addr,'TargetGuest')) as guest:
            add_guest(c,guest,4.5)
            c.issue('experience set TargetGuest 7 levels')
            guest.wait(lambda:guest.xp[1]==7,'guest XP')
            assert c.xp[1]==0
            selectors=['@a[nbt={XpLevel:7}]','@p[nbt={XpLevel:7}]','@p[nbt={XpLevel:8}]',
                       '@p[nbt=!{XpLevel:0}]','@s[nbt=!{XpLevel:0}]','@s[nbt=!{XpLevel:7}]',
                       '@p[nbt={XpLevel:7},sort=nearest,limit=1]',
                       '@a[nbt=!{XpLevel:0},limit=1,sort=nearest]']
            for x,sel in enumerate(selectors):
                c.issue(f'execute if entity {sel} run setblock {x} 160 4 gold_block')
                c.settle(.14)
                out[sel]=c.state_at(x,160,4)==_state('minecraft:gold_block')
            assert out[selectors[0]],c.feedback[-3:]
            print('targeting',out,flush=True)
    return out


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Subject(addr,PROBE)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('difficulty normal')
        c.issue('weather clear')
        c.settle(.35)
        for check in (rotations,beacon,air,conversion,climb):
            n=len(out)
            check(c,out)
            print(check.__name__,list(out.items())[n:],flush=True)
        menus(addr,c,out)
    return out


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--targeting',action='store_true')
    args=add_arguments(parser)
    compare(args,targeting if args.targeting else exam)
