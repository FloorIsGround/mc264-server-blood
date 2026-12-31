#!/usr/bin/env python3
"""Compare protocol 779 splash impact strength, cover, range and instant effects."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import json
import struct

from bam_archery import Archer
from beichen import candidate, fixture
from beichen_reference import write_test_operator
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from protocol import var


class Target(Archer):
    def __init__(self,addr,console):
        super().__init__(addr,console)
        self.breaks = []

    def recv(self):
        kind,data = super().recv()
        if self.state=='play' and kind==48:
            event,_,color = struct.unpack_from('>iqi',data)
            if event in (2002,2007):
                self.breaks.append([event,color])
        return kind,data


def record(addr,console,use_item=False):
    rows = {}
    with closing(Target(addr,console)) as c:
        c.login()
        c.phase('login')
        c.warp(0,160,0)
        c.issue('fill -4 159 -4 9 159 4 stone')
        c.issue('gamerule minecraft:natural_health_regeneration false')
        c.issue('gamerule minecraft:spawn_mobs false')
        c.issue('difficulty normal')
        c.phase('arena')
        c.switch(False)
        for label,dist,name,scale in [
                ('close',0.5,'swiftness',1),('one',1,'swiftness',1),('two',2,'swiftness',1),
                ('three',3,'swiftness',1),('four',4,'swiftness',1),('outside',4.5,'swiftness',1),
                ('strong',2,'strong_swiftness',1),('short',2,'swiftness',0.5),
                ('cutoff',4.4,'slowness',1),('turtle',2,'turtle_master',1),
                ('frost',2,'freezing',1),('harm',2,'harming',1),('heal',2,'healing',1)]:
            c.issue('effect clear '+PROBE)
            c.phase('clean')
            c.afflictions.clear()
            c.breaks.clear()
            old = c.health
            tag = ('{Motion:[0.0d,-0.6d,0.0d],Item:{id:"minecraft:splash_potion",count:1,components:'
                   '{"minecraft:potion_contents":{potion:"minecraft:'+name+'"},"minecraft:potion_duration_scale":'
                   +str(float(scale))+'f}}}')
            c.issue(f'summon minecraft:splash_potion {dist+.5} 160.25 0.5 '+tag)
            c.wait(lambda:bool(c.breaks),'potion burst')
            c.phase('burst')
            assert len(c.breaks)==1
            rows[label] = dict(effects=sorted(c.afflictions),burst=c.breaks[0],health_delta=round(c.health-old,3))
            print(label,rows[label],flush=True)
        if use_item:
            c.switch(True)
            c.issue('effect clear '+PROBE)
            c.phase('clear hand')
            # Use a regular client packet. A downward throw at
            # the player's feet covers their whole hitbox despite spread.
            effects = [(54, bytes([1,13,0,0,0])), (55,struct.pack('>f',.5))]
            stack = var(1)+var(c.items['splash_potion'])+var(len(effects))+var(0)
            for key,data in effects:
                stack += var(key)+var(len(data))+data
            c.send(54, struct.pack('>h',0))
            c.send(57, struct.pack('>h',36)+stack)
            c.send(31, struct.pack('>dddffB',.5,160.,.5,0.,90.,1))
            c.send(13)
            c.phase('aim')
            c.afflictions.clear()
            c.breaks.clear()
            c.send(67,var(0)+var(1)+struct.pack('>ff',0.,90.))
            c.send(13)
            c.wait(lambda:bool(c.breaks),'thrown splash potion')
            c.phase('throw')
            rows['throw']=dict(effects=sorted(c.afflictions),burst=c.breaks[0])
            print('throw',rows['throw'],flush=True)
            c.issue('effect give '+PROBE+' breath_of_the_nautilus 3')
            c.issue('effect give '+PROBE+' dolphins_grace 3')
            c.afflictions.clear()
            c.phase('aquatic')
            rows['aquatic']=sorted(c.afflictions)
            print('aquatic',rows['aquatic'],flush=True)
    return rows


def main():
    p = ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--reference',action='store_true')
    mode.add_argument('--host')
    p.add_argument('--exe',type=Path)
    p.add_argument('--against',type=Path)
    p.add_argument('--use-item',action='store_true')
    p.add_argument('output',type=Path)
    args = p.parse_args()
    if not __debug__ or args.output.exists() or bool(args.exe)!=bool(args.host):
        p.error('Use assertions, a new output, and a candidate binary with --host')
    if args.reference:
        with vanilla(distance=2) as (endpoint,console):
            data = record(endpoint,console,args.use_item)
        binary = BUNDLE_DIGEST
    else:
        binary = digest(args.exe)
        ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=7',args.host]
        with fixture(ssh,full=True) as work:
            write_test_operator(ssh,work[0])
            with candidate(args.host,'flat',4,2,full=True,reuse=work,workers=4,guard=True,
                           executable=args.exe) as endpoint:
                data = record(endpoint,None,args.use_item)
        assert digest(args.exe)==binary
    with args.output.open('x') as out:
        json.dump(dict(binary=binary,rows=data),out,indent=2)
        out.write('\n')
    assert data['one']['effects'] and not data['outside']['effects']
    if args.use_item:
        assert data['throw']['effects']==[['speed',0,1800]]
        assert data['aquatic']==[['breath_of_the_nautilus',0,60],['dolphins_grace',0,60]]
    if args.against:
        reference=json.loads(args.against.read_bytes())
        assert reference['binary']==BUNDLE_DIGEST
        errors={key:(ref,data.get(key)) for key,ref in reference['rows'].items() if ref!=data.get(key)}
        assert not errors,errors


if __name__=='__main__':
    main()
