#!/usr/bin/env python3
"""Check last-write-wins at the corner of four regions during travel and shutdown."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import re

from anvil import _state,_unpack,read_record
from bam_dimension_exchange import HOME,Surveyor
from bam_save_bridge import LOCAL,SEED,items,local_bam,remote_bam
from bam_session import add_arguments,compare
from reference import BUNDLE,BUNDLE_DIGEST,PROBE,_vanilla_run,digest


Y=173
POINTS=((-1,-513),(0,-513),(-1,-512),(0,-512))
MATERIALS=('iron_block','gold_block','diamond_block','lapis_block','emerald_block','copper_block')


def truth(version):
    return [[_state('minecraft:'+MATERIALS[version]),[[i,'minecraft:iron_ingot',version*8+i+1]]]
            for i in range(4)]


def disk(save):
    region=save/'dimensions/minecraft/overworld/region'
    out=[]
    for x,z in POINTS:
        chunk=read_record(region,x//16,z//16)
        assert chunk and chunk['status']=='minecraft:full'
        section=next(s for s in chunk['sections'] if s['Y']==Y//16)
        marker=_unpack(section['block_states'],False)[(Y%16)*256+(z%16)*16+x%16]
        barrel=next(be for be in chunk.get('block_entities',[]) if
                    (be['x'],be['y'],be['z'])==(x,Y+1,z))
        out.append([marker,[list(v) for v in items(barrel.get('Items',[]))]])
    return out


class Shuttle(Surveyor):
    def change(self,version):
        for i,(x,z) in enumerate(POINTS):
            self.issue(f'setblock {x} {Y} {z} '+MATERIALS[version])
            if version==0:
                self.issue(f'setblock {x} {Y+1} {z} barrel')
            self.issue(f'item replace block {x} {Y+1} {z} container.{i} with iron_ingot {version*8+i+1}')
        self.settle(.16)

    def inspect(self):
        data=[]
        for x,z in POINTS:
            comp=self.query((x,Y+1,z))
            data.append([self.state_at(x,Y,z),[list(v) for v in items(comp.get('Items',[]))] if comp else None])
        return data

    def pending(self):
        self.feedback.clear()
        self.issue('bam')
        self.wait(lambda:any('Saves ' in str(row) for row in self.feedback),'queue sample')
        for row in self.feedback:
            match=re.search(r'Saves (\d+) queued, (idle|writing)',str(row))
            if match:
                return int(match[1]),match[2]
        raise AssertionError('Missing queue measurement')

    def leave(self,attempt,reference,flush):
        self.transfer(HOME,0,198,0)
        assert all((x//16,z//16) not in self.loaded for x,z in POINTS)
        if not reference:
            # A successful observation is evidence of pending work. A quiet
            # sample does not prove the worker never ran.
            start=monotonic()
            marks=[]
            while monotonic()-start<1.6:
                mark=self.pending()
                if mark and (not marks or mark!=marks[-1]):
                    marks.append(mark)
                if mark and (mark[0] or mark[1]=='writing'):
                    break
                self.settle(.06)
            print('queue',attempt,marks,flush=True)
        else:
            self.settle(.45)
        if flush:
            self.feedback.clear()
            self.issue('save-all flush')
            self.wait(lambda:any('save.success' in str(t).lower() or 'saved the game' in str(t).lower()
                                 for t in self.feedback),'manual save',timeout=35)


def exam(args):
    if digest(BUNDLE)!=BUNDLE_DIGEST or 'eula=true' not in (LOCAL/'eula.txt').read_text().splitlines():
        raise RuntimeError('Missing accepted reference')
    native=remote_bam if args.host else local_bam
    out={}
    with TemporaryDirectory(dir=LOCAL,prefix='save-pressure-') as temp:
        root=Path(temp)
        save=root/f'seed{SEED}'
        (root/'eula.txt').symlink_to(LOCAL/'eula.txt')
        for leg in range(3):
            instance=(_vanilla_run(root,SEED,3,None,None,3,2) if args.reference
                      else native(args,root,save,save_control=True))
            with instance as (addr,console),closing(Shuttle(addr)) as c:
                c.join(console,operator=True)
                assert c.op==4
                c.issue('gamerule spawn_mobs false')
                c.issue('gamerule random_tick_speed 0')
                c.transfer(HOME,1,198,-512)
                if leg==0:
                    c.change(0)
                    out['initial']=c.inspect()
                    for step in range(1,4):
                        c.leave(step,args.reference,step==2)
                        c.transfer(HOME,1,198,-512)
                        out[f'return {step}']=c.inspect()
                        c.change(step)
                        out[f'edit {step}']=c.inspect()
                    c.leave('stop',args.reference,False)
                elif leg==1:
                    out['restart']=c.inspect()
                    c.change(4)
                    c.leave('flush',args.reference,True)
                    c.transfer(HOME,1,198,-512)
                    out['forced save']=c.inspect()
                    c.change(5)
                else:
                    out['second restart']=c.inspect()
            out[f'disk {leg}']=disk(save)
            print('disk',leg,out[f'disk {leg}'],flush=True)
        expected={'initial':0,'restart':3,'forced save':4,'second restart':5,'disk 0':3,'disk 1':5,'disk 2':5}
        for i in range(1,4):
            expected[f'return {i}']=i-1
            expected[f'edit {i}']=i
        assert set(out)==set(expected)
        for label,version in expected.items():
            if out[label]!=truth(version):
                print('stale',label,out[label],truth(version),flush=True)
                if args.reference:
                    raise AssertionError(label)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
