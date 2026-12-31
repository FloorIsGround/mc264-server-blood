#!/usr/bin/env python3
"""Compare independent terrain and a fixed decoration order. Never feed Java cells to Blood."""
from argparse import ArgumentParser
from array import array
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
import json
import os
import re
import struct
import subprocess
import sys

from beichen import REPORT
from beichen_data import FULL
from beichen_dimension_columns import block_names
from beichen_generation_trace import PLACEMENT_KINDS, events, key, terrain
from beichen_worldgen_audit import SITES
from reference import BUNDLE_DIGEST, digest


def read_native(data, positions, cells, placements=None, markers=None):
    def read():
        col = array('H')
        col.fromfile(data, cells)
        if sys.byteorder == 'little':
            col.byteswap()
        return col
    bare = {p: read() for p in positions}
    features = {}
    for p in positions:
        n, = struct.unpack('>I', data.read(4))
        trace = n >> 31
        inventory = n & 0x40000000
        n &= 0x3fffffff
        assert n <= 2048
        features[p] = {(s,i):(draws,writes) for s,i,draws,writes in struct.iter_unpack('>IIII', data.read(16*n))}
        assert len(features[p]) == n
        if trace:
            size, = struct.unpack('>I', data.read(4))
            assert size <= 1<<26 and size % 26 == 0
            raw = data.read(size)
            assert len(raw) == size
            if placements is not None:
                for s,i,draw,x,y,z,here,below,tag in struct.iter_unpack('>HHiiiiHHH',raw):
                    placements[p,s,i].append((draw,x,y,z,here,below,PLACEMENT_KINDS[tag]))
        if inventory:
            size, = struct.unpack('>I', data.read(4))
            assert size<=1<<24
            raw = data.read(size)
            assert len(raw)==size
            if markers is not None:
                markers.extend(raw.decode().splitlines())
    finish = {p: read() for p in positions}
    assert not data.read()
    return bare, features, finish


def contents(path, rows, columns, low, interior, before=None):
    if before is None and not path.is_file():
        return {}
    saved = {}
    residents = {}
    for record in json.loads(path.read_text()) if before is None else before:
        pos = tuple(record['pos'])
        if record['table']:
            saved[pos] = record['table'],record['seed']
        if record['bees']:
            residents[pos] = len(record['bees'])
    seals = {}
    overwritten = []
    names = block_names()
    nests = {}
    crystals = []
    carts = []
    for line in rows:
        x,y,z,state,seed,text = line.split(' ',5)
        pos = x,y,z = int(x),int(y),int(z)
        p = x>>4,z>>4
        if p not in interior:
            continue
        index = (y-low)*256+(z&15)*16+(x&15)
        surviving = columns[p][index]
        if state!='-' and int(state)!=surviving:
            continue
        # A simple dungeon/bridge chest has no exact facing constraint.
        # The live server still requires a chest at this location after
        # ALL decorators finish. Check the native column only and report
        # the discarded marker so an overwrite is visible in the audit.
        if state=='-' and text in ('minecraft:chests/simple_dungeon','minecraft:chests/nether_bridge'):
            if names(surviving)!='chest':
                overwritten.append((pos,text,int(seed),names(surviving)))
                continue
        if text=='crystal':
            yaw,=struct.unpack('>f',struct.pack('>I',int(seed)))
            crystals.append((x+0.5,y,z+0.5,yaw))
            continue
        if text=='cart':
            carts.append((x+0.5,y+0.5,z+0.5,int(seed)))
            continue
        if text=='bees':
            nests[pos] = int(seed)
            continue
        if text.startswith('{'):
            t = re.search(r'"LootTable":"([^"]+)"',text)
            if t is None:
                continue
            text = t[1]
        seals[pos] = text,int(seed)
    mismatches = [(p,saved.get(p),seals.get(p)) for p in sorted(seals.keys()|saved.keys())
                  if saved.get(p)!=seals.get(p)]
    entities = {}
    actors_path = path.with_suffix('.actors')
    if before is None and actors_path.is_file():
        actors = json.loads(actors_path.read_bytes())
        tracked = json.loads((path.parent/'index.json').read_bytes()).get('actor_kinds',[])
        for kind, observed in [('end_crystal',crystals), ('chest_minecart',carts)]:
            label='minecraft:'+kind
            entries=[r for r in actors if r['kind']==label]
            if label not in tracked and not entries:
                continue
            target=[]
            for r in entries:
                if kind=='end_crystal':
                    assert r['bottom'] and r['rotation'][1]==0
                    target.append((*r['pos'],r['rotation'][0]))
                else:
                    assert r['table']=='minecraft:chests/abandoned_mineshaft'
                    target.append((*r['pos'],r['seed']))
            entities[kind]=dict(java=len(target),native=len(observed),
                                missing=sorted((Counter(target)-Counter(observed)).elements()),
                                extra=sorted((Counter(observed)-Counter(target)).elements()))
    return dict(entities=entities,overwritten=overwritten,java=len(saved),native=len(seals),matched=sum(seals.get(p)==v for p,v in saved.items()),
                tables=Counter(t for t,_ in saved.values()),differences=mismatches,
                nests=len(residents),nest_mismatches=[(p,residents.get(p),nests.get(p))
                for p in sorted(nests.keys()|residents.keys()) if residents.get(p)!=nests.get(p)])


def inventory_at(trace, label, markers, final, low, interior):
    def path(p, suffix):
        dimension, _, _ = label.rsplit('_', 2)
        return trace / f'{dimension}_{p[0]}_{p[1]}.{suffix}'
    inventory=contents(trace/(label+'.contents'),markers,final,low,interior)
    # Block entities are observed again at generation completion. Never
    # substitute a saved inventory if a pre-tick capture is incomplete.
    initial_records=[]
    observed=0
    for p in interior:
        file=path(p,'initial')
        if not file.is_file():
            continue
        observed+=1
        for line in file.read_text().splitlines():
            wx,y,wz,seed,bees,table=line.split()
            pos=(int(wx),int(y),int(wz))
            assert (pos[0]>>4,pos[2]>>4)==p and 0<=int(bees)<=3
            initial_records.append(dict(pos=pos,seed=int(seed),bees=[0]*int(bees),
                                        table=None if table=='-' else table))
    if observed:
        if observed!=len(interior):
            raise ValueError('Incomplete pre-tick inventory capture')
        inventory['initial']=contents(trace/(label+'.contents'),markers,final,low,interior,initial_records)
    return inventory


def earlier_columns(trace,dimension,area,points,history=False):
    """Include previous visits which could change a decorator's 3 by 3 neighborhood."""
    import zlib
    available={(x+i,z+j) for dim,x,z in points if dim==dimension
               for i in range(-4,5) for j in range(-4,5)}
    if history:
        # A login view can affect a target several chunks away, even when
        # the player never visits that view again. Retain only earlier
        # writers that could reach this target through overlapping regions.
        prefix=dimension.split(':')[-1]+'_'
        available.update(tuple(map(int,p.stem[len(prefix):].split('_')))
                         for p in trace.glob(prefix+'*.events'))
    # Read just the ticket. Measurement still uses independently generated cells.
    @cache
    def ticket(p):
        with (trace/(key(dimension,*p)+'.events')).open('rb') as stream:
            reader=zlib.decompressobj()
            prefix=bytearray()
            while len(prefix)<4:
                block=stream.read(1024)
                if not block:
                    raise ValueError(f'Missing event header for {p}')
                prefix.extend(reader.decompress(block,4-len(prefix)))
            return struct.unpack('>i',prefix)[0]
    found=set(area)
    pending=list(area)
    while pending:
        x,z=pending.pop()
        for i in range(-2,3):
            for j in range(-2,3):
                q=x+i,z+j
                if q not in found and q in available and ticket(q)<ticket((x,z)):
                    found.add(q)
                    pending.append(q)
    return found


def compare(exe, runtime, trace, region, out, window_only=False, stored=False):
    meta = json.loads((trace/'index.json').read_text())
    assert meta['bundle'] == BUNDLE_DIGEST
    dimension, x, z = region
    assert list(region) in meta['points']
    label = key(*region)
    def path(p, suffix):
        return trace / (key(dimension,*p)+'.'+suffix)
    window = {(x+i,z+j) for i in range(-4,5) for j in range(-4,5)}
    area = window if window_only else earlier_columns(trace,dimension,window,meta['points'],meta.get('history',False))
    if len(area)>512:
        raise ValueError('Record fewer connected views so their shared history fits in 512 columns')
    java = {p:events(path(p,'events')) for p in area}
    order = sorted(area,key=lambda p:java[p][0])
    assert len({java[p][0] for p in order}) == len(order)
    coords = out/(label+'.keys')
    # References can survive a previous partial save. For this optional
    # control consider the two shells beyond completed feature coverage.
    # Full status reaches four chunks here. Features require one further
    # ring of dependencies and references require three (779 ChunkPyramid).
    prior=[(u,v) for d,u,v in meta['points'][:meta['points'].index(list(region))] if d==dimension]
    def partial(p):
        distance=min((max(abs(p[0]-u),abs(p[1]-v)) for u,v in prior),default=99)
        return 5<distance<=7
    restored={p for p in order if partial(p)} if stored else set()
    if stored:
        coords.write_bytes(b''.join(struct.pack('>iiB',*p,int(p in restored)) for p in order))
    else:
        coords.write_bytes(b''.join(struct.pack('>ii',*p) for p in order))
    output = out/(label+'.raw')
    if stored and meta.get('normal'):
        raise ValueError('The stored-reference control requires a Peaceful trace')
    mode = 'stages-stored' if stored else ('stages-normal' if meta.get('normal') else 'stages')
    stamp = digest(exe)
    subprocess.run(['nice','-n','14',exe,runtime,str(meta['seed']),coords,output,
                    dimension.split(':')[-1],mode],check=True,
                   env=dict(os.environ,BLOOD_THREADS='1'),timeout=300)
    assert stamp == digest(exe)
    low = -64 if dimension == 'minecraft:overworld' else 0
    cells = 98304 if low else 65536
    sites = defaultdict(list)
    markers = []
    with output.open('rb') as f:
        initial, steps, final = read_native(f,order,cells,sites,markers)
    jcolumns = {p:terrain(path(p,'terrain')) for p in order}
    changes = Counter()
    ground_errors = Counter()
    end_errors = Counter()
    causes = Counter()
    rng = defaultdict(Counter)
    first_site_difference = defaultdict(list)
    pairs = defaultdict(list)
    shape = Counter()
    deviations = Counter()
    owner = {}
    name = cache(block_names())
    first = []
    interior = {p for p in area if max(abs(p[0]-x),abs(p[1]-z)) <= 3}
    for p in order:
        if p not in window:
            continue
        a = jcolumns[p]
        b = initial[p]
        ground_errors[p] = 0
        if a == b:
            continue
        for i,(j,n) in enumerate(zip(a,b,strict=True)):
            if j == n:
                continue
            ground_errors[p]+=1
            changes[name(j),name(n)]+=1
            if len(first)<12:
                first.append((p[0]*16+(i&15),low+i//256,p[1]*16+((i>>4)&15),j,n))

    for p in order:
        current = {}
        for f in java[p][1]:
            addr=f['step'],f['index']
            feature=f['name'].removeprefix('minecraft:') or f'structure.{addr[0]}.{addr[1]}'
            altered=0
            for bx,by,bz,state in f['writes']:
                dst=bx>>4,bz>>4
                if dst not in area:
                    continue
                idx=((by-low)<<8)+((bz&15)<<4)+(bx&15)
                col=jcolumns[dst]
                if col[idx]!=state:
                    col[idx]=state
                    altered+=1
                    owner[dst,idx]=feature
            if p not in interior:
                continue
            if not f['name']:
                # Structure and feature indices share a seed space but
                # represent distinct runs. Expose only traced structures.
                addr=(128+addr[0],addr[1])
                if addr not in steps[p]:
                    continue
            current[addr]=feature
            tracked=rng[feature]
            tracked['visits']+=1
            expected=f['draws'],altered
            native=steps[p].get(addr)
            if 'placements' in f and sites:
                ja = f['placements']
                na = sites[p,*addr]
                i = next((k for k,(j,n) in enumerate(zip(ja,na)) if j!=n),min(len(ja),len(na)))
                if i!=len(ja) or i!=len(na):
                    first_site_difference[feature].append([*p,i,ja[max(i-1,0):i+2],na[max(i-1,0):i+2]])
            if native is None:
                tracked['missing']+=1
            else:
                tracked['draw_matches']+=native[0]==expected[0]
                tracked['writes_match']+=native[1]==expected[1]
                tracked['java_writes']+=expected[1]
                tracked['native_writes']+=native[1]
                tracked['draw_error']+=abs(native[0]-expected[0])
                tracked['write_error']+=abs(native[1]-expected[1])
            if native!=expected:
                pairs[feature].append([*p,*addr,*expected,*(native or (-1,-1))])
        if p in interior:
            for addr in steps[p].keys()-current.keys():
                deviations['%d.%d'%addr]+=1
    replay = Counter()
    for p in sorted(interior):
        a,b=jcolumns[p],final[p]
        path_final = path(p,'complete')
        if path_final.is_file():
            saved = terrain(path_final)
            replay['sampled'] += 1
            replay['mismatch'] += sum(x != y for x,y in zip(a,saved,strict=True))
            a = saved
        end_errors[p]=0
        if a!=b:
            for i,(j,n) in enumerate(zip(a,b,strict=True)):
                if j==n:continue
                end_errors[p]+=1
                shape[name(j),name(n)]+=1
                causes[owner.get((p,i),'initial or native addition')]+=1
    def pairs_list(table):
        return [[*k,n]for k,n in table.most_common()]
    counts = dict(bare=ground_errors.total(),exact_terrain=81-sum(x>0 for x in ground_errors.values()),
                  ordered=end_errors.total(),exact_final=49-sum(x>0 for x in end_errors.values()),
                  prior_owners=len(area)-len(window))
    inventory=inventory_at(trace,label,markers,final,low,interior)
    report=dict(**counts,stored_references=stored,restored_count=len(restored),contents=inventory,replay=replay,bundle=BUNDLE_DIGEST,binary=stamp,region=region,seed=meta['seed'],
                order=order,terrain_pairs=pairs_list(changes),terrain_examples=first,
                terrain_chunks=pairs_list(ground_errors),final_pairs=pairs_list(shape),
                causes=causes.most_common(),final_chunks=pairs_list(end_errors),extra_features=deviations,
                features=rng,discrepancies=pairs,first_sites=first_site_difference)
    (out/(label+'.json')).write_text(json.dumps(report,separators=(',',':'))+'\n')
    print(label, counts,report['terrain_pairs'][:2],report['final_pairs'][:2],flush=True)
    return report


if __name__ == '__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('trace',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--runtime',type=Path,default=FULL)
    p.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    p.add_argument('--sites',nargs='+',choices=list(SITES))
    p.add_argument('--window-only',action='store_true',help='Ignore earlier visits outside the nine by nine square')
    p.add_argument('--stored-references', action='store_true',
                   help='Control for mineshaft references in the outer two rings of earlier visits')
    a=p.parse_args()
    if not __debug__:
        p.error('Run with assertions')
    a.output.mkdir(parents=True,exist_ok=True)
    points=json.loads((a.trace/'index.json').read_text())['points']
    if a.sites:
        points=[('minecraft:overworld',*SITES[k]) for k in a.sites]
    for site in points:
        compare(a.exe.resolve(strict=True),a.runtime.resolve(strict=True),a.trace,site,a.output,a.window_only,a.stored_references)
