#!/usr/bin/env python3
"""Build an operator-local settlement catalogue for the protocol 779 worker."""
from functools import cache
from math import isfinite
from struct import pack, unpack
import gzip
import json

from anvil import _EntityNBT, _registries, _state
from beichen_bastion_data import DIRECTIONS, fbits, final_state, local_id, require, rotated


def _rules(folder, names):
    # Rules match the unrotated input. A matching output is rotated with
    # its containing template. No rule in the village set uses distance.
    registry = _registries()[0]

    def span(key):
        base, _, fields = registry[key]
        count = 1
        for _, choices in fields.values():
            count *= len(choices)
        return base, base + count - 1

    result = [[]]
    for name in names:
        data = json.loads((folder / (local_id(name) + '.json')).read_bytes())
        entry, = data['processors']
        require(entry['processor_type'] == 'minecraft:rule', 'Unsupported village processor')
        rules = []
        for rule in entry['rules']:
            src, dst = rule['input_predicate'], rule['location_predicate']
            require('position_predicate' not in rule, 'Unexpected position filter')
            typ = local_id(src['predicate_type'])
            if typ == 'tag_match':
                require(src['tag'] == 'minecraft:doors', 'Unsupported tag')
                inputs = [span(k) for k in registry if k.endswith('_door')]
            elif typ == 'blockstate_match':
                inputs = [(_state(src['block_state']),) * 2]
            else:
                require(typ in ('block_match', 'random_block_match'), 'Unexpected input')
                inputs = [span(src['block'])]
            check = local_id(dst['predicate_type'])
            require(check in ('block_match', 'always_true'), 'Unexpected location filter')
            block = span(dst['block']) if check == 'block_match' else (-1, -1)
            out = rule['output_state']
            key = out if isinstance(out, str) else out['id']
            props = {} if isinstance(out, str) else out.get('properties', {})
            states = [rotated(key, props, turn) for turn in range(4)]
            chance = fbits(src['probability']) if typ == 'random_block_match' else -1
            for first, last in inputs:
                rules.extend((first, last, *block, chance, *states))
        result.append(rules)
    return result


def _resident(entity, template, index):
    # Only protocol-level traits and a local transform. Never carry a
    # template's UUID, arbitrary entity data or equipment components.
    tag = entity['nbt']
    x, y, z = entity['pos']
    yaw, pitch = tag.get('Rotation', (0., 0.))
    if abs(yaw)>360:
        yaw = (yaw+180)%360-180
    require(all(isfinite(v) and -1 <= v <= 65 for v in (x, y, z)),
            'Invalid village entity coordinates')
    require(all(isfinite(v) and abs(v) <= 360 for v in (yaw, pitch)), 'Invalid orientation')
    villager = tag.get('VillagerData', {})
    slot, stack = next(iter(tag.get('equipment', {}).items()), ('', {}))
    require(not slot or (tag['id'] == 'minecraft:armor_stand' and slot in ('head', 'chest')
                         and stack['count'] == 1 and len(tag['equipment']) == 1),
            'Unsupported village equipment')
    flags = int(bool(tag.get('PersistenceRequired'))) | (int(bool(tag.get('CanPickUpLoot'))) << 1)
    # A template can have its own follow-range bonus. Re-rolling it
    # would also shift the seed sequence for everyone placed after it.
    bonuses = [m['amount'] for a in tag.get('attributes', []) if a['id'] == 'minecraft:follow_range'
               for m in a.get('modifiers', []) if m['id'] == 'minecraft:random_spawn_bonus']
    require(len(bonuses) <= 1 and all(isfinite(v) and abs(v) < 1 for v in bonuses),
            'Invalid village follow-range modifier')
    flags |= int(bool(bonuses)) << 2
    fields = [*unpack('>2i', pack('>d', x)), int(y), *unpack('>2i', pack('>d', z)),
              fbits(yaw), fbits(pitch), tag.get('Age', 0), tag.get('Variant', tag.get('Color', 0)), flags,
              *unpack('>2i', pack('>d', bonuses[0] if bonuses else 0.))]
    if int(y) != y:
        fields.extend(unpack('>2i',pack('>d', y)))
    return dict(template=template, entity=index, fields=fields, kind=tag['id'],
                variant=villager.get('type', tag.get('variant',tag.get('color', ''))), job=villager.get('profession', ''),
                slot=slot, item=stack.get('id', ''))


def build_index(folder):
    source = folder / 'worldgen/template_pool'
    families = (('village','villages',6), ('abandoned_camp','abandoned_camp',2),
                ('pillager_outpost','pillager_outposts',7))
    pools, locations, features, template_order = {}, [], [], []
    tower = 'minecraft:pillager_outpost/watchtower'
    overlay = tower+'_overgrown'
    for prefix, _, _ in families:
        extra = {'minecraft:' + p.relative_to(source).with_suffix('').as_posix(): json.loads(p.read_bytes())
                 for p in sorted((source/prefix).rglob('*.json'))}
        elements = [row['element'] for p in extra.values() for row in p['elements']]
        # Leave the original village template indices stable. They participate
        # in the identities of saved residents.
        names = sorted({e['location'] for e in elements if 'location' in e})
        if prefix=='pillager_outpost':
            names.extend((tower,overlay))
        placed = sorted({e['feature'] for e in elements if 'feature' in e and e['feature'] not in features})
        pools.update(extra)
        locations.extend(names)
        features.extend(placed)
        template_order.extend(n for n in names if n != overlay)
        template_order.extend(placed)
    ids = ['minecraft:empty', *pools]
    elements = [row['element'] for p in pools.values() for row in p['elements']]
    procs = sorted({e['processors'] for e in elements if isinstance(e.get('processors'), str)})
    require((len(pools),len(locations)) == (123,786) and len(template_order)==len(set(template_order)),
            'Expected 26.4.1 settlement pools')
    rot = json.loads((folder/'worldgen/processor_list/outpost_rot.json').read_bytes())
    require(rot['processors']==[dict(integrity=0.05,processor_type='minecraft:block_rot')],
            'Unsupported tower overlay')
    tags = ['minecraft:empty', 'minecraft:bottom']
    weights, fallback = [[]], [0]
    for pool in pools.values():
        fallback.append(ids.index(pool['fallback']))
        entries = []
        for row in pool['elements']:
            choice = row['element']
            typ = local_id(choice['element_type'])
            if typ == 'empty_pool_element':
                code = -1
            elif typ == 'feature_pool_element':
                require(choice['projection'] == 'rigid', 'Unexpected feature projection')
                code = template_order.index(choice['feature'])
            elif typ == 'list_pool_element':
                first, second = choice['elements']
                require(first['location']==tower and first['processors']=={'processors':[]} and
                        second['location']==overlay and second['processors']=='minecraft:outpost_rot' and
                        all(c['projection']=='rigid' for c in (first,second,choice)), 'Unsupported outpost stack')
                code = template_order.index(tower)
            else:
                require(typ == 'legacy_single_pool_element', 'Unsupported template')
                proc = choice['processors']
                if isinstance(proc, str):
                    index = procs.index(proc) + 1
                else:
                    require(proc == {'processors': []}, 'Nonempty inline processor')
                    index = 0
                projection = ('rigid', 'terrain_matching').index(choice['projection'])
                code = template_order.index(choice['location']) | (index << 16) | (projection << 24)
            require(0 < row['weight'] <= 150, 'Unexpected weight')
            entries.extend([code] * row['weight'])
        weights.append(entries)
    @cache
    def biomes(tag):
        values = json.loads((folder/'tags/worldgen/biome'/(local_id(tag)+'.json')).read_bytes())['values']
        return [k for v in values for k in (biomes(v[1:]) if v.startswith('#') else [v])]

    starts = []
    for _, family, depth in families:
        group = json.loads((folder/'worldgen/structure_set'/(family+'.json')).read_bytes())
        for item in group['structures']:
            key = local_id(item['structure'])
            spec = json.loads((folder/'worldgen/structure'/(key+'.json')).read_bytes())
            require(item['weight'] == 1 and spec['use_expansion_hack'] and
                    spec['project_start_to_heightmap'] == 'WORLD_SURFACE_WG' and
                    spec['terrain_adaptation'] == 'beard_thin' and spec['size'] == depth and
                    spec['start_height'] == {'absolute': 0} and spec['max_distance_from_center'] == 80,
                    'Unsupported settlement dimensions')
            starts.append(dict(name=item['structure'], group='minecraft:'+family,
                               pool=ids.index(spec['start_pool']), biomes=biomes(spec['biomes'][1:])))
    residents = []
    by_id, palette, markers = {}, [], ['']

    def entry(collection, name):
        if name not in collection:
            collection.append(name)
        return collection.index(name)

    @cache
    def state(key, fields):
        # A connector may request the default state with no properties.
        # Give implicit directions the same rotation as explicit ones.
        props = dict(fields)
        first, default, schema = _registries()[0][key]
        for prop in ('facing', 'axis', 'rotation'):
            if prop in schema and prop not in props:
                stride, choices = schema[prop]
                props[prop] = choices[(default-first)//stride%len(choices)]
        return entry(palette, tuple(rotated(key, props, n) for n in range(4)))

    for name in locations:
        path = folder/'structure'/(local_id(name)+'.nbt')
        require(path.is_file() and not path.is_symlink(), f'Missing {name}')
        with gzip.open(path, 'rb') as src:
            nbt = _EntityNBT(src.read((16 << 20) + 1)).root()
        size = nbt['size']
        require(len(size) == 3 and all(1 <= n <= 64 for n in size), 'Oversized template')
        joints, runs, entities = [], [], []
        for block in sorted(nbt['blocks'], key=lambda b: (b['pos'][1], b['pos'][0], b['pos'][2])):
            x, y, z = block['pos']
            require(all(0 <= d < n for d, n in zip((x, y, z), size)), 'Invalid block position')
            tab = nbt['palette'][block['state']]
            key, props = tab['id'], tab.get('properties', {})
            tag = block.get('nbt')
            marker = 0
            if key == 'minecraft:jigsaw':
                a, b = map(DIRECTIONS.index, props['orientation'].split('_'))
                loose = tag.get('joint') == 'rollable' if tag.get('joint') else a >= 4
                require(not tag.get('selection_priority') and not tag.get('placement_priority'),
                        'Unexpected connector priority')
                joints.extend((x, y, z, a, b, int(loose), entry(tags, tag['name']),
                               entry(tags, tag['target']), ids.index(tag['pool'])))
                key, props = final_state(tag['final_state'])
            elif key in ('minecraft:chest','minecraft:oxidized_copper_chest','minecraft:barrel') and tag and tag.get('LootTable'):
                marker = entry(markers, tag['LootTable'])
            if key in ('minecraft:structure_void', 'minecraft:air', 'minecraft:structure_block'):
                continue
            pixel = state(key, tuple(sorted(props.items()))) | (marker << 16)
            pos = (y << 12) | (x << 6) | z
            if runs and runs[-1] == pixel and z > 0 and (runs[-2] & 0x3ffff) + (runs[-2] >> 18) + 1 == pos:
                runs[-2] += 1 << 18
            else:
                runs.extend((pos, pixel))
        for index, entity in enumerate(nbt['entities']):
            residents.append(_resident(entity, template_order.index(name), index))
            loc = entity['blockPos']
            # A few real anchors extend a block past a one-wide template.
            require(len(loc) == 3 and all(-1 <= d <= n for d, n in zip(loc, size)), "Invalid entity")
            entities.extend((*loc, entry(markers, entity['nbt']['id'])))
        if name==overlay:
            # A list element uses its first child's connectors and the union
            # of both boxes. The second layer has a position-seeded rot pass.
            base = by_id[tower]
            require(not entities,'Unexpected overlay resident')
            base['overlay'] = len(base['runs'])//2
            base['runs'].extend(runs)
            base['size'] = list(map(max,base['size'],size))
        else:
            by_id[name] = dict(name=local_id(name), size=size, joints=joints, runs=runs, mobs=entities)
    for name in features:
        by_id[name] = dict(name=name, size=[1, 1, 1], joints=[0, 0, 0, 5, 2, 1, 1, 0, 0], runs=[], mobs=[])
    templates = [by_id[name] for name in template_order]
    require(len(palette) <= 1024 and len(markers) < 128, 'Palette too large')
    return dict(starts=starts, fallback=fallback, pools=weights, palette=palette, markers=markers,
                processors=_rules(folder/'worldgen/processor_list', procs), templates=templates, residents=residents)


def export(folder, destination):
    table = build_index(folder)
    payload = json.dumps(table, separators=(',', ':'), ensure_ascii=True).encode('ascii') + b'\n'
    require(0 < len(payload) <= (16 << 20), 'Invalid village table size')
    with destination.open('xb') as stream:
        stream.write(payload)
    return len(payload)
