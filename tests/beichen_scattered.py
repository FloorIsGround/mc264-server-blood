#!/usr/bin/env python3
"""Compare every candidate and ordered piece of the selected scattered structure sets."""
from argparse import ArgumentParser
from pathlib import Path
import json
import os
import struct
import subprocess

from beichen import REPORT
from beichen_data import FULL
from beichen_scattered_data import SETS
from reference import BUNDLE_DIGEST, digest


SEEDS = (34,1,-903298721,481516234200017,0,-99991)


def layouts(text):
    data = {}
    group = None
    for line in text.splitlines():
        row = line.replace('minecraft:', '').split()
        if not row:
            continue
        if row[0]=='layout':
            _,seed,kind,gx,gz,x,z,name,bx,by,bz = row
            group = int(seed),kind,int(gx),int(gz)
            assert group not in data
            data[group] = [(int(x),int(z),name,int(bx),int(by),int(bz))]
        elif row[0]=='segment':
            assert group is not None and len(row)==13
            data[group].append((row[1], *map(int,row[2:])))
    return data


def compare(args):
    java = layouts(args.java.read_text())
    exe = args.exe.resolve(strict=True)
    runtime = args.runtime.resolve(strict=True)
    stamp = digest(exe)
    folder = args.output.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    radii = {group:(90 if group=='buried_treasures' else 9 if group=='end_cities' else 5) for group in args.groups}
    requests = folder/'layout.keys'
    requests.write_bytes(b''.join(struct.pack('>ii',SETS.index(group),rad) for group,rad in radii.items()))
    native = {}
    for seed in SEEDS:
        target = folder/f'{seed}.txt'
        subprocess.run(['nice','-n','18',exe,runtime,str(seed),requests,target,args.world,'scattered'],
                       check=True,cwd=folder,timeout=300,env=dict(os.environ,BLOOD_THREADS='1'))
        native.update(layouts(target.read_text()))
    assert digest(exe)==stamp
    results = dict(native=stamp,bundle=BUNDLE_DIGEST,groups={})
    ok = True
    for name,r in radii.items():
        select = lambda m:{k:v for k,v in m.items() if k[1]==name}
        left,right = select(java),select(native)
        assert left and {k[0] for k in left} <= set(SEEDS)
        changes = []
        for k in sorted(left.keys() | right.keys()):
            a,b = left.get(k,[]),right.get(k,[])
            if a==b:
                continue
            first = next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y), min(len(a),len(b)))
            changes.append(dict(key=k,first=first,java=a,blood=b))
        row = dict(candidates=len(SEEDS)*(2*r+1)**2,starts=len(left),native_starts=len(right),
                   missing=len(left.keys()-right.keys()),extra=len(right.keys()-left.keys()),
                   pieces=sum(len(v)-1 for v in left.values()),different=len(changes))
        results['groups'][name] = dict(**row,changes=changes)
        print(name,row,flush=True)
        ok &= not changes
    with (folder/'report.json').open('x') as out:
        json.dump(results,out,indent=1)
        out.write('\n')
    assert ok,'See the isolated layout report for first differences'


if __name__=='__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('java',type=Path,help='Output of tests/compat/check.sh --scattered')
    p.add_argument('output',type=Path)
    p.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    p.add_argument('--runtime',type=Path,default=FULL)
    p.add_argument('--world',choices=('overworld','the_nether','the_end'),default='overworld')
    p.add_argument('--groups',nargs='+',choices=SETS,default=SETS[:3])
    a = p.parse_args()
    if not __debug__ or len(set(a.groups))!=len(a.groups):
        p.error('Use assertions and distinct groups')
    if (a.world=='the_nether' and a.groups!=['ruined_portals'] or
            a.world=='the_end' and a.groups!=['end_cities'] or
            a.world=='overworld' and 'end_cities' in a.groups):
        p.error('Select the structure group for this dimension')
    compare(a)
