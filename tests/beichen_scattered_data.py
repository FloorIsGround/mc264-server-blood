#!/usr/bin/env python3
"""Prepare the local 779 non-jigsaw structure index. No seeds or generated chunks are inputs."""
from collections import Counter
from functools import cache
import gzip
import json

from anvil import _EntityNBT
from beichen_village_data import _resident
from beichen_bastion_data import final_state, local_id, require, rotated


TEMPLATES = dict(shipwreck=20, underwater_ruin=48, ruined_portal=13, igloo=3,
                 fossil=16, desert_well=2, end_city=20, woodland_mansion=73, spring=10)
SETS = ('shipwrecks','ocean_ruins','buried_treasures','ruined_portals','igloos',
        'swamp_huts','desert_pyramids','jungle_temples','ocean_monuments','woodland_mansions','end_cities')


def rail_shape(shape,flip,turns):
    """Reflect the two endpoints first and then rotate them with the template."""
    directions=('north','east','south','west')
    def transform(d):
        i=directions.index(d)
        if (flip==1 and i%2==0) or (flip==2 and i%2==1):
            i+=2
        return directions[(i+turns)%4]
    if shape.startswith('ascending_'):
        return 'ascending_'+transform(shape[10:])
    a,b=map(transform,shape.split('_'))
    if {a,b}=={'east','west'}:
        return 'east_west'
    if {a,b}=={'north','south'}:
        return 'north_south'
    return (a+'_'+b) if a in ('north','south') else (b+'_'+a)


def mirror(properties, flip):
    if not flip:
        return properties
    a,b = ('north','south') if flip == 1 else ('west','east')
    def swap(k):
        return b if k == a else a if k == b else k
    result = {swap(k):swap(v) if k == 'facing' else v for k,v in properties.items()}
    if 'rotation' in result:
        result['rotation'] = str(((8 if flip==1 else 0)-int(result['rotation'])) % 16)
    if 'hinge' in result:
        result['hinge'] = 'left' if result['hinge']=='right' else 'right'
    if result.get('shape','').endswith(('_left','_right')):
        part,side = result['shape'].split('_')
        result['shape'] = part+('_left' if side=='right' else '_right')
    return result


def selections(names):
    def choose(family, stems):
        return [names.index(family+'/'+s) for s in stems]
    # The generator samples a list in registry order, not by filename.
    intact = ['with_mast',*(a+'_'+b for a in ('upsidedown','sideways','rightsideup')
                            for b in ('full','fronthalf','backhalf'))]
    ships = intact + [p+'_degraded' for p in intact]
    beached = [p for p in ships if not p.startswith('upsidedown') and
               not (p.startswith('sideways') and p.endswith('degraded'))]
    choices = [choose('shipwreck',ships),choose('shipwreck',beached)]
    for style in ('warm','brick','cracked','mossy'):
        for big in (False,True):
            ids = range(1,9) if not big else (range(4,8) if style=='warm' else (1,2,3,8))
            choices.append(choose('underwater_ruin',[
                ('big_' if big else '')+style+'_'+str(i) for i in ids]))
    for pattern,n in (('portal_',10),('giant_portal_',3)):
        choices.append(choose('ruined_portal',[pattern+str(i+1) for i in range(n)]))
    return choices


def build_index(folder):
    base = folder/'worldgen'
    def read(path):
        require(path.is_file() and not path.is_symlink(),'Missing structure registry')
        return json.loads(path.read_bytes())

    def biomes(name, depth=0):
        require(depth<16,'Excessive biome tag depth')
        if not name.startswith('#'):
            return [name]
        entries = read(folder/'tags/worldgen/biome'/(local_id(name[1:])+'.json'))['values']
        return [k for entry in entries for k in biomes(entry, depth+1)]

    variants = []
    for group in SETS:
        data = read(base/'structure_set'/(group+'.json'))
        for entry in data['structures']:
            require(entry['weight']==1,'Nonuniform structure set')
            name = entry['structure']
            definition = read(base/'structure'/(local_id(name)+'.json'))
            variants.append(dict(group='minecraft:'+group,id=name,biomes=biomes(definition['biomes'])))
    table,shapes,labels,residents = [],[],[''],[]

    @cache
    def oriented(name,fields):
        props = dict(fields)
        values = []
        for flip in range(3):
            reflected = mirror(props,flip)
            for wet in (False,True):
                state = dict(reflected)
                if wet and 'waterlogged' in state and state.get('type')!='double':
                    state['waterlogged']='true'
                for n in range(4):
                    if name=='minecraft:rail' or name.endswith('_rail'):
                        state['shape']=rail_shape(props['shape'],flip,n)
                    values.append(rotated(name,state,n))
        require(all(0 <= x < 65536 for x in values),'Unavailable template state')
        table.append(values)
        return len(table)-1

    counts = Counter()
    for family in TEMPLATES:
        for path in sorted((folder/'structure'/family).rglob('*.nbt')):
            require(not path.is_symlink(),'Invalid template path')
            with gzip.open(path,'rb') as f:
                obj = _EntityNBT(f.read((16<<20)+1)).root()
            name = path.relative_to(folder/'structure').with_suffix('').as_posix()
            size = obj['size']
            require(len(size)==3 and all(1<=s<=64 for s in size),'Invalid template dimensions')
            palettes = obj.get('palettes') or [obj['palette']]
            require(len(palettes) in (1,8) and len({len(p) for p in palettes})==1,'Incompatible palettes')
            ids = [[oriented(v['id'],tuple(sorted(v.get('properties',{}).items()))) for v in pal] for pal in palettes]
            mobs = []
            if family == 'igloo':
                for j,entity in enumerate(obj.get('entities',[])):
                    profile = _resident(entity,len(shapes),j)
                    require(profile['kind'] in ('minecraft:villager','minecraft:zombie_villager'),'Unexpected resident')
                    residents.append(profile)
                    if profile['kind'] not in labels:
                        labels.append(profile['kind'])
                    mobs.extend([*entity['blockPos'],labels.index(profile['kind'])])
            runs = []
            last = None
            for b in sorted(obj['blocks'],key=lambda b:('nbt' in b,b['pos'][1],b['pos'][0],b['pos'][2])):
                x,y,z = b['pos']
                require(all(0<=v<s for v,s in zip(b['pos'],size)),'Invalid template coordinate')
                state = b['state']
                item = palettes[0][state]
                tag = b.get('nbt',{})
                role = tag.get('metadata','') or tag.get('LootTable','')
                if family=='igloo' and tag.get('id') in ('minecraft:brewing_stand','minecraft:furnace','minecraft:sign'):
                    props = {k:tag[k] for k in ('id','front_text','back_text','Items','Fuel','BrewTime') if k in tag}
                    for stack in props.get('Items',()):
                        require(stack['id']=='minecraft:splash_potion' and stack['count']==1
                                and set(stack['components'])=={'minecraft:potion_contents'},'Unexpected brewing items')
                    role = json.dumps(props,sort_keys=True,separators=(',',':'),ensure_ascii=True)
                    require(len(role)<4096,'Oversized igloo payload')
                if family in ('woodland_mansion','end_city'):
                    if tag.get('id')=='minecraft:mob_spawner':
                        require(tag['SpawnData']['entity']=={'id':'minecraft:spider'},'Unknown hidden spawner')
                        role = 'minecraft:spider'
                    if tag.get('patterns') or tag.get('Items'):
                        require(tag['id'] in ('minecraft:banner','minecraft:chest','minecraft:trapped_chest',
                                              'minecraft:brewing_stand'),'Unknown room payload')
                        payload = {k:tag[k] for k in ('id','Items','Fuel','BrewTime','patterns') if k in tag}
                        for row in payload.get('Items',()):
                            require(0<=row['Slot']<27 and 1<=row['count']<=64
                                    and set(row.get('components',{}))<={'minecraft:potion_contents','minecraft:enchantments'},
                                    'Unrecognized room item')
                        role = json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=True)
                        require(len(role)<4096,'Oversized room payload')
                if item['id']=='minecraft:jigsaw':
                    role = 'jigsaw'
                    block,props = final_state(tag['final_state'])
                    state = len(ids[0])
                    for seq in ids:
                        seq.append(oriented(block,tuple(sorted(props.items()))))
                if item['id']=='minecraft:air' and family in ('shipwreck','underwater_ruin'):
                    continue
                if role not in labels:
                    labels.append(role)
                require(len(labels)<1024 and state<65536,'Invalid template role')
                pixel = state | (labels.index(role)<<16)
                if last == (x,y,z-1,pixel):
                    runs[-2] += 1<<18
                else:
                    runs.extend([z | x<<6 | y<<12,pixel])
                last = (x,y,z,pixel)
            shapes.append(dict(name=name,size=size,runs=runs,palettes=ids,mobs=mobs))
            counts[family]+=1
    require(counts==TEMPLATES,'Expected complete 26.4.1 templates')
    return dict(variants=variants,choices=selections([t['name'] for t in shapes]),
                markers=labels,palette=table,templates=shapes,residents=residents)


def export(folder, destination):
    raw = json.dumps(build_index(folder),separators=(',',':'),ensure_ascii=True).encode()+b'\n'
    require(0<len(raw)<=16<<20,'Invalid scattered index size')
    with destination.open('xb') as f:
        f.write(raw)
    return len(raw)
