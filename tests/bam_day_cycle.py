#!/usr/bin/env python3
"""Follow a small settlement for two real-time game days through unloads, an empty interval and restart."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from time import monotonic,sleep
import struct

from anvil import _state
from bam_dimension_exchange import Surveyor, HOME
from bam_save_bridge import items
from bam_session import add_arguments, compare, worlds
from protocol import read_var


X,Y,Z=-248,160,-248
BARREL=(X+2,Y,Z)
OVEN=(X-2,Y,Z)
FARM=(X,Y,Z+3)
BUTTON=(X-3,Y,Z+2)
GRAIN={_state({'id':'minecraft:wheat','properties':{'age':str(v)}}):v for v in range(8)}


class Station(Surveyor):
    def __init__(self,addr):
        super().__init__(addr)
        self.pen={}
        self.calendar=[]

    def recv(self):
        k,d=super().recv()
        if self.state=='play':
            if k==1:
                r=BytesIO(d)
                eid=read_var(r.read)
                uid=r.read(16)
                kind=self.types[read_var(r.read)]
                x,y,z=struct.unpack('>ddd',r.read(24))
                if kind in ('cow','villager') and abs(x-X)<7 and abs(z-Z)<7 and abs(y-Y)<3:
                    self.pen[eid]=kind,uid
            elif k==79:
                r=BytesIO(d)
                for _ in range(read_var(r.read)):
                    self.pen.pop(read_var(r.read),None)
            elif k==116:
                self.calendar.append(self.age)
        return k,d

    def home(self):
        self.transfer(HOME,X,Y,Z)
        self.settle(.5)

    def prepare(self):
        self.issue('gamerule spawn_mobs false')
        self.issue('difficulty normal')
        self.issue('time set day')
        self.issue('weather clear')
        self.home()
        self.issue(f'fill {X-6} {Y-1} {Z-6} {X+6} {Y-1} {Z+6} stone')
        self.issue(f'fill {X-6} {Y} {Z-6} {X+6} {Y+3} {Z+6} air')
        commands=[
            f'setblock {X+2} {Y} {Z} barrel',
            f'setblock {X-2} {Y} {Z} furnace',
            f'item replace block {X-2} {Y} {Z} container.0 with raw_iron 2',
            f'item replace block {X-2} {Y} {Z} container.1 with coal',
            f'setblock {X-3} {Y} {Z+2} stone_button[face=floor,facing=north]',
            f'fill {X-1} {Y-1} {Z+2} {X+1} {Y-1} {Z+4} farmland[moisture=7]',
            f'setblock {X} {Y-1} {Z+4} water',
            f'setblock {X} {Y} {Z+3} wheat[age=0]',
            f'setblock {X+1} {Y+1} {Z+3} glowstone',
            f'summon cow {X+3.5} {Y} {Z-3.5} {{NoAI:1b,PersistenceRequired:1b}}',
            f'summon villager {X-3.5} {Y} {Z-3.5} {{NoAI:1b,PersistenceRequired:1b}}',
        ]
        for cmd in commands:
            self.issue(cmd)
        self.settle(1.)
        assert self.state_at(*FARM) in GRAIN
        assert self.query(BARREL) and self.query(OVEN)
        print('ready',self.age, sorted(k for k,_ in self.pen.values()),flush=True)

    def write(self,n):
        self.issue(f'item replace block {X+2} {Y} {Z} container.1 with emerald {n}')
        self.settle(.2)
        prev=self.state_at(*BUTTON)
        self.use(BUTTON)
        self.settle(.15)
        return self.state_at(*BUTTON)!=prev

    def wait_age(self,end):
        start=self.age
        wall=monotonic()
        while self.age<end:
            self.observe()
            if monotonic()-wall>120+max(0,end-start)*.08:
                raise TimeoutError(('clock stopped',self.age,end))
        elapsed=monotonic()-wall
        print('clock',start,self.age,round(elapsed,3),len(self.loaded),flush=True)

    def sample(self,first,button):
        result=[]
        for pos in (BARREL,OVEN):
            data=self.query(pos)
            result.append(None if not data else [list(v) for v in items(data.get('Items',[]))])
        grain=GRAIN.get(self.state_at(*FARM),-1)
        current=sorted(self.pen.values())
        # Identifiers are only compared inside a run. Raw UUIDs stay in memory.
        result.extend([self.state_at(*BUTTON)==button,sorted(k for k,_ in current),current==first,grain>=0])
        print('sample',self.age,result,'crop age',grain,'traffic',len(self.received),len(self.forgotten),flush=True)
        return result


def exam(args):
    out={}
    count=2 if args.quick else 10
    interval=500 if args.quick else 4800
    # Leave room for the empty interval and the ten round trips on the guarded lab server.
    with worlds(args,tick_limit=7800 if args.quick else 54000) as launch:
        with launch() as (addr,console):
            for leg in range(2):
                with closing(Station(addr)) as c:
                    c.join(console,operator=True)
                    if leg==0:
                        c.prepare()
                        first=sorted(c.pen.values())
                        button=c.state_at(*BUTTON)
                        out['initial actors']=sorted(k for k,_ in first)
                    else:
                        c.home()
                        out['after empty']=c.sample(first,button)
                    start=c.age
                    assert start>=0
                    for i in range(count//2):
                        step=i+1+leg*(count//2)
                        out[f'press {step}']=c.write(step)
                        print('press',step,out[f'press {step}'],flush=True)
                        c.wait_age(start+(i+1)*interval)
                        out[f'before {step}']=c.sample(first,button)
                        c.transfer(HOME,184+step*24,Y,184-step*16)
                        assert (X//16,Z//16) not in c.loaded
                        c.home()
                        out[f'return {step}']=c.sample(first,button)
                    assert c.age-start>=interval*(count//2)
                    assert all(y>=x for x,y in zip(c.calendar,c.calendar[1:]))
                    print('leg',leg,'ticks',c.age-start,'clock packets',len(c.calendar),flush=True)
                if not leg:
                    print('empty',flush=True)
                    sleep(3 if args.quick else 75)
        with launch() as (addr,console),closing(Station(addr)) as c:
            c.join(console,operator=True)
            c.home()
            out['restart']=c.sample(first,button)
        if args.reference:
            assert out['initial actors']==['cow','villager']
            assert out['restart'][0]==[[1,'minecraft:emerald',count]]
            assert out['restart'][1]==[[2,'minecraft:iron_ingot',2]]
    return out


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--quick',action='store_true',help='Only run two 500-tick samples')
    compare(add_arguments(parser),exam)
