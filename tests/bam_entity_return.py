#!/usr/bin/env python3
"""Distinguish server-side existence and client-side tracking after a view withdrawal."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import struct

from anvil import _state
from bam_day_cycle import Station,HOME,X,Y,Z
from bam_session import add_arguments,compare,worlds
from protocol import read_var


class Survey(Station):
    def __init__(self,addr):
        super().__init__(addr)
        self.frames=[]

    def recv(self):
        previous=set(self.pen)
        k,b=super().recv()
        if self.state=='play':
            if k==1:
                stream=BytesIO(b)
                read_var(stream.read)
                stream.read(16)
                kind=self.types[read_var(stream.read)]
                if kind in ('cow','villager'):
                    pos=struct.unpack('>ddd',stream.read(24))
                    if abs(pos[1]-Y)<4:
                        self.frames.append(('announced',kind,list(pos)))
            if previous-set(self.pen):
                self.frames.append(('withdrawn',len(previous-set(self.pen))))
        return k,b

    def step(self):
        # Send one small movement from the platform. Do not
        # teleport, change view distance or move either test entity.
        self.send(31,struct.pack('>dddffB',X+.69,float(Y),Z+.52,1.,0.,1))
        self.send(13)
        self.settle(.9)

    def sample_return(self,initial,label,results):
        # Independent command markers show whether each entity is selectable,
        # even if this viewer has received no AddEntity for it after travel.
        markers=[]
        for index,mob in enumerate(('cow','villager')):
            coord=f'{X+3+index} {Y} {Z+2}'
            self.issue(f'setblock {coord} air')
            self.issue(f'execute if entity @e[type={mob},distance=..28] run setblock {coord} emerald_block')
        self.settle(.45)
        for i in range(2):
            markers.append(self.state_at(X+3+i,Y,Z+2)==_state('minecraft:emerald_block'))
        current=sorted(self.pen.values())
        state=[markers,sorted(k for k,_ in current),initial==current]
        print(label,state,'actor packets',self.frames,flush=True)
        self.frames.clear()
        results[label]=state


def exam(args):
    records={}
    with worlds(args) as launch,launch() as (addr,console):
        with closing(Survey(addr)) as c:
            c.join(console,operator=True)
            c.prepare()
            first=sorted(c.pen.values())
            assert [kind for kind,_ in first]==['cow','villager']
            c.sample_return(first,'initial',records)
            c.transfer(HOME,208,Y,168)
            assert (X//16,Z//16) not in c.loaded
            c.home()
            c.sample_return(first,'after return',records)
            c.step()
            c.sample_return(first,'after movement',records)
            c.transfer(HOME,X+16,Y,Z)
            c.sample_return(first,'adjacent chunk',records)
            c.home()
            c.sample_return(first,'home again',records)
        with closing(Survey(addr)) as c:
            c.join(console,operator=True)
            c.home()
            c.sample_return(first,'reconnect',records)
    if args.reference:
        assert records['initial']==[[True,True],['cow','villager'],True]
    return records


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
