#!/usr/bin/env python3
"""Attribute pre-decoration differences to noise, carving decisions and surface inputs."""
from argparse import ArgumentParser
from array import array
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
import json
import os
import struct
import subprocess
import sys
import zlib

from beichen import REPORT
from beichen_data import FULL
from beichen_dimension_columns import block_names
from beichen_generation_trace import key, terrain
from beichen_worldgen_audit import SITES
from reference import BUNDLE_DIGEST, digest


def words(raw):
    values=array('H')
    values.frombytes(raw)
    if sys.byteorder=='little':
        values.byteswap()
    return values


def columns(raw, pos, height):
    stride = height*2+28
    assert len(raw)==256*stride
    result = {}
    for j in range(0,len(raw),stride):
        x,z,top,dx,dz = struct.unpack_from('>iiiii', raw, j)
        assert (x>>4,z>>4)==pos and (x,z) not in result
        depth, level = struct.unpack_from('>ii', raw, j+stride-8)
        cells = words(raw[j+20:j+stride-8])
        result[x,z]=(top,dx,dz,depth,level,cells)
    return result


def inspect(exe, runtime, trace, site, output):
    meta = json.loads((trace/'index.json').read_text())
    assert meta['bundle']==BUNDLE_DIGEST and list(site) in meta['points']
    dim,cx,cz = site
    low,h = (-64,384) if dim.endswith('overworld') else (0,256)
    label = key(*site)
    native = output/(label+'.inputs')
    keys = output/(label+'.keys')
    positions = [(cx+i,cz+j) for i in range(-4,5) for j in range(-4,5)]
    keys.write_bytes(b''.join(struct.pack('>ii',*pos) for pos in positions))
    stamp = digest(exe)
    subprocess.run(['nice','-n','16',exe,runtime,str(meta['seed']),keys,native,dim.split(':')[-1],'materials'],
                   env=dict(os.environ,BLOOD_THREADS='1'),timeout=240,check=True)
    assert digest(exe)==stamp
    totals,changes,cause = Counter(),Counter(),Counter()
    example = defaultdict(list)
    chunks = []
    name=cache(block_names())

    def report(k,record):
        totals[k]+=1
        if len(example[k])<10:
            example[k].append(record)

    with native.open('rb') as src:
        for pos in positions:
            filename = key(dim,*pos)
            j = columns(zlib.decompress((trace/(filename+'.materials')).read_bytes()), pos, h)
            b = columns(src.read(256*(h*2+28)),pos,h)
            left = terrain(trace/(filename+'.terrain'))
            right = words(src.read(512*h))
            assert len(left)==len(right)==256*h and j.keys()==b.keys()
            prior = totals.copy()
            for (x,z),a in j.items():
                v = b[x,z]
                for k,u,w in zip(('top','dx','dz','depth','level'),a[:5],v[:5],strict=True):
                    if u!=w:
                        report(k,(x,z,u,w))
                if a[5]==v[5]:
                    continue
                for i,(u,w) in enumerate(zip(a[5],v[5],strict=True)):
                    if u==w:
                        continue
                    if (u&32767)!=(w&32767):
                        report('density',(x,low+i,z,u&32767,w&32767))
                    if u>>15!=w>>15:
                        report('mask',(x,low+i,z,u>>15,w>>15))
            if left!=right:
                for i,(u,w) in enumerate(zip(left,right,strict=True)):
                    if u==w:
                        continue
                    x,z=pos[0]*16+(i&15),pos[1]*16+((i>>4)&15)
                    a,v=j[x,z],b[x,z]
                    y=i//256
                    rec=(x,low+y,z,name(u),name(w),a[:5],v[:5],a[5][y],v[5][y])
                    report('terrain',rec)
                    changes[name(u),name(w)]+=1
                    if (a[5][y]&32767)!=(v[5][y]&32767):
                        why='initial density'
                    elif a[5][y]!=v[5][y]:
                        why='mask'
                    elif a[5][y]>>15:
                        why='carved'
                    elif y+1<h and a[5][y+1]>>15:
                        why='below carve'
                    elif a[3:5]!=v[3:5]:
                        why='surface thresholds'
                    elif a[:3]!=v[:3]:
                        why='surface height'
                    else:
                        why='material'
                    report('sample_'+why,rec)
                    cause[why]+=1
            chunks.append([*pos,{k:n for k,n in (totals-prior).items() if not k.startswith('sample_')}])
        assert not src.read()
    counts = {k:n for k,n in totals.items() if not k.startswith('sample_')}
    result = dict(site=site,seed=meta['seed'],binary=stamp,counts=counts,chunks=chunks,
                  groups=cause,changes=[[*k,n] for k,n in changes.most_common()],examples=example)
    (output/(label+'.json')).write_text(json.dumps(result,separators=(',',':'))+'\n')
    print(label,counts,dict(cause),flush=True)
    return result


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('trace',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--runtime',type=Path,default=FULL)
    p.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    p.add_argument('--sites',nargs='+',choices=list(SITES))
    a=p.parse_args()
    if not __debug__:
        p.error('Run with assertions enabled')
    a.output.mkdir(parents=True,exist_ok=True)
    points=json.loads((a.trace/'index.json').read_text())['points']
    if a.sites:
        points=[('minecraft:overworld',*SITES[k]) for k in a.sites]
    for site in points:
        inspect(a.exe.resolve(strict=True),a.runtime.resolve(strict=True),a.trace,site,a.output)
