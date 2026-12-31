#!/usr/bin/env python3
"""Save and reopen different blocks and inventories at identical positions in all dimensions."""
from argparse import ArgumentParser
from contextlib import closing
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic

from anvil import _state, _unpack, read_record
from bam_gate_rules import Gate
from bam_save_bridge import LOCAL, SEED, items, local_bam, remote_bam
from bam_tag_queries import Inspector
from beichen_dimensions import HOME, NETHER, END
from protocol import window
from reference import BUNDLE, BUNDLE_DIGEST, PROBE, _vanilla_run, digest
from travel import block_state


CONTENTS={HOME:('iron_block','apple',3),NETHER:('gold_block','emerald',5),
          END:('diamond_block','iron_ingot',7)}
X,Y,Z=-252,172,52


class Surveyor(Gate,Inspector):
    def transfer(self,realm,x,y,z):
        self.feedback.clear()
        prev=len(self.teleports)
        self.issue(f'execute in {realm} run tp {PROBE} {x+.5} {y} {z+.5}')
        self.send(13)
        until=monotonic()+90
        # Finish the whole view before leaving it. Java may withdraw pending
        # chunks on a second teleport before those chunks have been sent.
        goal=(x//16,z//16)
        while (self.loading or self.world!=realm or len(self.teleports)==prev or
               self.center!=goal or self.loaded.keys()!=window(goal,self.radius) or self.batch is not None):
            assert monotonic()<until,(realm,self.world,self.center,self.pos,self.feedback[:1])
            self.observe()
        assert self.pos==(x+.5,float(y),z+.5),(realm,self.pos)
        self.settle(.55)

    def snapshot(self):
        info=self.query((X+1,Y,Z))
        value=self.blocks.get((X,Y,Z))
        if value is None:
            value=block_state(self.loaded[X//16,Z//16],X,Y,Z,min_y=-64 if self.world==HOME else 0)
        return [value,items(info.get('Items',[])) if info else None]

    def collect(self,step):
        seen={}
        for realm in (NETHER,END,HOME):
            self.transfer(realm,X-2,Y,Z)
            block,item,count=CONTENTS[realm]
            if step==0:
                self.issue(f'fill {X-3} {Y-1} {Z-1} {X+2} {Y-1} {Z+1} obsidian')
                self.issue(f'setblock {X} {Y} {Z} {block}')
                self.issue(f'setblock {X+1} {Y} {Z} barrel')
                self.issue(f'item replace block {X+1} {Y} {Z} container.1 with {item} {count}')
                self.settle(.5)
            seen[realm]=[self.snapshot()]
            if step==1:
                self.issue(f'item replace block {X+1} {Y} {Z} container.1 with {item} {count+1}')
                self.settle(.45)
                seen[realm].append(self.snapshot())
            print('sample',step,realm,seen[realm],flush=True)
        self.transfer(HOME,0,160,0)
        return seen


def on_disk(save,realm):
    path=save/'dimensions/minecraft'/realm.split(':')[1]/'region'
    chunk=read_record(path,X//16,Z//16)
    if not chunk:
        return None
    section=next((s for s in chunk.get('sections',[]) if s['Y']==Y//16),None)
    if not section or 'block_states' not in section:
        return None
    block=_unpack(section['block_states'],False)[(Y%16)*256+(Z%16)*16+X%16]
    barrel=next((be for be in chunk.get('block_entities',[]) if
                 (be['x'],be['y'],be['z'])==(X+1,Y,Z)),None)
    return [block,items(barrel.get('Items',[])) if barrel else None]


def expected(realm,changed):
    block,item,count=CONTENTS[realm]
    return [_state('minecraft:'+block),[(1,'minecraft:'+item,count+int(changed))]]


def run(args):
    if digest(BUNDLE)!=BUNDLE_DIGEST or 'eula=true' not in (LOCAL/'eula.txt').read_text().splitlines():
        raise RuntimeError('Missing accepted reference')
    out=dict(binary=digest(args.exe),java=BUNDLE_DIGEST,first=args.first,records=[],problems=[])
    native=remote_bam if args.host else local_bam
    with TemporaryDirectory(dir=LOCAL,prefix='dimension-exchange-') as temp:
        root=Path(temp)
        (root/'eula.txt').symlink_to(LOCAL/'eula.txt')
        save=root/f'seed{SEED}'
        other='java' if args.first=='bam' else 'bam'
        for step,name in enumerate((args.first,other,args.first)):
            print('starting',name,step,flush=True)
            context=_vanilla_run(root,SEED,3,None,None,3,2) if name=='java' else native(args,root,save)
            with context as (addr,console),closing(Surveyor(addr)) as c:
                c.join(console,operator=True)
                if step==0:
                    c.setup()
                    c.issue('gamerule random_tick_speed 0')
                live=c.collect(step)
            disk={realm:on_disk(save,realm) for realm in CONTENTS}
            print('closed',name,disk,flush=True)
            for realm in CONTENTS:
                if live[realm][0]!=expected(realm,step==2):
                    out['problems'].append([step,realm,'join'])
                if live[realm][-1]!=expected(realm,step>=1):
                    out['problems'].append([step,realm,'last'])
                if disk[realm]!=expected(realm,step>=1):
                    out['problems'].append([step,realm,'disk'])
            out['records'].append(dict(server=name,live=live,disk=disk))
    assert out['binary']==digest(args.exe)
    with args.output.open('x') as output:
        json.dump(out,output,indent=2,sort_keys=True)
    assert not out['problems'],out['problems']
    print('All three dimensions and both writers passed')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--first',choices=('java','bam'),required=True)
    parser.add_argument('--exe',type=Path,required=True)
    parser.add_argument('--host')
    args=parser.parse_args()
    if not __debug__ or args.output.exists() or (args.host and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.@-]*',args.host)):
        parser.error('Use assertions, a fresh output and a trusted host')
    os.umask(0o077)
    run(args)
