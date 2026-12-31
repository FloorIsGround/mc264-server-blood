#!/usr/bin/env python3
"""Isolate the first divergent feature on a controlled, shared input.

Use the paired terrain test first. Only use this diagnostic on locations
where the underlying terrain agrees. Supply earlier observed edits to
both sides and discard each attempt. This is a unit test, not a score of
independent generation. Normal world and ordered probes never read edits.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
import json
import re
import struct
import subprocess

from beichen import REPORT
from beichen_data import FULL
from beichen_dimension_columns import block_names
from beichen_generation_trace import PLACEMENT_KINDS, events, key, terrain
from beichen_worldgen_audit import SITES
from reference import BUNDLE_DIGEST, digest


def tree_steps(steps):
    """Expose individual tree attempts along with the prior outer-selector mutations."""
    for s in steps:
        offset=0
        for tree in s.get('trees',()):
            assert offset<=tree['first']<=tree['stop']<=len(s['writes'])
            if offset<tree['first']:
                yield dict(name='',writes=s['writes'][offset:tree['first']])
            offset=tree['stop']
            yield dict(name=tree['name'],step=s['step'],index=s['index'],
                       draws=tree['end']-tree['start'],request=tree,
                       writes=s['writes'][tree['first']:offset])
        if offset<len(s['writes']):
            yield dict(name='',writes=s['writes'][offset:])


def prepare(trace, site, pattern, dst, trees):
    dim,cx,cz=site
    low=-64 if dim.endswith('overworld') else 0
    coords=[(cx+i,cz+j) for i in range(-4,5) for j in range(-4,5)]
    owners=sorted((events(trace/(key(dim,*p)+'.events')),p) for p in coords)
    assert len({row[0][0] for row in owners})==81
    columns={p:terrain(trace/(key(dim,*p)+'.terrain')) for p in coords}
    history={p:{} for p in coords}
    targets=[]
    count=0
    with dst.open('wb') as out:
        out.write(bytes(4))
        for (_,steps),(x,z) in owners:
            inside=abs(x-cx)<=3 and abs(z-cz)<=3
            if trees and inside:
                steps=list(tree_steps(steps))
            chosen={i for i,s in enumerate(steps)
                    if inside and s['name'] and pattern.fullmatch(s['name'].removeprefix('minecraft:'))}
            delta={}
            if chosen:
                count+=1
                out.write(struct.pack('>iiI',x,z,len(chosen)))
                for j in range(9):
                    for i,state in history[x+j%3-1,z+j//3-1].items():
                        delta[j<<17|i]=state
            for seq,s in enumerate(steps):
                if seq in chosen:
                    out.write(struct.pack('>III',s['step']|(int(trees)<<31),s['index'],len(delta)))
                    if trees:
                        call=s['request']
                        name=call['name'].encode('ascii')
                        out.write(struct.pack('>IiiiI',call['start'],*call['xyz'],len(name)))
                        out.write(name+bytes((-len(name))%4))
                    out.write(b''.join(struct.pack('>II',k,v) for k,v in delta.items()))
                    delta.clear()
                expected={}
                writes=0
                for wx,y,wz,state in s['writes']:
                    p=wx>>4,wz>>4
                    if p not in columns:
                        continue
                    idx=(y-low)<<8 | (wz&15)<<4 | (wx&15)
                    if columns[p][idx]==state:
                        continue
                    columns[p][idx]=state
                    history[p][idx]=state
                    if chosen:
                        assert max(abs(x-p[0]),abs(z-p[1]))<=1
                        offset=((p[1]-z+1)*3+p[0]-x+1)<<17 | idx
                        delta[offset]=state
                        if seq in chosen:
                            expected[offset]=state
                            writes+=1
                if seq in chosen:
                    targets.append((x,z,s['name'].removeprefix('minecraft:'),s['draws'],writes,
                                    expected,s.get('placements'),s.get('request')))
        out.seek(0)
        out.write(struct.pack('>I',count))
    return targets


def read(path):
    with path.open('rb') as f:
        while header:=f.read(8):
            draws,length=struct.unpack('>II',header)
            assert length<=16<<20 and length%26==0
            placements=[]
            for _,_,n,x,y,z,a,b,i in struct.iter_unpack('>HHiiiiHHH',f.read(length)):
                placements.append((n,x,y,z,a,b,PLACEMENT_KINDS[i]))
            size,=struct.unpack('>I',f.read(4))
            assert size<=1<<22
            raw=f.read(size*8)
            assert len(raw)==size*8
            yield draws,size,dict(struct.iter_unpack('>II',raw)),placements


def absolute(x,z,off,low):
    tile=off>>17
    return ((x+tile%3-1)*16+(off&15),low+((off>>8)&511),(z+tile//3-1)*16+((off>>4)&15))


def inspect(trace, region, pattern, seed, runtime, exe, folder, trees):
    dim,cx,cz=region
    low=-64 if dim.endswith('overworld') else 0
    path=folder/key(dim,cx,cz)
    inp=path.with_suffix('.inputs')
    targets=prepare(trace,region,pattern,inp,trees)
    if not targets:
        print(path.name,'no matching features')
        return
    result=path.with_suffix('.attempts')
    stamp=digest(exe)
    subprocess.run(['nice','-n','15',exe,runtime,str(seed),inp,result,dim.split(':')[-1],'isolate'],
                   check=True,timeout=360)
    assert digest(exe)==stamp
    counts=defaultdict(Counter)
    failure=defaultdict(list)
    changes=defaultdict(Counter)
    name=cache(block_names())
    for target,test in zip(targets,read(result),strict=True):
        x,z,feature,draws,n,expect,sites,call=target
        actual,m,found,origins=test
        valid=call is None or call['ok']==bool(actual>>31)
        actual &= 0x7fffffff
        diff=[i for i in expect.keys()|found.keys() if expect.get(i)!=found.get(i)]
        same=not diff and draws==actual and valid
        counts[feature].update(cases=1,exact=same,draws=draws==actual,cells=not diff,changes=n==m,
                               delta=len(diff),expected=len(expect),native=len(found))
        if same and n==m and (sites is None or sites==origins):
            continue
        first=None
        if sites is not None and sites!=origins:
            k=next((j for j,(a,b) in enumerate(zip(sites,origins)) if a!=b),min(len(sites),len(origins)))
            first=[k,sites[max(0,k-2):k+2],origins[max(0,k-2):k+2]]
        for i in diff:
            changes[feature][(name(expect[i]) if i in expect else '-',name(found[i]) if i in found else '-')]+=1
        failure[feature].append(dict(pos=(x,z),call=call,success=valid,draws=(draws,actual),changes=(n,m),diff=len(diff),first=first,
            examples=[(*absolute(x,z,i,low),expect.get(i),found.get(i))for i in sorted(diff)[:10]]))
    rows={k:dict(**counts[k],failures=failure[k],pairs=[(*p,n)for p,n in changes[k].most_common(12)])for k in counts}
    path.with_suffix('.json').write_text(json.dumps(dict(binary=stamp,seed=seed,site=region,features=rows)))
    failed=[(n,r['cases']-r['exact'],r['delta']) for n,r in sorted(rows.items(),key=lambda p:-p[1]['delta'])
            if r['cases']!=r['exact']]
    print(path.name,len(targets),'trials, failures',failed[:10],flush=True)


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('trace',type=Path)
    p.add_argument('folder',type=Path)
    p.add_argument('--runtime',type=Path,default=FULL)
    p.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    p.add_argument('--trees',action='store_true',help='Replay only the recorded tree calls')
    p.add_argument('--sites',nargs='+',choices=list(SITES))
    p.add_argument('--features',default='.*',help='Regular expression for the placed feature ID')
    a=p.parse_args()
    if not __debug__:
        p.error('Use assertions')
    meta=json.loads((a.trace/'index.json').read_text())
    assert meta['bundle']==BUNDLE_DIGEST
    a.folder.mkdir(parents=True,exist_ok=True)
    chosen=meta['points'] if not a.sites else [['minecraft:overworld',*SITES[k]] for k in a.sites]
    for region in chosen:
        assert region in meta['points']
        inspect(a.trace,region,re.compile(a.features),meta['seed'],a.runtime.resolve(strict=True),
                a.exe.resolve(strict=True),a.folder,a.trees)


if __name__=='__main__':
    main()
