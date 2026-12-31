#!/usr/bin/env python3
"""Index the operator's 779 jigsaw templates. No world seed or coordinates are inputs."""
from functools import cache
from math import prod
import gzip
import json

from anvil import _EntityNBT, _registries
from beichen_bastion_data import DIRECTIONS, fbits, final_state, local_id, require, rotated


FAMILIES = [('ancient_city','ancient_cities'), ('trial_chambers','trial_chambers'),
            ('trail_ruins','trail_ruins')]


def processors(folder, keys):
    output = [[]]
    settings = [[-1,0,0,0]]
    blocks = _registries()[0]
    for name in keys:
        raw = json.loads((folder/(local_id(name)+'.json')).read_bytes())
        rules = []
        flags = [-1,0,0,0]
        for p in raw['processors']:
            kind = local_id(p['processor_type'])
            if kind == 'block_rot':
                require(p['rottable_blocks'] == '#minecraft:ancient_city_replaceable', 'Invalid rot tag')
                flags[0] = fbits(p['integrity'])
            elif kind == 'protected_blocks':
                require(p['value']=='#minecraft:features_cannot_replace', 'Unexpected protected tag')
                flags[1] = 1
            elif kind == 'capped':
                rule, = p['delegate']['rules']
                table = local_id(rule['block_entity_modifier']['loot_table'])
                require(rule['input_predicate']['tag']=='minecraft:trail_ruins_replaceable'
                        and rule['output_state']=='minecraft:suspicious_gravel', 'Unexpected archaeology rule')
                idx = ('archaeology/trail_ruins_common','archaeology/trail_ruins_rare').index(table)
                flags[2+idx] = p['limit']
            else:
                require(kind == 'rule', 'Unsupported jigsaw processor')
                for rule in p['rules']:
                    src = rule['input_predicate']
                    require(src['predicate_type']=='minecraft:random_block_match'
                            and rule['location_predicate']=={'predicate_type':'minecraft:always_true'}
                            and 'position_predicate' not in rule, 'Unsupported random replacement')
                    first, _, fields = blocks[src['block']]
                    end = first + prod(len(v) for _,v in fields.values()) - 1
                    state = rule['output_state']
                    key = state['id'] if isinstance(state,dict) else state
                    props = state.get('properties',{}) if isinstance(state,dict) else {}
                    rules.extend((first,end,-1,-1,fbits(src['probability']),
                                  *(rotated(key,props,t) for t in range(4))))
        settings.append(flags)
        output.append(rules)
    return output,settings


def alias_rows(spec, pool_ids):
    rows = {}
    for draw,entry in enumerate(spec):
        group = entry['type']=='minecraft:random_group'
        for option in entry['groups' if group else 'targets']:
            require(option['weight']==1,'Expected uniform aliases')
            pairs = option['data'] if group else [dict(alias=entry['alias'],target=option['data'])]
            for alias in pairs:
                name = alias['alias']
                rows.setdefault((name,draw),[]).append(pool_ids.index(alias['target']))
    result = []
    for (name,draw),options in rows.items():
        require(name not in pool_ids,'Duplicate alias')
        result.append([len(pool_ids),draw,*options])
        pool_ids.append(name)
    return result


def metadata(folder, name, tag):
    """Small allowlist for the server's existing block entity codecs."""
    ident = tag.get('id')
    if ident != name:
        return ''
    if name in ('minecraft:chest','minecraft:barrel','minecraft:decorated_pot','minecraft:dispenser',
                'minecraft:furnace','minecraft:blast_furnace','minecraft:hopper'):
        item = {k:tag[k] for k in ('id','LootTable','sherds','item','Items','TransferCooldown') if k in tag}
        if 'LootTable' in item:
            local_id(item['LootTable'])
        # Empty randomizable containers also consume a loot-seed draw.
        # A decorated pot can carry one item stack rather than a slot list.
        if 'item' in item:
            stack = item['item']
            require(name=='minecraft:decorated_pot' and set(stack)=={'id','count'}
                    and 0<stack['count']<=64, 'Unsupported pot contents')
            local_id(stack['id'])
        if name in ('minecraft:furnace','minecraft:blast_furnace') and not item.get('Items'):
            return ''
        for stack in item.get('Items',[]):
            require(set(stack)<= {'Slot','count','id'} and 0<=stack.get('Slot',0)<54,'Unsupported inventory')
            local_id(stack['id'])
    elif name=='minecraft:trial_spawner':
        item = dict(id=name)
        for k in ('normal_config','ominous_config'):
            spec = local_id(tag[k])
            require(spec.startswith('trial_chamber/'),'Unknown spawner ID')
            path = folder.parent/'world/trial_spawner'/(spec+'.json')
            require(path.is_file() and not path.is_symlink(), 'Missing trial configuration')
            item[k] = json.loads(path.read_bytes())
    elif name=='minecraft:vault':
        item = dict(id=name,config=tag['config'])
    else:
        return ''
    def snbt(v, key=''):
        if isinstance(v,dict):
            return '{'+','.join(json.dumps(k)+':'+snbt(value,k) for k,value in sorted(v.items()))+'}'
        if isinstance(v,list):
            return '['+','.join(snbt(value) for value in v)+']'
        return json.dumps(v,allow_nan=False) + ('b' if key in ('Slot','IsBaby') else '')
    encoded = snbt(item)
    require(len(encoded)<8192,'Oversize template metadata')
    return encoded


def build_index(folder):
    base = folder/'worldgen'
    collection = base/'template_pool'
    pools = {'minecraft:'+p.relative_to(collection).with_suffix('').as_posix():json.loads(p.read_bytes())
             for name,_ in FAMILIES for p in sorted((collection/name).rglob('*.json'))}
    ids = ['minecraft:empty',*pools]
    elements = [e['element'] for p in pools.values() for e in p['elements']]
    singles = [c for e in elements for c in e.get('elements',[e]) if 'location' in c]
    procs = sorted({e['processors'] for e in singles if isinstance(e['processors'],str)})
    rules,options = processors(base/'processor_list',procs)
    starts, aliases = [], []
    tags = ['minecraft:empty','minecraft:bottom']
    for key,group in FAMILIES:
        spec = json.loads((base/'structure'/(key+'.json')).read_bytes())
        require(not spec['use_expansion_hack'] and spec['type']=='minecraft:jigsaw',
                'Unexpected jigsaw configuration')
        if 'pool_aliases' in spec:
            aliases = alias_rows(spec['pool_aliases'],ids)
        filter_id = local_id(spec['biomes'].removeprefix('#'))
        tags_path = folder/'tags/worldgen/biome'/(filter_id+'.json')
        biomes = json.loads(tags_path.read_bytes())['values']
        require(all(n.startswith('minecraft:') for n in biomes), 'Nested biome sets need expansion')
        initial = spec.get('start_jigsaw_name','')
        if initial:
            tags.append(initial)
        starts.append(dict(name='minecraft:'+key,group='minecraft:'+group,pool=ids.index(spec['start_pool']),
                           biomes=biomes,anchor=tags.index(initial) if initial else -1))

    palette, lookup, markers = [], {}, ['']
    shapes = []

    def index(seq, item):
        if item not in seq:
            seq.append(item)
        return seq.index(item)

    @cache
    def state(name, fields):
        turns = tuple(rotated(name,dict(fields),t) for t in range(4))
        if turns not in lookup:
            lookup[turns] = len(palette)
            palette.append(turns)
        return lookup[turns]

    def load(shape, obj, connectors):
        location = local_id(obj['location'])
        path = folder/'structure'/(location+'.nbt')
        # The supplied pool contains one absent stair. Its empty template
        # has no connectors, but its weight still affects both shuffles.
        if not path.exists() and location=='ancient_city/walls/intact_horizontal_wall_stairs_5':
            return
        require(path.is_file() and not path.is_symlink(),'Missing template '+location)
        with gzip.open(path,'rb') as src:
            nbt = _EntityNBT(src.read((16<<20)+1)).root()
        size = nbt['size']
        require(not nbt['entities'] and len(size)==3 and all(1<=n<=64 for n in size),'Invalid template size')
        shape['size'] = list(map(max,shape['size'],size))
        joints = shape['joints']
        runs = shape['runs']
        # The supplied trail templates already group full collision cubes,
        # partial blocks and NBT rows in placement order. A global Y/X/Z
        # sort changes the index of every block in the archaeology shuffle.
        rows = nbt['blocks']
        if not location.startswith('trail_ruins/'):
            rows = sorted(rows,key=lambda v:(v['pos'][1],v['pos'][0],v['pos'][2]))
        for b in rows:
            x,y,z = b['pos']
            require(all(0<=v<n for v,n in zip((x,y,z),size,strict=True)), 'Outside template')
            src = nbt['palette'][b['state']]
            name,props = src['id'],src.get('properties',{})
            tag = b.get('nbt',{})
            info = ''
            if name=='minecraft:jigsaw':
                if connectors:
                    a,up = map(DIRECTIONS.index,props['orientation'].split('_'))
                    loose = tag['joint']=='rollable' if tag.get('joint') else a>=4
                    select,place = tag.get('selection_priority',0),tag.get('placement_priority',0)
                    require(0<=select<=127 and 0<=place<=127,'Invalid connector priority')
                    flags = int(loose)|(select<<1)|(place<<8)
                    joints.extend((x,y,z,a,up,flags,index(tags,tag['name']),index(tags,tag['target']),
                                   ids.index(tag['pool'])))
                name,props = final_state(tag['final_state'])
            elif tag:
                info = metadata(folder,name,tag)
            if name in ('minecraft:structure_void','minecraft:structure_block'):
                continue
            sid = state(name,tuple(sorted(props.items())))
            value = sid | (index(markers,info)<<16)
            pos = (y<<12)|(x<<6)|z
            if runs and runs[-1]==value and z>0 and (runs[-2]&0x3ffff)+(runs[-2]>>18)+1==pos:
                runs[-2] += 1<<18
            else:
                runs.extend((pos,value))

    memo = {}
    def code(obj):
        kind = local_id(obj['element_type'])
        if kind=='empty_pool_element':
            return -1
        require(obj['projection']=='rigid','Expected a rigid piece')
        name = '*'
        parts = []
        if kind=='feature_pool_element':
            name = obj['feature']
        elif kind=='list_pool_element':
            parts = obj['elements']
        else:
            require(kind=='single_pool_element','Unexpected element')
            name = local_id(obj['location'])
            parts = [obj]
        key = (name,tuple(p['location'] for p in parts))
        if key not in memo:
            shape = dict(name=name,size=[1,1,1],joints=[],runs=[],mobs=[])
            if not parts:
                shape['joints'] = [0,0,0,5,2,1,1,0,0]
            for j,child in enumerate(parts):
                require(child['processors']==parts[0]['processors'],'Mixed processors')
                load(shape,child,j==0)
            memo[key] = len(shapes)
            shapes.append(shape)
        processor = parts[0]['processors'] if parts else {'processors':[]}
        pid = procs.index(processor)+1 if isinstance(processor,str) else 0
        require(pid or processor=={'processors':[]},'Embedded rules')
        return memo[key] | (pid<<16)

    weights, fallback = [[] for _ in ids],[0]*len(ids)
    for i,pool in enumerate(pools.values(),1):
        fallback[i] = ids.index(pool['fallback'])
        for row in pool['elements']:
            require(0<row['weight']<=150,'Invalid pool weight')
            weights[i].extend([code(row['element'])]*row['weight'])
    require(len(palette)<1024 and len(markers)<128 and len(shapes)<512,'Catalogue too large')
    return dict(starts=starts,aliases=aliases,fallback=fallback,pools=weights,palette=palette,markers=markers,
                processors=rules,options=options,templates=shapes)


def export(folder,destination):
    payload = json.dumps(build_index(folder),separators=(',',':'),ensure_ascii=True).encode('ascii')+b'\n'
    require(0<len(payload)<=16<<20,'Invalid jigsaw index size')
    with destination.open('xb') as out:
        out.write(payload)
    return len(payload)
