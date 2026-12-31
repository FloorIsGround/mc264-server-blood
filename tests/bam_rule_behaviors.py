#!/usr/bin/env python3
"""Observe drops, TNT and renewable fluids through gameplay, independently of rule queries."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import json
import struct

from anvil import _state
from bam_session import Witness, add_arguments, compare, worlds
from beichen_data import FULL
from beichen_placements import block_state, changes
from protocol import read_var, var
from reference import PROBE


class Lab(Witness):
    def __init__(self,addr):
        super().__init__(addr)
        registries=json.loads((FULL/'data/registries.json').read_bytes())
        self.types={value['protocol_id']:name[10:] for name,value in
                    registries['minecraft:entity_type']['entries'].items()}
        self.items={value['name'].removeprefix('minecraft:'):value['id'] for value in
                    json.loads((FULL/'data/items.json').read_bytes())['items']}
        self.blocks={}
        self.seq=0
        self.clear()

    def clear(self):
        self.actors={}
        self.dead=[]
        self.blasts=0
        self.disabled=0

    def recv(self):
        k,raw=super().recv()
        if self.state!='play':
            return k,raw
        if k in (9,87):
            for x,y,z,state in changes(k,raw):
                self.blocks[x,y,z]=state
        elif k==47:
            cx,cz=struct.unpack_from('>ii',raw)
            self.blocks={p:s for p,s in self.blocks.items() if (p[0]//16,p[2]//16)!=(cx,cz)}
        elif k==1:
            src=BytesIO(raw)
            eid=read_var(src.read)
            src.read(16)
            mob=self.types[read_var(src.read)]
            x,y,z=struct.unpack('>ddd',src.read(24))
            if 154<=y<=170:
                self.actors[eid]=mob
        elif k==35 and raw[-1]==3:
            self.dead.append(struct.unpack_from('>i',raw)[0])
        elif k==37:
            self.blasts+=1
        elif k==125 and b'block.minecraft.tnt.disabled' in raw:
            self.disabled+=1
        return k,raw

    def state_at(self,x,y,z):
        if (x,y,z) in self.blocks:
            return self.blocks[x,y,z]
        return block_state(self.loaded[x//16,z//16],x,y,z)

    def setup(self):
        self.issue('gamerule spawn_mobs false')
        # Drain the arrival window before a diagonal move out of a spawn chunk.
        self.settle(.5)
        self.issue(f'tp {PROBE} 0.5 160 0.5')
        self.send(13)
        self.phase('warp',(0,0),(.5,160.,.5))
        self.issue('fill -6 159 -6 13 159 12 obsidian')
        self.wait(lambda: self.state_at(0,159,0)==_state('minecraft:obsidian'),'floor')
        self.settle(.3)

    def hold(self,item):
        self.send(57,struct.pack('>h',36)+var(1)+var(self.items[item])+bytes(2))
        self.send(54,struct.pack('>h',0))
        self.settle(.17)

    def ignite(self):
        self.seq+=1
        pos=3<<38 | 160
        hit=struct.pack('>qBfff??',pos,1,.5,1.,.5,False,False)
        self.send(66,b'\0'+hit+var(self.seq))
        self.settle(.35)


def drops(c,out):
    c.hold('netherite_axe')
    for animals,entities in [(True,True),(False,True),(True,False),(False,False)]:
        tag=f'mob {int(animals)} entity {int(entities)}'
        c.issue('gamerule mob_drops '+str(animals).lower())
        c.issue('gamerule entity_drops '+str(entities).lower())
        c.clear()
        c.issue('summon minecraft:cow 2.5 160 0.5 {NoAI:1b,Health:1.0f,PersistenceRequired:1b}')
        c.wait(lambda:'cow' in c.actors.values(),'cow')
        cow=next(i for i,s in c.actors.items() if s=='cow')
        c.settle(.3)
        for _ in range(3):
            c.send(1,var(cow))
            c.settle(.65)
            if cow in c.dead:
                break
        assert cow in c.dead,(tag,c.actors,c.dead)
        c.settle(.65)
        out[tag]={'items':'item' in c.actors.values(),'xp':'experience_orb' in c.actors.values()}
        print(tag,out[tag],flush=True)
    c.issue('gamerule entity_drops true')
    c.issue('gamerule mob_drops true')


def ignite(c,out):
    tnt=_state('minecraft:tnt')
    c.hold('flint_and_steel')
    c.issue('gamerule tnt_explodes false')
    c.issue('setblock 3 160 0 tnt')
    c.wait(lambda:c.state_at(3,160,0)==tnt,'TNT')
    c.clear()
    c.ignite()
    out['disabled use']=[c.state_at(3,160,0)==tnt,'tnt' in c.actors.values(),c.disabled]
    c.issue('setblock 3 160 0 air')
    c.issue('setblock 4 160 0 redstone_block')
    c.issue('setblock 3 160 0 tnt')
    c.settle(.5)
    out['disabled power']=[c.state_at(3,160,0)==tnt,'tnt' in c.actors.values()]
    c.issue('setblock 4 160 0 air')
    c.issue('setblock 3 160 0 air')
    c.issue('summon minecraft:tnt 8.5 160 8.5 {fuse:5}')
    c.settle(4.4)
    out['disabled blasts']=c.blasts
    c.issue('gamerule tnt_explodes true')
    c.issue('setblock 3 160 0 tnt')
    c.wait(lambda:c.state_at(3,160,0)==tnt,'re-enable')
    c.clear()
    c.ignite()
    out['enabled use']=[c.state_at(3,160,0)==0,'tnt' in c.actors.values()]
    c.issue('gamerule tnt_explodes false')
    c.settle(4.25)
    out['cancel primed']=c.blasts
    c.issue('gamerule tnt_explodes true')
    c.clear()
    c.issue('setblock 3 160 0 tnt')
    c.issue('setblock 4 160 0 redstone_block')
    c.settle(.55)
    out['enabled power']=[c.state_at(3,160,0)==0,'tnt' in c.actors.values()]
    c.settle(4.15)
    out['enabled blasts']=c.blasts
    print('Ignition',out,flush=True)


def sources(c,out):
    for enabled,z in [(True,3),(False,8)]:
        for material,x in [('water',4),('lava',10)]:
            c.issue(f'gamerule {material}_source_conversion '+str(enabled).lower())
            c.issue(f'fill {x-2} 160 {z-1} {x+2} 160 {z+1} obsidian')
            c.issue(f'setblock {x} 160 {z} air')
            for px in (x-1,x+1):
                c.issue(f'setblock {px} 160 {z} {material}')
        c.settle(3.6)
        for material,x in [('water',4),('lava',10)]:
            assert c.state_at(x-1,160,z)==_state('minecraft:'+material)
            state=c.state_at(x,160,z)
            out[f'{material} {enabled}']=state
            print(material,enabled,state,'source',state==_state('minecraft:'+material),flush=True)


def exam(args):
    out={}
    with worlds(args) as launch, launch() as (addr,console),closing(Lab(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        drops(c,out)
        ignite(c,out)
        sources(c,out)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
