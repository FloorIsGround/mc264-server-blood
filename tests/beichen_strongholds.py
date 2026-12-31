#!/usr/bin/env python3
"""Compare structure ownership and room choices from the two independent generators."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import re
import struct
import subprocess

from beichen import REPORT
from beichen_data import FULL
from reference import digest


SEEDS = (34, 1, -903298721, 481516234200017, 0, -99991)
DOORS = ('OPENING','WOOD_DOOR','GRATES','IRON_DOOR')


def choices(tag):
    raw = dict(re.findall(r'(\w+):"?(\w+)',tag))
    door = DOORS.index(raw['EntryDoor'])
    bits = 0
    for names in [('Left','Right'), ('leftLow','leftHigh','rightLow','rightHigh'), ('Tall',)]:
        for i,k in enumerate(names):
            if raw.get(k)=='1b':
                bits |= 1<<i
    return door, int(raw.get('Type',raw.get('Steps',bits)))


def parse(path, java=False):
    plans={}
    row=None
    with path.open() as f:
        for line in f:
            words = line.rsplit('[STDOUT]: ',1)[-1].split()
            if not words:
                continue
            if words[0]=='ring':
                seed,slot,cx,cz,count=map(int,words[1:])
                assert (seed,slot) not in plans
                row=[]
                plans[seed,slot]=(cx,cz,count,row)
            elif words[0]=='piece':
                assert row is not None
                door,mask=choices(words[10]) if java else map(int,words[10:])
                row.append((*words[1:4],*map(int,words[4:10]),door,mask))
    for (x,z,n,parts) in plans.values():
        assert n==len(parts) and n>0 and parts[0][0]=='shstart'
        assert sum(p[0]=='shpr' for p in parts)==1
    return plans


def summary(seed, want, got):
    result = Counter()
    example = None
    for key,(x,z,n,rooms) in got.items():
        assert key[0]==seed and key in want
        cx,cz,total,ref = want[key]
        result.update(rings=1,positions=(x,z)==(cx,cz),layouts=ref==rooms,java=total,blood=n,
                      matched=sum(a==b for a,b in zip(ref,rooms)))
        if example is None and (ref!=rooms or (x,z)!=(cx,cz)):
            i=next((i for i,(a,b) in enumerate(zip(ref,rooms)) if a!=b),min(total,n))
            example=(key,(cx,cz,total),(x,z,n),i,ref[i:i+1],rooms[i:i+1])
    print(seed,dict(result),flush=True)
    if example is not None:
        print('First mismatch',example,flush=True)
    return result


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('java',type=Path,help='tests/compat/check.sh --strongholds output')
    p.add_argument('output',type=Path)
    p.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    p.add_argument('--runtime',type=Path,default=FULL)
    p.add_argument('--count',type=int,default=128)
    p.add_argument('--seeds',type=int,nargs='+',choices=SEEDS,default=SEEDS)
    a=p.parse_args()
    if not __debug__ or not 1<=a.count<=128:
        p.error('Use assertions and 1 through 128 candidate slots')
    ref=parse(a.java,True)
    assert len(ref)==128*len(SEEDS)
    a.output.mkdir(exist_ok=True,parents=True)
    args=a.output/'rings.keys'
    args.write_bytes(b''.join(struct.pack('>ii',i,0) for i in range(a.count)))
    total=Counter()
    stamp=digest(a.exe)
    for seed in a.seeds:
        path=a.output/f'rings-{seed}.log'
        subprocess.run(['nice','-n','16',a.exe.resolve(),a.runtime.resolve(),str(seed),args,path,'overworld','rings'],
                       check=True,timeout=600)
        assert digest(a.exe)==stamp
        result=parse(path)
        assert set(result)=={(seed,i)for i in range(a.count)}
        total.update(summary(seed,ref,result))
    print('Combined',dict(total))
    assert total['positions']==total['rings']==total['layouts'] and total['java']==total['matched']==total['blood']


if __name__=='__main__':
    main()
