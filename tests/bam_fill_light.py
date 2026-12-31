#!/usr/bin/env python3
"""Measure arena preparation and compare the final block and sky light of multi-chunk edits."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import struct
from time import monotonic

from anvil import _state
from bam_rule_behaviors import Lab
from bam_session import add_arguments, compare, worlds
from beichen_nether_light import DARK, read_light
from beichen_overworld_light import SECTIONS, apply_packet
from light_compare import skip_tag
from protocol import read_var
from reference import PROBE


class EditObserver(Lab):
    def __init__(self,addr):
        super().__init__(addr)
        self.light={}
        self.counts=Counter()
        self.raw_bytes=0

    def recv(self):
        kind,raw=super().recv()
        if self.state=='play':
            self.counts[kind]+=1
            self.raw_bytes+=len(raw)
            if kind==47:
                # Preserve absent layers separately from explicit zero layers.
                # A missing sky layer inherits from the next one above.
                key=struct.unpack_from('>ii',raw)
                src=BytesIO(raw[8:])
                for _ in range(read_var(src.read)):
                    read_var(src.read)
                    src.read(read_var(src.read)*8)
                src.read(read_var(src.read))
                for _ in range(read_var(src.read)):
                    src.read(3)
                    read_var(src.read)
                    skip_tag(src,src.read(1)[0])
                block,sky=[DARK]*SECTIONS,[None]*SECTIONS
                read_light(src,block,sky)
                self.light[key]=(None,block,sky)
            else:
                apply_packet(self.light,kind,raw)
        return kind,raw

    def measure(self,cmd):
        self.counts.clear()
        self.raw_bytes=0
        self.feedback.clear()
        start=monotonic()
        self.issue(cmd)
        self.fence()
        latency=monotonic()-start
        self.settle(.48)
        print('edit',cmd,round(latency*1000,2),'ms',self.counts[9],'single',self.counts[87],
              'section',self.counts[50],'light',self.raw_bytes,'raw bytes',flush=True)

    def channels(self,x,y,z):
        _,block,sky=self.light[x//16,z//16]
        cell=((y%16)<<8)+((z%16)<<4)+(x%16)
        layer=(y+80)//16
        shift=4*(cell%2)
        emitted=(block[layer][cell//2]>>shift)&15
        while layer<SECTIONS and sky[layer] is None:
            layer+=1
            cell&=255
        daylight=15 if layer==SECTIONS else (sky[layer][cell//2]>>shift)&15
        return bytes((emitted,daylight))

    def snapshot(self):
        channels=b''.join(self.channels(x,y,z) for y in range(156,161)
                          for z in range(-15,16) for x in range(-15,25))
        return dict(block=sha256(channels[::2]).hexdigest(),sky=sha256(channels[1::2]).hexdigest(),
                    samples=[list(self.channels(x,158,z)) for x,z in [(0,0),(-1,-1),(2,3),
                                                                     (-14,0),(-15,0),(16,0),(23,14)]])


def observe(c,addr,name,java):
    # Java clients recalculate local changes and the server can omit their
    # light deltas. A new observer receives the authoritative column lights.
    with closing(EditObserver(addr)) as fresh:
        fresh.name='Light'+name
        fresh.join()
        fresh.settle(.2)
        view=fresh.snapshot()
    if not java:
        live=c.snapshot()
        if live!=view:
            errors=[((x,y,z),list(c.channels(x,y,z)),list(fresh.channels(x,y,z)))
                    for y in range(156,161) for z in range(-15,16) for x in range(-15,25)
                    if c.channels(x,y,z)!=fresh.channels(x,y,z)]
            print('Mismatch with a fresh chunk',name,len(errors),errors[:6],flush=True)
            raise AssertionError((name,live,view))
    return view


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(EditObserver(addr)) as c:
            c.join(console,operator=True)
            c.measure('gamerule spawn_mobs false')
            c.issue(f'tp {PROBE} 0.5 160 0.5')
            c.send(13)
            c.phase('warp',(0,0),(.5,160.,.5))
            c.measure('time set midnight')
            c.measure('weather clear')
            stone=_state('minecraft:obsidian')
            c.measure('fill -14 159 -14 23 159 14 obsidian')
            assert all(c.state_at(x,159,z)==stone for x in range(-14,24) for z in range(-14,15))
            out['platform']=observe(c,addr,'platform',args.reference)
            for name,command in [
                ('same','fill -14 159 -14 23 159 14 obsidian'),
                ('holes','fill -3 159 -3 3 159 3 air'),
                ('lamps','fill -2 157 -2 2 157 2 glowstone'),
                ('clone','clone -2 157 -2 2 157 2 14 157 -2'),
                ('lid','fill -3 159 -3 3 159 3 obsidian'),
                ('remove','fill -2 157 -2 2 157 2 air'),
                ('sparse','fill -14 159 -14 23 159 14 glass outline'),
                ('clear','fill -14 159 -14 23 159 14 air'),
            ]:
                c.measure(command)
                out[name]=observe(c,addr,name,args.reference)
                print(name,out[name]['samples'],flush=True)
            assert out['platform']==out['same']
            assert out['lamps']['samples'][0][0]==14
            assert c.state_at(16,157,0)==_state('minecraft:glowstone')
        with launch() as (addr,console),closing(EditObserver(addr)) as c:
            c.join(console,operator=True)
            c.issue(f'tp {PROBE} 0.5 160 0.5')
            c.send(13)
            c.phase('warp',(0,0),(.5,160.,.5))
            c.settle(.5)
            out['reload']=c.snapshot()
            assert c.state_at(16,157,0)==_state('minecraft:glowstone')
            assert c.state_at(0,157,0)==0 and c.state_at(0,159,0)==0
            print('reload',out['reload']['samples'],flush=True)
            assert out['reload']==out['clear']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
