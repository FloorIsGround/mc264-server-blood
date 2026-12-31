#!/usr/bin/env python3
"""Export a private, self-contained Java/Blood chunk inspector from real client packets."""
from argparse import ArgumentParser
from array import array
from base64 import b64encode
from bisect import bisect_right
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import zlib

from anvil import _registries
from beichen import REPORT
from beichen_columns import registry_map, sample
from beichen_data import FULL
from beichen_dimensions import decode
from beichen_reference import read_capture
from beichen_worldgen_audit import SITES, TAG
from reference import digest


def u16(values):
    a = array("H", values)
    if sys.byteorder != "little":
        a.byteswap()
    return a.tobytes()


def site(label, controls, exe, runtime, blocks, biomes, stateless):
    original = controls[0]['sites'][label]['packets']
    left, top = map(min, zip(*original))
    coords = [(x,z) for z in range(top,top+7) for x in range(left,left+7)]
    assert set(coords) == original.keys()
    dim = {'nether':'the_nether', 'end':'the_end'}.get(label, 'overworld')
    count = 24 if dim == 'overworld' else 16
    with TemporaryDirectory(dir=REPORT) as tmp:
        packets = sample(exe, coords, Path(tmp), 'view', seed=34, world=dim, runtime=runtime,
                         center=None if stateless else controls[0]['sites'][label]['center'])
    internal = {v:k for k,v in _registries()[1].items()}
    translator = {i: biomes.index(internal[n]) for i,n in registry_map().items()}
    java_map = [{k:biomes.index(v) for k,v in enumerate(j['names'])} for j in controls]
    counts = Counter()
    layers = Counter()
    chunks = []
    raw = bytearray()
    for key in coords:
        variants = [decode(j['sites'][label]['packets'][key], table, count)
                    for j,table in zip(controls,java_map,strict=True)]
        a, aj, _ = variants[0]
        b, bj, _ = decode(packets[key], translator, count)
        assert len(a)==len(b)==len(aj)==len(bj)==count*4096
        counts['biomes'] += sum(x!=y for x,y in zip(aj,bj,strict=True)) if aj!=bj else 0
        mask = bytearray(len(a))
        for other, _, _ in variants[1:]:
            if a == other:
                continue
            for i,(j,v) in enumerate(zip(a,other,strict=True)):
                if j!=v:
                    mask[i] = 1
        counts['variant'] += sum(mask)
        changed = 0
        if a!=b:
            for i,(j,n) in enumerate(zip(a,b,strict=True)):
                if j!=n:
                    changed += 1
                    layers[i//256] += 1
                    if not mask[i]:
                        counts['stable'] += 1
                    if all(n!=v[0][i] for v in variants[1:]):
                        counts['unseen'] += 1
                        mask[i] |= 2
        chunks.append(changed)
        raw.extend(u16(a))
        raw.extend(u16(b))
        raw.extend(mask)
        raw.extend(bytes(aj))
        raw.extend(bytes(bj))
        blocks.update(a)
        blocks.update(b)
    assert len(raw)==7*count*4096*49
    print(label, sum(chunks),'different,',counts['unseen'],'outside',len(controls),'Java runs',flush=True)
    return dict(name=label.replace('_',' ').title(), x=left*16,z=top*16,h=count*16,
                low=-64 if count==24 else 0, changes=sum(chunks), stable=counts['stable'],
                varied=counts['variant'], unseen=counts['unseen'], habitats=counts['biomes'],
                layers=[layers[i] for i in range(count*16)], chunks=chunks,
                data=b64encode(zlib.compress(raw,4)).decode())


def export(args):
    labels = ('','-same','-back',*(f'-repeat-{i}' for i in range(1,6)))
    controls = [read_capture(TAG+s) for s in labels[:args.runs]]
    assert all(j['seed']==34 for j in controls)
    exe = args.exe.resolve(strict=True)
    stamp = digest(exe)
    base, names = _registries()
    biomes = sorted(names)
    keys = sorted((v[0],k) for k,v in base.items())
    starts = [k for k,_ in keys]
    states = set()
    views = [site(label,controls,exe,args.runtime.resolve(strict=True),states,biomes,args.stateless)
             for label in args.sites]
    assert digest(exe)==stamp
    table = {}
    for state in sorted(states):
        first,name = keys[bisect_right(starts,state)-1]
        props = ', '.join(f'{k}={values[((state-first)//step)%len(values)]}'
                          for k,(step,values) in base[name][2].items())
        table[state] = [name.removeprefix('minecraft:'), props]
    icon = (Path(__file__).resolve().parents[1]/'assets/server-icon.png').read_bytes()
    data = dict(areas=views, build=stamp, states=table, stateless=args.stateless,
                runs=len(controls), icon='data:image/png;base64,'+b64encode(icon).decode(),
                biomes=[b.removeprefix('minecraft:') for b in biomes])
    shell = Path(__file__).with_name('compat').joinpath('inspect.html').read_text()
    marker = '/* PRIVATE_CAPTURE */null'
    assert shell.count(marker)==1
    value = json.dumps(data,separators=(',',':')).replace('<', r'\u003c')
    with args.output.open('x') as out:
        out.write(shell.replace(marker,value))
    print(args.output, args.output.stat().st_size,'bytes')


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    parser.add_argument('--runtime',type=Path,default=FULL)
    parser.add_argument('--sites',nargs='+',choices=[*SITES,'nether','end'],default=[*SITES,'nether','end'])
    parser.add_argument('--runs',type=int,choices=range(3,9),default=3,
                        help='Include up to five further independent reference recordings')
    parser.add_argument('--stateless', action='store_true')
    parser.add_argument('output',type=Path)
    options = parser.parse_args()
    if not __debug__ or options.output.exists() or options.output.suffix!='.html':
        parser.error('Enable assertions and pick a new .html output')
    export(options)
