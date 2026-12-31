#!/usr/bin/env python3
"""Measure 26.4.1 furnace timing and results, including a clean cold reload."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import struct

from bam_save_bridge import LOCAL,SEED,local_bam,remote_bam
from bam_saved_ticks import Clock
from bam_session import add_arguments,compare
from bam_tag_queries import Inspector
from protocol import unvar
from reference import BUNDLE,BUNDLE_DIGEST,_vanilla_run,digest


RECIPES={
    'dry lava':('furnace','wet_sponge','lava_bucket'),
    'sponge bucket':('furnace','wet_sponge','coal'),
    'lava':('furnace','raw_iron','lava_bucket'),
    'plank':('furnace','raw_copper','oak_planks'),
    'smoker':('smoker','cod','coal'),
    'blast':('blast_furnace','raw_gold','coal'),
    'wrong smoker':('smoker','raw_iron','coal'),
    'wrong blast':('blast_furnace','potato','coal'),
    'short':('furnace','potato','stick'),
    'two sticks':('furnace','potato','stick'),
    'blocked':('furnace','potato','coal'),
    'wrong fuel':('furnace','potato','stone'),
    'patched':('furnace','potato','stone[cooking_fuel={burn_time:150,speed_multiplier:3f}]'),
    'missing speed':('furnace','raw_copper','dirt[cooking_fuel={burn_time:216}]'),
    'unit speed':('furnace','raw_copper','dirt[cooking_fuel={burn_time:216,speed_multiplier:1f}]'),
    'missing duration':('furnace','potato','dirt[cooking_fuel={speed_multiplier:2f}]'),
    'patched fast':('blast_furnace','raw_gold','stick[cooking_fuel={burn_time:95,speed_multiplier:2.5f}]'),
    'removed':('furnace','potato','coal[!cooking_fuel]'),
    'named':('smoker','cod','stone[cooking_fuel={burn_time:"minecraft:cooking/time_coal",speed_multiplier:"minecraft:cooking/speed_default"}]'),
}
POS={key:(1+i%4,160,i//4-1) for i,key in enumerate(RECIPES)}


class Kitchen(Inspector):
    pause=Clock.pause
    step=Clock.step

    def __init__(self,addr):
        super().__init__(addr)
        self.frozen=False
        self.steps=[]

    def recv(self):
        k,d=super().recv()
        if self.state=='play':
            if k==131:
                speed,self.frozen=struct.unpack('>f?',d)
                assert speed==20.
            elif k==132:
                self.steps.append(unvar(d)[0])
        return k,d

    def replace(self,key,slot,value):
        x,y,z=POS[key]
        self.issue(f'item replace block {x} {y} {z} container.{slot} with {value}')

    def place(self):
        for key,(kind,feed,fuel) in RECIPES.items():
            x,y,z=POS[key]
            self.issue(f'setblock {x} {y} {z} {kind}')
            self.replace(key,0,feed)
            self.replace(key,1,fuel+(' 2' if key=='two sticks' else ''))
            if key=='blocked':
                self.replace(key,2,'apple')
            self.settle(.11)
        self.settle(.45)

    def records(self):
        sent={key:self.request_tag(pos) for key,pos in POS.items()}
        self.wait(lambda:all(i in self.answers for i in sent.values()),'furnace data')
        for key,req in sent.items():
            entity=self.answers[req]
            assert entity and 'Items' in entity,(key,entity)
            items=sorted([s['Slot'],s['id'].removeprefix('minecraft:'),s.get('count',1)] for s in entity['Items'])
            values=[entity.get(k) for k in ('lit_time_remaining','lit_total_time','cooking_time_spent','cooking_total_time')]
            values.append(struct.unpack('>f',entity['speed_multiplier'])[0] if 'speed_multiplier' in entity else None)
            yield key,[items,values,entity.get('RecipesUsed'),self.state_at(*POS[key])]


def exam(args):
    out={}
    if digest(BUNDLE)!=BUNDLE_DIGEST or 'eula=true' not in (LOCAL/'eula.txt').read_text().splitlines():
        raise RuntimeError('Missing accepted reference')
    native=remote_bam if args.host else local_bam
    with TemporaryDirectory(dir=LOCAL,prefix='kiln-clock-') as temp:
        root=Path(temp)
        (root/'eula.txt').symlink_to(LOCAL/'eula.txt')
        save=root/f'seed{SEED}'
        for leg in range(2):
            context=(_vanilla_run(root,SEED,3,None,None,3,2) if args.reference else
                     native(args,root,save,tick_control=True))
            with context as (addr,console),closing(Kitchen(addr)) as c:
                c.join(console,operator=True)
                assert c.op>=3
                c.setup()
                c.pause()
                if leg:
                    for key,value in c.records():
                        # While preparing the client after a restart, fuel can
                        # keep burning. Inventory and recipe counts stay fixed.
                        out['cold '+key]=[value[0],value[2]]
                        print('cold',key,out['cold '+key],flush=True)
                    continue
                c.place()
                previous=0
                for ticks in (0,1,99,100,101,199,200,201,301):
                    if ticks:
                        c.step(ticks-previous)
                        c.settle(.18)
                    previous=ticks
                    for key,value in c.records():
                        out[f'{ticks} {key}']=value
                        if ticks in (0,1,100,200,301):
                            print(ticks,key,value,flush=True)
                    if ticks==1:
                        c.replace('sponge bucket',1,'bucket')
                        c.settle(.2)
    if args.reference:
        assert out['200 dry lava'][0]==[[1,'water_bucket',1],[2,'sponge',1]]
        assert out['200 sponge bucket'][0]==out['200 dry lava'][0]
        assert out['200 lava'][0]==[[1,'bucket',1],[2,'iron_ingot',1]]
        assert out['100 patched'][0]==[[2,'baked_potato',1]]
        assert out['100 patched fast'][0]==[[2,'gold_ingot',1]]
        assert out['100 named'][0]==[[2,'cooked_cod',1]]
        assert out['200 unit speed'][0]==[[2,'copper_ingot',1]]
        assert out['0 missing speed'][0]==[[0,'raw_copper',1]]
        assert out['0 missing duration'][0]==[[0,'potato',1]]
        assert out['301 removed'][0]==[[0,'potato',1],[1,'coal',1]]
        assert out['100 smoker'][0]==[[2,'cooked_cod',1]]
        assert out['100 blast'][0]==[[2,'gold_ingot',1]]
        assert out['200 two sticks'][0]==[[2,'baked_potato',1]]
        for key in RECIPES:
            assert out['cold '+key]==[out['301 '+key][0],out['301 '+key][2]]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
