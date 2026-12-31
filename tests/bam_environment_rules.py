#!/usr/bin/env python3
"""Compare projectile interactions, vine growth and global event routing on a dedicated server."""
from argparse import ArgumentParser
from contextlib import closing
import struct

from anvil import _state
from bam_gate_rules import Gate
from bam_session import add_arguments, compare, worlds
from beichen_dimensions import HOME, NETHER
from protocol import var
from reference import PROBE
from reference_water import changes


class Listener(Gate):
    def __init__(self,addr,name=PROBE):
        super().__init__(addr,name)
        self.sounds=[]
        self.hit_states=[]

    def recv(self):
        kind,raw=super().recv()
        if self.state=='play' and kind in (9,87):
            for x,y,z,state in changes(kind,raw):
                if (x,y,z)==(0,161,4):
                    self.hit_states.append(state)
        if self.state=='play' and kind==48:
            event,packed,datum,far=struct.unpack('>iQi?',raw)
            if event in (1023,1028,1038):
                def signed(v,bits):
                    return v-(1<<bits) if v>>(bits-1) else v
                pos=[signed(packed>>38,26),signed(packed&4095,12),signed((packed>>12)&0x3ffffff,26)]
                self.sounds.append([event,pos,datum,far])
        return kind,raw

    def throw(self):
        self.set_slot(36,'snowball',8)
        self.choose(0)
        self.settle(.25)
        self.send(31,struct.pack('>dddffB',.5,160.,.5,0.,0.,1))
        self.seq+=1
        self.send(67,var(0)+var(self.seq)+struct.pack('>ff',0.,0.))
        self.settle(.65)


def breaking(c,out):
    c.issue('gamerule random_tick_speed 0')
    c.issue('setblock 0 160 4 end_stone')
    c.settle(.45)
    for enabled in (False,True):
        c.issue('gamerule projectiles_can_break_blocks '+str(enabled).lower())
        c.settle()
        for target in ('decorated_pot','chorus_flower','target'):
            c.issue('setblock 0 161 4 air')
            c.issue(f'setblock 0 161 4 {target}')
            c.settle(.32)
            base=c.state_at(0,161,4)
            assert base!=0,target
            c.hit_states.clear()
            c.throw()
            after=c.state_at(0,161,4)
            label=f'projectiles {enabled} {target}'
            out[label]=any(k!=base and k!=0 for k in c.hit_states) if target=='target' else after==0
            print(label,base,after,c.hit_states,flush=True)


def precise_impacts(c,out):
    powers={_state(dict(id='minecraft:target',properties={'power':str(n)})):n for n in range(16)}
    # One tick to impact keeps projectile spread out of the measurement.
    for x in (.5,.25,.125,.01):
        c.issue('setblock 0 161 4 target')
        c.settle(.2)
        c.hit_states.clear()
        c.issue(f'summon snowball {x} 161.5 3.5 {{Motion:[0d,0d,1d]}}')
        c.settle(.72)
        label=f'target x={x}'
        out[label]=max((powers.get(id,0) for id in c.hit_states),default=0)
        print(label,out[label],flush=True)
    c.issue('setblock 0 161 4 decorated_pot')
    c.settle(.28)
    pot=c.state_at(0,161,4)
    assert pot==_state('minecraft:decorated_pot')
    for kind in ('experience_bottle','snowball'):
        c.issue(f'summon {kind} 0.5 161.5 3.5 {{Motion:[0d,0d,1d]}}')
        c.settle(.45)
        out[f'unowned {kind} breaks pot']=c.state_at(0,161,4)!=pot
    c.issue('setblock 0 161 4 decorated_pot')
    c.set_slot(36,'snowball',8)
    c.choose(0)
    c.issue('gamemode adventure')
    c.settle(.4)
    c.seq+=1
    c.send(67,var(0)+var(c.seq)+struct.pack('>ff',0.,0.))
    c.settle(.75)
    out['adventure pot']=c.state_at(0,161,4)==pot
    c.issue('gamemode creative')
    c.settle(.35)


def growth(c,out):
    # Multiple columns expose the random outcome without comparing roll counts.
    rows=(-13,-10,-7,-4,-1,2,5,8,11)
    c.issue('gamerule spread_vines false')
    for z in rows:
        c.issue(f'fill -14 166 {z-1} 14 170 {z-1} stone')
        c.issue(f'fill -14 166 {z} 14 170 {z} air')
        c.issue(f'fill -14 169 {z} 14 169 {z} vine[north=true]')
        c.settle(.13)
    c.settle(.7)
    assert all(c.state_at(x,169,z) for z in rows for x in range(-14,15))
    for enabled in (False,True):
        c.issue('gamerule spread_vines '+str(enabled).lower())
        c.issue('gamerule random_tick_speed 64')
        c.settle(8 if enabled else 4)
        c.issue('gamerule random_tick_speed 0')
        c.settle(.4)
        reached=sum(c.blocks.get((x,168,z),0)!=0 for x in range(-14,15) for z in rows)
        print('vines',enabled,reached,flush=True)
        out[f'vines {enabled}']=reached>0


def global_events(c,other,out):
    c.issue('difficulty normal')
    c.issue('gamerule mob_griefing false')
    # Both servers report the Wither's block at the moment it finishes
    # charging. A platform isolates audio routing from vertical AI motion.
    c.issue('fill 1 163 -1 3 163 1 obsidian')
    c.settle()
    for cross,x in ((False,49),(False,103),(True,11)):
        realm=NETHER if cross else HOME
        old=len(other.teleports)
        c.issue(f'execute in {realm} run tp {other.name} {x}.5 170 0.5')
        other.wait(lambda:other.world==realm and not other.loading and len(other.teleports)>old,'listener move',45)
        other.settle(.62)
        for enabled in (True,False):
            c.issue('gamerule global_sound_events '+str(enabled).lower())
            c.settle(.25)
            c.sounds.clear()
            other.sounds.clear()
            c.issue('summon wither 2.5 164 0.5 {Invul:10,NoGravity:1b,Tags:["audio"]}')
            c.settle(1.1)
            other.settle(.18)
            key=f'global {enabled} {realm} {x}'
            out[key]=[c.sounds[:],other.sounds[:]]
            print(key,out[key],flush=True)
            c.issue('kill @e[type=wither,tag=audio]')
            c.settle(.4)
    c.issue('gamerule global_sound_events true')


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Listener(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        breaking(c,out)
        precise_impacts(c,out)
        growth(c,out)
        with closing(Listener(addr,'SoundCheck')) as other:
            other.join()
            global_events(c,other,out)
        if args.reference:
            for target in ['decorated_pot','chorus_flower']:
                assert not out[f'projectiles False {target}'] and out[f'projectiles True {target}']
            assert out['projectiles False target'] and out['projectiles True target']
            assert [out[f'target x={x}'] for x in (.5,.25,.125,.01)]==[15,8,4,1]
            assert out['adventure pot'] and not out['unowned experience_bottle breaks pot']
            assert out['unowned snowball breaks pot']
            assert out['vines True'] and not out['vines False']
            assert out[f'global True {NETHER} 11'][1] and not out[f'global False {NETHER} 11'][1]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
