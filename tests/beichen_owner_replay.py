#!/usr/bin/env python3
"""Compare streamed chunk packets to in-memory generation in the identical owner order."""
from argparse import ArgumentParser
from array import array
from collections import Counter
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import struct
import subprocess

from anvil import _registries
from beichen import REPORT
from beichen_columns import registry_map, sample
from beichen_data import FULL
from beichen_dimensions import decode
from beichen_stage_diff import block_names, read_native
from beichen_streamed import route
from beichen_worldgen_audit import SITES
from reference import digest


# Stages stop before post-processing. Keep all resulting differences
# visible, including plant cleanup, mineshaft supports and bubble columns.
CHECKS={key:(34,'overworld',center) for key,center in SITES.items()}
CHECKS.update({
    'nether':(34,'the_nether',(-1,-1)), 'end':(34,'the_end',(6,0)),
    'basalt':(1,'the_nether',(31,-33)), 'crimson':(481516234200017,'the_nether',(-70,-39)),
    'portal':(34,'the_nether',(184,203)), 'end_ship':(34,'the_end',(-17,84)),
    'monument':(34,'overworld',(-126,-78)), 'mansion':(34,'overworld',(38,186)),
    'pyramid':(34,'overworld',(182,183)), 'stronghold':(34,'overworld',(-9,-118)),
    'trial':(34,'overworld',(1,50)),
})


def requests(points):
    ordered = {}
    for x,z in points:
        for i in (-1,0,1):
            for j in (-1,0,1):
                ordered.setdefault((x+i,z+j),None)
    return list(ordered)


def one(exe,runtime,folder,site,mapping):
    seed,dim,center=CHECKS[site]
    base = -64 if dim=='overworld' else 0
    sections = 24 if base else 16
    points=route(*center)
    owners=requests(points)
    assert len(owners)==81 and len(points)==49
    inp=folder/(site+'.owners')
    out=folder/(site+'.raw')
    inp.write_bytes(b''.join(struct.pack('>ii',*p) for p in owners))
    subprocess.run(['nice','-n','18',exe,runtime,str(seed),inp,out,dim,'stages'],
                   env=dict(os.environ,BLOOD_THREADS='1'),check=True,timeout=240)
    with out.open('rb') as f:
        _,_,reference=read_native(f,owners,sections*4096)
    packets=sample(exe,points,folder,site,world=dim,seed=seed,runtime=runtime,center=center)
    name=cache(block_names())
    bad=Counter()
    examples={}
    chunks=[]
    for pos,packet in packets.items():
        states,_,_ = decode(packet,mapping,sections)
        if array('H',states)==reference[pos]:
            continue
        chunks.append(pos)
        for i,(a,b) in enumerate(zip(reference[pos],states,strict=True)):
            if a==b:
                continue
            k=name(a),name(b)
            bad[k]+=1
            x,y,z=16*pos[0]+(i&15),base+(i>>8),16*pos[1]+((i>>4)&15)
            examples.setdefault(k,[x,y,z,a,b])
    rows=[[*k,t,examples[k]] for k,t in bad.most_common()]
    print(site,'differences',bad.total(),'in',len(chunks),'chunks',rows[:2],flush=True)
    return dict(seed=seed,dimension=dim,center=center,changed=chunks,differences=bad.total(),pairs=rows)


def main(a):
    exe = a.exe.resolve(strict=True)
    runtime=a.runtime.resolve(strict=True)
    reg={i:k for k,i in _registries()[1].items()}
    mapping={i:reg[v] for i,v in registry_map().items()}
    result=dict(native=digest(exe),sites={})
    for label in a.sites or CHECKS:
        with TemporaryDirectory(dir=REPORT) as tmp:
            result['sites'][label]=one(exe,runtime,Path(tmp),label,mapping)
    assert digest(exe)==result['native']
    with a.output.open('x') as stream:
        json.dump(result,stream,indent=2)
        stream.write('\n')


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    p.add_argument('--runtime',type=Path,default=FULL)
    p.add_argument('--sites',nargs='+',choices=CHECKS)
    p.add_argument('output',type=Path)
    args=p.parse_args()
    if not __debug__ or args.output.exists():
        p.error('Enable assertions and supply a new report path')
    main(args)
