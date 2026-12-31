#!/usr/bin/env python3
"""Record pre-decoration cells and the order of observed feature writes in disposable worlds."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import array
import gzip
import json
import os
import struct
import subprocess
import sys
import zlib

from beichen import REPORT
from beichen_dimensions import Visitor, HOME, END, NETHER
from beichen_worldgen_audit import SITES
from reference import BUNDLE, BUNDLE_DIGEST, LOCAL, ROOT, digest, vanilla


PLACEMENT_KINDS = ('', 'BambooFeature', 'RandomSelectorFeature', 'TreeFeature', 'SimpleBlockFeature',
                   'SpeleothemClusterFeature', 'SpeleothemFeature', 'MultifaceGrowthFeature',
                   'SculkPatchFeature', 'VegetationPatchFeature', 'WaterloggedVegetationPatchFeature',
                   'BlockColumnFeature', 'SimpleRandomSelectorFeature', 'IcebergFeature', 'OreFeature', 'SequenceFeature',
                   'DeltaFeature', 'SteppedColumnClusterFeature', 'FallenTreeFeature')


def checked_libraries():
    """Use only the classes and dependencies from the operator's checked bundle."""
    if digest(BUNDLE) != BUNDLE_DIGEST:
        raise ValueError('Unexpected Java bundle')
    with ZipFile(BUNDLE) as source:
        for role in ['versions','libraries']:
            for line in source.read(f'META-INF/{role}.list').decode().splitlines():
                expected, _, name = line.split('\t')
                path = LOCAL / role / name
                if not path.is_file() or path.is_symlink() or digest(path) != expected:
                    raise ValueError(f'Unverified {role} entry')
                yield path


def diagnostic(directory, captures, overlay, placements=(), materials=False, history=False):
    classpath = os.pathsep.join(str(p) for p in [overlay, *checked_libraries()])
    src = ROOT/'tests/compat/GenerationTrace.java'
    subprocess.run(['nice','-n','16','javac','-J-XX:ActiveProcessorCount=2','-proc:none',
                    '-cp',classpath,'-d',overlay,src],check=True,timeout=90,cwd=overlay)
    manifest = overlay/'observer.mf'
    manifest.write_text('Premain-Class: GenerationTrace\n')
    observer = overlay/'observer.jar'
    subprocess.run(['jar','--create','--file',observer,'--manifest',manifest,
                    *[p.name for p in sorted(overlay.glob('*.class'))]],check=True,timeout=45,cwd=overlay)
    return [f'-javaagent:{observer}', f'-Dtrace.dir={directory}', f'-Dtrace.columns={",".join(sorted(captures))}',
            f'-Dtrace.placements={",".join(placements)}', f'-Dtrace.materials={str(materials).lower()}',
            f'-Dtrace.history={str(history).lower()}', '-cp',classpath,'net.minecraft.server.Main','nogui']


def key(dim, cx, cz):
    return f'{dim.split(":")[-1]}_{cx}_{cz}'


def terrain(path):
    col = array.array('H')
    col.frombytes(zlib.decompress(path.read_bytes()))
    if sys.byteorder == 'little':
        col.byteswap()
    assert len(col) in (98304,65536)
    return col


def events(path):
    raw = zlib.decompress(path.read_bytes())
    pos = 0

    def take(fmt):
        nonlocal pos
        values = struct.unpack_from('>'+fmt, raw, pos)
        pos += struct.calcsize('>'+fmt)
        return values

    order, = take('i')
    steps = []
    while pos < len(raw):
        op, = take('B')
        if op == 1:
            step, index = take('ii')
            steps.append(dict(step=step,index=index,name='',writes=[]))
        elif op == 2:
            size, = take('H')
            steps[-1]['name'] = raw[pos:pos+size].decode()
            pos += size
        elif op == 3:
            steps[-1]['draws'], = take('i')
        elif op == 4:
            steps[-1]['writes'].append(take('iiiH'))
        elif op == 5:
            values = take('iiiiHH')
            size, = take('H')
            label = raw[pos:pos+size].decode()
            pos += size
            steps[-1].setdefault('placements',[]).append((*values,label))
        elif op == 6:
            size, = take('H')
            name=raw[pos:pos+size].decode()
            pos+=size
            f=steps[-1]
            draw,x,y,z,_,_,typ=f['placements'][-1]
            assert typ=='TreeFeature'
            f.setdefault('trees',[]).append(dict(name=name,start=draw,xyz=(x,y,z),first=len(f['writes'])))
        elif op == 7:
            end,placed=take('i?')
            f=steps[-1]
            call=f['trees'][-1]
            assert 'end' not in call
            call.update(end=end,ok=placed,stop=len(f['writes']))
        else:
            raise ValueError(f'Unexpected trace opcode {op}')
    return order, steps


ACTOR_KINDS=('minecraft:shulker','minecraft:item_frame','minecraft:armor_stand','minecraft:elder_guardian',
             'minecraft:end_crystal','minecraft:chest_minecart')


def saved_features(folder, output, points):
    """Inspect the closed disposable save. Only retain generation metadata."""
    from anvil import read_entities, read_record
    stationary=set(ACTOR_KINDS)
    for dim,cx,cz in points:
        records=[]
        actors=[]
        region=folder/'dimensions'/'minecraft'/dim.split(':')[-1]/'region'
        for x in range(cx-3,cx+4):
            for z in range(cz-3,cz+4):
                for entity in read_entities(region.parent/'entities',x,z):
                    if entity['id'] in stationary:
                        actor=dict(kind=entity['id'],pos=entity.get('Pos',[]),face=entity.get('Facing'),
                                   item=entity.get('Item',{}).get('id'),persist=entity.get('PersistenceRequired'))
                        if entity['id']=='minecraft:end_crystal':
                            actor.update(rotation=entity.get('Rotation'),bottom=entity.get('ShowBottom'))
                        if entity['id']=='minecraft:chest_minecart':
                            actor.update(table=entity.get('LootTable'),seed=entity.get('LootTableSeed'))
                        actors.append(actor)
                record=read_record(region,x,z)
                if record is None:
                    continue
                for row in record.get('block_entities',[]):
                    if 'LootTable' not in row and row['id'] not in ('minecraft:beehive','minecraft:brushable_block'):
                        continue
                    records.append(dict(pos=[row[k] for k in 'xyz'], kind=row['id'],
                                        table=row.get('LootTable'),seed=row.get('LootTableSeed',0),
                                        bees=[b.get('ticks_in_hive',0) for b in row.get('bees',())]))
        with (output/(key(dim,cx,cz)+'.actors')).open('x') as f:
            json.dump(sorted(actors,key=lambda a:(a['kind'],a['pos'])),f,separators=(',',':'))
        path=output/(key(dim,cx,cz)+'.contents')
        with path.open('x') as f:
            json.dump(sorted(records,key=lambda r:r['pos']),f,separators=(',',':'))


def view_file(trace, dim, x, z):
    return trace/(key(dim,x,z)+'.view.gz')


def read_view(trace,dim,x,z):
    from beichen_reference import restore
    with gzip.open(view_file(trace,dim,x,z),'rt') as f:
        bundle, world, seed, names, site=json.load(f,object_hook=restore)
    assert bundle==BUNDLE_DIGEST and world==dim and tuple(site['center'])==(x,z)
    return seed,names,site


def capture(output, seed, points, placements=(), materials=False, views=False, settle_end=False, normal=False, history=False):
    output.mkdir(mode=0o700)
    captures = {key(dim,x+dx,z+dz) for dim,x,z in points
                for dx in range(-4,5) for dz in range(-4,5)}
    with TemporaryDirectory(dir=REPORT) as tmp:
        args = diagnostic(output, captures, Path(tmp), placements, materials, history)
        def saved(folder):
            saved_features(folder,output,points)
        with vanilla(seed=seed,distance=3,diagnostic=args,on_saved=saved) as (addr,console), closing(Visitor(addr,None)) as c:
            c.login()
            c.phase('spawn')
            if normal:
                # Only target previously ungenerated sites outside the spawn area.
                if any(dim == HOME and max(abs(x),abs(z)) < 24 for dim,x,z in points):
                    raise ValueError('Normal comparison needs a distant site')
                console('difficulty normal')
                c.phase('difficulty')
            for dim,x,z in points:
                if dim == c.world:
                    c.visit((END if dim != END else HOME, 100,154,0),console)
                site=c.visit((dim,x*16+8,154,z*16+8),console)
                if views:
                    from beichen_reference import portable
                    def save_view(dest, snapshot):
                        value=(BUNDLE_DIGEST,dim,seed,c.tables['minecraft:worldgen/biome'],snapshot)
                        with gzip.open(dest,'xt',compresslevel=2) as f:
                            json.dump(portable(value),f,separators=(',',':'))
                    dest=view_file(output,dim,x,z)
                    if settle_end and dim==END and (x,z)==(0,0):
                        # The exit fountain can arrive as a later block update
                        # while the fight loads the central island. Preserve
                        # that arrival and re-enter for the full chunk packets.
                        from time import monotonic
                        save_view(dest.with_suffix('.arrival.gz'),site)
                        seen=0
                        start=monotonic()
                        while seen<4:
                            seen+=c.observe()==116
                            if monotonic()-start>35:
                                raise TimeoutError('Missing End time updates')
                        c.visit((HOME,8,154,8),console)
                        site=c.visit((END,8,154,8),console)
                    save_view(dest,site)
        for dim,x,z in points:
            base = key(dim,x,z)
            first = terrain(output/(base+'.terrain'))
            seq, steps = events(output/(base+'.events'))
            if materials:
                raw = zlib.decompress((output/(base+'.materials')).read_bytes())
                assert len(raw)==28*256+2*len(first), (len(raw),len(first))
            print(base,'cells',len(first),'order',seq,'features',len(steps),
                  'writes',sum(len(s['writes']) for s in steps),flush=True)
        with (output/'index.json').open('x') as f:
            json.dump(dict(seed=seed,bundle=BUNDLE_DIGEST,points=points,actor_kinds=ACTOR_KINDS,settled_end=settle_end,normal=normal,history=history),f,indent=2)


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--seed',type=int,default=34)
    p.add_argument('--site',action='append',choices=list(SITES))
    p.add_argument('--views',action='store_true',help='Also save the original client chunk packets by site')
    p.add_argument('--settle-end',action='store_true',help='Preserve arrival and request fresh island packets after the fight starts')
    p.add_argument('--history',action='store_true',help='Also observe earlier decoration owners around login and travel')
    p.add_argument('--normal',action='store_true',help='Set normal difficulty before generating distant targets')
    p.add_argument('--materials',action='store_true',help='Record the noise column, carving mask and surface parameters')
    p.add_argument('--placements',nargs='+',default=[],help='Record configured feature origins and random offsets by placed feature ID')
    p.add_argument('--end',type=int,nargs=2,action='append',metavar=('CX','CZ'))
    p.add_argument('--nether',type=int,nargs=2,action='append',metavar=('CX','CZ'))
    p.add_argument('--overworld',type=int,nargs=2,action='append',metavar=('CX','CZ'))
    a=p.parse_args()
    points=[(NETHER,*pos) for pos in (a.nether or [])]+[(HOME,*SITES[label]) for label in (a.site or [])]
    points+=[(HOME,*pos) for pos in (a.overworld or [])]+[(END,*pos) for pos in (a.end or [])]
    if not __debug__ or not points or len(points)>18 or a.output.exists():
        p.error('Use assertions, a new private output path and 1 through 18 locations')
    if a.settle_end and (not a.views or (END,0,0) not in points):
        p.error('--settle-end needs --views and --end 0 0')
    capture(a.output.resolve(),a.seed,points,a.placements,a.materials,a.views,a.settle_end,a.normal,a.history)
