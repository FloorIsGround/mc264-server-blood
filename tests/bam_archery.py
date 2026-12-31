#!/usr/bin/env python3
"""Observe bow release, projectile attribution and effects on both 779 servers."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
from time import monotonic
import json
import math
import struct

from bam_detection import Range
from beichen import candidate, fixture
from beichen_bastion_mobs import registry
from beichen_blazes import vector
from beichen_reference import write_test_operator
from protocol import read_var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla


VARIANTS = {'skeleton': None, 'stray': ('slowness',600),
            'bogged': ('poison',100), 'parched': ('weakness',600)}


class Archer(Range):
    def __init__(self,address,console):
        super().__init__(address,console)
        self.types = {i:k.split(':')[-1] for i,k in registry('entity_type').items()}
        self.effects = registry('mob_effect')
        self.bows = {}
        self.health = 20.
        self.hits = []
        self.hit_times = []
        self.afflictions = []

    def recv(self):
        kind,data = super().recv()
        if self.state != 'play':
            return kind,data
        src = BytesIO(data)
        if kind == 51:
            self.entity = struct.unpack_from('>i',data)[0]
        elif kind == 1:
            eid = read_var(src.read)
            src.read(16)
            name = self.types[read_var(src.read)]
            x,y,z = struct.unpack('>ddd',src.read(24))
            if name in VARIANTS and y==160. and abs(z-.5)<.5:
                self.shooters.add(eid)
            if name=='arrow' and 159<y<164 and abs(z-.5)<2:
                velocity = vector(src)
                src.read(3)
                owner = read_var(src.read)
                assert not src.read()
                self.bows[eid] = dict(owner=owner in self.shooters, origin=[x,y,z],
                                       speed=math.hypot(*velocity),color=-1,burning=False)
        elif kind == 102:
            row = self.bows.get(read_var(src.read))
            if row is not None:
                while True:
                    field = src.read(1)[0]
                    if field==255:
                        break
                    codec = read_var(src.read)
                    if codec==1:
                        value = read_var(src.read)
                        if field==11:
                            row['color'] = value - (1<<32) if value>=1<<31 else value
                    elif codec in (0,8):
                        flags = src.read(1)[0]
                        if field==0:
                            row['burning'] = bool(flags&1)
                    else:
                        raise ValueError(('Arrow metadata',field,codec))
        elif kind==26 and read_var(src.read)==self.entity:
            damage,cause,direct = [read_var(src.read) for _ in range(3)]
            self.hit_times.append(monotonic())
            self.hits.append(dict(source=damage,shooter=cause-1 in self.shooters,arrow=direct-1 in self.bows))
        elif kind==136 and read_var(src.read)==self.entity:
            effect,amp,ticks = [read_var(src.read) for _ in range(3)]
            self.afflictions.append([self.effects[effect].split(':')[-1],amp,ticks])
        elif kind==107:
            self.health = struct.unpack_from('>f',data)[0]
        return kind,data


def trial(address,console):
    results = {}
    with closing(Archer(address,console)) as c:
        c.login()
        c.phase('login')
        c.warp(0,160,0)
        for cmd in ['fill -2 159 -2 8 159 2 stone','gamerule minecraft:spawn_mobs false',
                    'gamerule minecraft:natural_health_regeneration false','time set midnight','weather clear']:
            c.issue(cmd)
        for x in (0,4):
            for i,z in [(x-1,0),(x+1,0),(x,-1),(x,1)]:
                c.issue(f'setblock {i} 160 {z} stone')
            c.issue(f'fill {x-1} 162 -1 {x+1} 162 1 stone')
        c.phase('arena')
        for name in [*VARIANTS,'flame']:
            c.switch(True)
            c.issue('difficulty peaceful')
            c.wait(lambda: not c.shooters,'previous shooter removed')
            c.issue('effect clear '+PROBE)
            c.issue('effect give '+PROBE+' instant_health 1 3')
            c.issue('difficulty hard')
            c.phase('ready '+name)
            c.switch(False)
            c.bows.clear()
            c.hits.clear()
            c.hit_times.clear()
            c.afflictions.clear()
            initial = c.health
            mob = name if name!='flame' else 'skeleton'
            extra = '' if name!='flame' else ',components:{"minecraft:enchantments":{"minecraft:power":3,"minecraft:flame":1}}'
            c.issue(f'summon minecraft:{mob} 4.5 160 0.5 '+(
                '{PersistenceRequired:1b,equipment:{mainhand:{id:"minecraft:bow",count:1'+extra+'}}}'))
            c.wait(lambda: bool(c.shooters),'one archer')
            start = c.clocks
            c.wait(lambda: c.hits or c.clocks>=start+10,'projectile hit or time limit')
            c.phase('result '+name)
            # Mark a duplicate during the first eight ticks. A normal
            # second poison pulse may arrive later during a slow read.
            early = sum(t-c.hit_times[0]<.4 for t in c.hit_times)
            present = dict(shots=list(c.bows.values()),hits=list(c.hits),effects=list(c.afflictions),early_hits=early,
                           health_before=initial,health_after=c.health)
            print(name,present,flush=True)
            results[name] = present
    return results


def check(rows,reference):
    for name,row in rows.items():
        assert row['shots'] and row['hits'], (name,row)
        shot = row['shots'][0]
        assert shot['owner'] and all(1.43 < v['speed'] < 1.78 for v in row['shots'])
        assert row['hits'][0]['arrow'] and row['hits'][0]['shooter']
        if name=='bogged':
            assert row['early_hits']==1, ('Unexpected poison during damage immunity',row)
        if VARIANTS.get(name):
            kind,ticks = VARIANTS[name]
            assert [kind,0,ticks] in row['effects'], (name,row['effects'])
        if reference:
            expected = reference[name]
            assert row['hits'][0]==expected['hits'][0]
            other = expected['shots'][0]
            assert abs(shot['origin'][1]-other['origin'][1])<0.001
            assert shot['burning']==other['burning'] and shot['color']==other['color'], (name,shot,other)


def main():
    p = ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--host')
    mode.add_argument('--reference',action='store_true')
    p.add_argument('--exe',type=Path)
    p.add_argument('--against',type=Path)
    p.add_argument('--check',action='store_true')
    p.add_argument('output',type=Path)
    args = p.parse_args()
    if not __debug__ or args.output.exists() or bool(args.exe)!=bool(args.host):
        p.error('Use assertions, a new output, and a candidate binary with --host')
    if args.reference:
        binary = BUNDLE_DIGEST
        with vanilla(distance=2) as (endpoint,console):
            data = trial(endpoint,console)
    else:
        binary = digest(args.exe)
        ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=7',args.host]
        with fixture(ssh,full=True) as work:
            write_test_operator(ssh,work[0])
            with candidate(args.host,'flat',4,2,full=True,reuse=work,workers=4,guard=True,
                           executable=args.exe) as endpoint:
                data = trial(endpoint,None)
        assert binary==digest(args.exe)
    with args.output.open('x') as f:
        json.dump(dict(binary=binary,rows=data),f,indent=2)
        f.write('\n')
    if args.check or args.against:
        ref = None
        if args.against:
            capture = json.loads(args.against.read_bytes())
            assert capture['binary']==BUNDLE_DIGEST
            ref = capture['rows']
        check(data,ref)


if __name__=='__main__':
    main()
