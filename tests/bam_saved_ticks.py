#!/usr/bin/env python3
"""Compare a frozen circuit, two fluids and a pending shriek across a real cold restart."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
import struct

from anvil import read_record
from bam_dimension_exchange import Surveyor
from bam_save_bridge import LOCAL,SEED,local_bam,remote_bam
from bam_session import add_arguments,compare
from beichen_dimensions import HOME
from protocol import unvar
from reference import BUNDLE,BUNDLE_DIGEST,_vanilla_run,digest
from travel import block_state


X,Y,Z=-248,192,-248
CELLS={'lever':(-2,0,-2),'relay':(-1,0,-2),'lamp':(0,0,-2),
       'stone':(-2,0,2),'oak':(2,0,2),'target':(3,0,-3),'shrieker':(2,0,0),
       'sand':(-4,3,1),'gravel':(4,3,1),'sand base':(-4,0,1),'gravel base':(4,0,1),
       'water':(-4,-1,5),'stream':(-3,-1,5),'lava':(-4,-1,-5),'flow':(-3,-1,-5)}
CHECKPOINTS=(1,2,3,4,5,6,7,8,9,13,14,18,19,20,28,29,30,88,89,90,92)


def at(name):
    x,y,z=CELLS[name]
    return X+x,Y+y,Z+z


def placed(name,state):
    x,y,z=at(name)
    return f'setblock {x} {y} {z} {state}'


class Clock(Surveyor):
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

    def pause(self):
        self.issue('tick freeze')
        self.wait(lambda:self.frozen,'freeze')
        self.settle(.25)

    def step(self,n=1):
        self.steps.clear()
        self.issue(f'tick step {n}')
        self.wait(lambda:n in self.steps,('steps',n))
        sleep(.05*n+.065)
        self.fence()

    def inspect(self):
        values={}
        for name in CELLS:
            x,y,z=at(name)
            value=self.blocks.get((x,y,z))
            if value is None:
                value=block_state(self.loaded[x//16,z//16],x,y,z,min_y=-64 if self.world==HOME else 0)
            values[name]=value
        return values

    def prepare(self):
        self.issue(f'fill {X-6} {Y-4} {Z-6} {X+6} {Y-1} {Z+6} stone')
        self.issue(f'fill {X-4} {Y-1} {Z-5} {X-2} {Y-1} {Z-5} air')
        self.issue(f'fill {X-4} {Y-1} {Z+5} {X-2} {Y-1} {Z+5} air')
        for key,spec in {'lever':'lever[face=floor,facing=north]','relay':'repeater[delay=4,facing=west]',
                         'lamp':'redstone_lamp','stone':'stone_button[face=floor,facing=north]',
                         'oak':'oak_button[face=floor,facing=north]','target':'target',
                         'shrieker':'sculk_shrieker[can_summon=true]'}.items():
            self.issue(placed(key,spec))
        self.settle(.65)
        self.pause()
        for name in ('lever','stone','oak'):
            self.use(at(name))
        for name in ('sand','gravel','water','lava'):
            self.issue(placed(name,name))
        x,y,z=at('target')
        self.issue(f'summon snowball {x+.5} {y+.5} {z-1.3} {{Motion:[0d,0.03d,2d]}}')
        self.send(31,struct.pack('>dddffB',X+2.5,Y+.5,Z+.5,0.,0.,1))
        self.settle(.3)
        self.send(31,struct.pack('>dddffB',X+.5,float(Y),Z+.5,0.,0.,1))
        self.settle(.28)
        self.step()


def saved(save,dimension):
    region=save/'dimensions/minecraft'/dimension/'region'
    root=read_record(region,X//16,Z//16)
    assert root and root['status']=='minecraft:full'
    rows={}
    for key in ('block_ticks','fluid_ticks'):
        members=[]
        for tick in root.get(key,[]):
            if Y-3<=tick['y']<=Y+3:
                members.append([tick['i'],tick['x']-X,tick['y']-Y,tick['z']-Z,tick['t'],tick['p']])
        rows[key]=sorted(members)
        # Order is only significant within an equal due time and priority
        # in the same scheduler. Keep ties in their on-disk order.
        ties={}
        for name,x,y,z,delay,priority in members:
            ties.setdefault((delay,priority),[]).append([name,x,y,z])
        rows[key+' ties']=[[delay,priority,items] for (delay,priority),items in sorted(ties.items()) if len(items)>1]
    rows['warning']=[e.get('warning_level',0) for e in root.get('block_entities',[])
                     if (e['x'],e['y'],e['z'])==at('shrieker')]
    return rows


def exam(args):
    out={}
    if digest(BUNDLE)!=BUNDLE_DIGEST or 'eula=true' not in (LOCAL/'eula.txt').read_text().splitlines():
        raise RuntimeError('Missing accepted reference')
    dimension='minecraft:'+args.dimension
    native=remote_bam if args.host else local_bam
    with TemporaryDirectory(dir=LOCAL,prefix='column-clock-') as temp:
        root=Path(temp)
        (root/'eula.txt').symlink_to(LOCAL/'eula.txt')
        save=root/f'seed{SEED}'
        for leg in range(2):
            context=(_vanilla_run(root,SEED,3,None,None,3,2) if args.reference else
                     native(args,root,save,tick_control=True))
            with context as (addr,console),closing(Clock(addr)) as c:
                c.join(console,operator=True)
                assert c.op>=3 and (X//16,Z//16) not in c.loaded
                c.issue('gamerule spawn_mobs false')
                c.issue('gamerule random_tick_speed 0')
                c.issue('difficulty normal')
                c.settle(.45)
                if leg==1:
                    c.pause()
                c.transfer(dimension,X,Y,Z)
                if leg==0:
                    c.prepare()
                    out['stop']=c.inspect()
                    print('armed',out['stop'],flush=True)
                    c.transfer(HOME,0,160,0)
                else:
                    out['resume']=c.inspect()
                    print('reload',out['resume'],flush=True)
                    last=0
                    for step in CHECKPOINTS:
                        c.step(step-last)
                        last=step
                        out[f'tick {step:02}']=c.inspect()
                        print(step,list(out[f'tick {step:02}'].values()),flush=True)
            out[f'save {leg}']=saved(save,args.dimension)
            print('closed',leg,out[f'save {leg}'],flush=True)
    if args.reference:
        ids={row[0] for row in out['save 0']['block_ticks']}
        assert {'minecraft:stone_button','minecraft:repeater','minecraft:target'}<=ids
        assert out['stop']['target']!=out['tick 09']['target']
        assert out['stop']['relay']!=out['tick 09']['relay']
    return out


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--dimension',choices=('overworld','the_nether','the_end'),default='overworld')
    compare(add_arguments(parser),exam)
