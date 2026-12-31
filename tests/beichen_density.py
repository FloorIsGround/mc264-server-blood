#!/usr/bin/env python3
"""Compare final density samples before structures. See DensityCheck.java for reference generation."""
from argparse import ArgumentParser
from array import array
from pathlib import Path
from collections import Counter
import json
import os
import struct
import subprocess
import sys

from reference import digest


def values(path):
    floats=array('f')
    floats.frombytes(path.read_bytes())
    if sys.byteorder=='little':
        floats.byteswap()
    return floats


def compare(exe, runtime, reference, output, only=()):
    output.mkdir(parents=True,exist_ok=True)
    fingerprint=digest(exe)
    result={}
    for line in (reference/'plan').read_text().splitlines():
        key, seed, world, *fields=line.split()
        if only and key not in only:
            continue
        points=list(zip(*[iter(map(int,fields))]*2,strict=True))
        h={'overworld':384,'the_nether':128,'the_end':128}[world]
        low=-64 if h==384 else 0
        keys=output/(key+'.positions')
        keys.write_bytes(b''.join(struct.pack('>ii',x,z) for x,z in points))
        dest=output/(key+'.floats')
        subprocess.run([exe,runtime,seed,keys,dest,world,'density'],env=dict(os.environ,BLOOD_THREADS='1'),
                       timeout=180,check=True)
        java=values(reference/'ref'/dest.name)
        native=values(dest)
        assert len(java)==len(native)==len(points)*256*h
        counts=Counter()
        peak=0
        examples=[]
        for i,(a,b) in enumerate(zip(java,native,strict=True)):
            if a==b:
                continue
            idx,dy=divmod(i,h)
            part,d=divmod(idx,256)
            dx,dz=divmod(d,16)
            cx,cz=points[part]
            counts['different']+=1
            if dx%4==dz%4==dy%8==0:
                counts['corners']+=1
            if (a>0)!=(b>0):
                counts['changed_sign']+=1
                if len(examples)<10:
                    examples.append([cx*16+dx,dy+low,cz*16+dz,a,b])
            peak=max(peak,abs(a-b))
        result[key]=dict(total=len(java),errors=counts,peak=peak,examples=examples)
        print(key,len(java),dict(counts),peak,examples[:2],flush=True)
    assert result and digest(exe)==fingerprint
    (output/'report.json').write_text(json.dumps({'binary':fingerprint,'samples':result},indent=2)+'\n')
    count=sum(row['errors']['different'] for row in result.values())
    if count:
        raise SystemExit(f'{count} differing float values. See {output}/report.json')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('exe',type=Path)
    parser.add_argument('runtime',type=Path)
    parser.add_argument('reference',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('only',nargs='*')
    args=parser.parse_args()
    if not __debug__:
        parser.error('Assertions required')
    compare(args.exe.resolve(strict=True),args.runtime,args.reference,args.output,args.only)
