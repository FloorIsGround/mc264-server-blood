#!/usr/bin/env python3
"""Compare server-style chunk delivery with direct decoration at the same admission order."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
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
from beichen_dimension_columns import block_names
from beichen_dimensions import HOME, decode
from beichen_stage_diff import read_native
from beichen_streamed import route
from reference import BUNDLE_DIGEST, digest


def admission(positions):
    # Each admitted column needs the overlapping 3x3 decorators, in X then Z order.
    owners = dict.fromkeys((x+dx,z+dz) for x,z in positions for dx,dz in product(range(-1,2),repeat=2))
    return list(owners)


def compare(exe, runtime, seed, point, mapping, order="pool", verify_stream=False):
    dim,cx,cz = point
    keys = route(cx,cz)
    world = dim.split(':')[-1]
    layers = 24 if dim==HOME else 16
    low = -64 if dim==HOME else 0
    with TemporaryDirectory(dir=REPORT) as tmp:
        folder = Path(tmp)
        received = sample(exe,keys,folder,'game',seed=seed,world=world,runtime=runtime,
                          center=(cx,cz),order=order)
        if order == 'pool':
            assert list(received)==keys
        # Replay the actual order exposed by the four-worker sampler on
        # one thread. Only the explicit owner order crosses the boundary.
        positions = admission(received)
        assert len(received)==49 and len(positions)==81
        if verify_stream:
            # Both sides must finish blocks, biomes and light. The raw
            # stage report below intentionally precedes postprocessing.
            request, output = folder/'serial.keys', folder/'serial.bin'
            request.write_bytes(b''.join(struct.pack('>ii',*p) for p in received))
            subprocess.run(['nice','-n','18',exe,runtime,str(seed),request,output,world,'stream'],
                           check=True,env=dict(os.environ,BLOOD_THREADS='1'),timeout=240,cwd=folder)
            with output.open('rb') as f:
                for p, packet in received.items():
                    assert f.read(4)==struct.pack('>I',len(packet)), (world,p,'size')
                    assert f.read(len(packet))==packet, (world,p,'payload')
                assert not f.read(1)
        index = folder/'owners.keys'
        raw = folder/'volume.raw'
        index.write_bytes(b''.join(struct.pack('>ii',*p) for p in positions))
        subprocess.run(['nice','-n','17',exe,runtime,str(seed),index,raw,world,'stages'],
                       check=True,env=dict(os.environ,BLOOD_THREADS='1'),timeout=240,cwd=folder)
        with raw.open('rb') as f:
            _, _, expected = read_native(f,positions,4096*layers)
    name = block_names()
    altered = Counter()
    examples = []
    affected = 0
    for (x,z),payload in received.items():
        actual = decode(payload,mapping,layers)[0]
        prior = expected[x,z]
        assert len(prior)==len(actual)
        touched = False
        for i,(a,b) in enumerate(zip(prior,actual,strict=True)):
            if a==b:
                continue
            altered[name(a),name(b)]+=1
            if not touched and len(examples)<8:
                examples.append([16*x+(i&15),low+(i>>8),16*z+((i>>4)&15),a,b])
            touched=True
        affected+=touched
    return dict(point=point,cells=4096*layers*len(keys),exact_chunks=len(keys)-affected,
                changed=sum(altered.values()),pairs=altered.most_common(16),examples=examples)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--exe',type=Path,required=True)
    p.add_argument('--runtime',type=Path,default=FULL)
    p.add_argument('--survey',type=Path,nargs='+',required=True)
    p.add_argument('--sites',nargs='+')
    p.add_argument('--order',choices=('pool','wave','jump'),default='pool')
    p.add_argument('--check',action='store_true',help='Require no differences before and after postprocessing')
    p.add_argument('--verify-stream',action='store_true',help='Require identical serial and parallel finished packets')
    args = p.parse_args()
    if not __debug__ or args.output.exists():
        p.error('Enable assertions and choose a new report')
    binary = args.exe.resolve(strict=True)
    runtime = args.runtime.resolve(strict=True)
    stamp = digest(binary)
    by_id = {value:name for name,value in _registries()[1].items()}
    mapping = {i:by_id[k] for i,k in registry_map().items()}
    results = {}
    for survey in args.survey:
        reference = json.loads((survey/'summary.json').read_bytes())
        assert reference['bundle']==BUNDLE_DIGEST
        seed = reference['seed']
        assert seed not in results
        results[seed] = {}
        for name in args.sites or reference['sites']:
            point = reference['sites'][name]['point']
            data = compare(binary,runtime,seed,point,mapping,args.order,args.verify_stream)
            print(seed,name,data['changed'],data['pairs'][:3],flush=True)
            results[seed][name]=data
    assert stamp==digest(binary)
    flat = [item for group in results.values() for item in group.values()]
    totals = {field:sum(r[field] for r in flat) for field in ('cells','exact_chunks','changed')}
    with args.output.open('x') as f:
        json.dump(dict(binary=stamp,order=args.order,verified_stream=args.verify_stream,results=results,totals=totals),f,indent=2)
        f.write('\n')
    print('Total',totals)
    if args.check:
        assert totals['changed']==0


if __name__=='__main__':
    main()
