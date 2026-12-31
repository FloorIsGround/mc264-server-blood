#!/usr/bin/env python3
"""Prepare a compact index of local bastion templates for native worker threads."""
from functools import cache
import gzip
import json
import re
from struct import pack, unpack

from anvil import _Nbt, _registries, _state


DIRECTIONS = ('north', 'east', 'south', 'west', 'up', 'down')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def local_id(key):
    if not re.fullmatch('minecraft:[a-z0-9_/]+', key):
        raise ValueError(f'Unsupported resource path {key!r}')
    return key.split(':')[1]


def fbits(x):
    return unpack('>i', pack('>f', x))[0]


def rotated(name, props, turns):
    def spin(s):
        if s in DIRECTIONS[:4]:
            return DIRECTIONS[(DIRECTIONS.index(s) + turns) % 4]
        if turns % 2 and s in ('x', 'z'):
            return 'x' if s == 'z' else 'z'
        return s

    values = {spin(key): spin(value) if key in ('facing', 'axis') else value
              for key, value in props.items()}
    # Free-standing skulls, signs and banners use sixteen yaw steps.
    if 'rotation' in values:
        values['rotation'] = str((int(values['rotation'])+4*turns) % 16)
    return _state(dict(id=name, properties=values))


def final_state(expr):
    key, sep, props = expr.partition('[')
    result = {}
    if sep:
        require(props.endswith(']'), 'Invalid connector state')
        result = dict(pair.split('=') for pair in props[:-1].split(','))
    return key, result


def processors(folder, names):
    result = [[]]
    registry = _registries()[0]
    for name in names:
        data = json.loads((folder / (local_id(name)+'.json')).read_bytes())
        require(len(data['processors']) == 1, 'Expected one rule list')
        entry, = data['processors']
        require(entry['processor_type'] == 'minecraft:rule', 'Unsupported processor')
        rules = []
        for rule in entry['rules']:
            src = rule['input_predicate']
            position = rule.get('position_predicate')
            require(rule['location_predicate'] == {'predicate_type': 'minecraft:always_true'},
                    'Unsupported location predicate')
            if position:
                require(src == {'predicate_type': 'minecraft:always_true'} and
                        position['predicate_type'] == 'minecraft:axis_aligned_linear_pos' and
                        set(position) == {'predicate_type', 'max_chance', 'max_dist'}, 'Unsupported distance')
                first, last = -1, position['max_dist']
                chance = position['max_chance']
            else:
                require(src['predicate_type'] == 'minecraft:random_block_match', 'Unsupported random test')
                first, _, fields = registry[src['block']]
                count = 1
                for _, choices in fields.values():
                    count *= len(choices)
                last = first + count - 1
                chance = src['probability']
            rules.extend((first, last, fbits(chance), _state(rule['output_state'])))
        result.append(rules)
    return result


def build_index(folder):
    source = folder / 'worldgen/template_pool'
    pools = {'minecraft:' + p.relative_to(source).with_suffix('').as_posix(): json.loads(p.read_bytes())
             for p in sorted((source/'bastion').rglob('*.json'))}
    ids = ['minecraft:empty', *pools]
    tags = ['minecraft:empty']
    elements = [r['element'] for p in pools.values() for r in p['elements']]
    loc = sorted({e['location'] for e in elements})
    procs = sorted({e['processors'] for e in elements if isinstance(e['processors'], str)})
    require(len(pools) == 60 and len(loc) == 167, 'Expected the full set of 26.4.1 bastion pools')
    weights = [[]]
    for pool in pools.values():
        require(pool['fallback'] == 'minecraft:empty', 'Unsupported bastion fallback')
        entries = []
        for row in pool['elements']:
            choice = row['element']
            require(choice['element_type'] == 'minecraft:single_pool_element' and
                    choice['projection'] == 'rigid' and 0 < row['weight'] <= 150, 'Unexpected pool element')
            proc = choice['processors']
            if isinstance(proc, str):
                index = procs.index(proc) + 1
            else:
                require(proc == {'processors': []}, 'Nonempty inline processor')
                index = 0
            entries.extend([loc.index(choice['location']) | (index << 16)] * row['weight'])
        weights.append(entries)
    definition = json.loads((folder/'worldgen/structure/bastion_remnant.json').read_bytes())
    require(not definition['use_expansion_hack'], 'Expected rigid bastion pieces')
    start = [ids.index(definition['start_pool']), definition['start_height']['absolute'],
             definition['max_distance_from_center'], definition['size']]
    templates, palette, marker_ids = [], [], ['']

    def entry(keys, name):
        if name not in keys:
            keys.append(name)
        return keys.index(name)

    @cache
    def state(key, fields):
        require(key != 'minecraft:jigsaw', 'Unresolved connector')
        states = tuple(rotated(key, dict(fields), n) for n in range(4))
        return entry(palette, states)

    for name in loc:
        path = folder / 'structure' / (local_id(name) + '.nbt')
        require(path.is_file() and not path.is_symlink(), f'Missing {name}')
        with gzip.open(path, 'rb') as src:
            nbt = _Nbt(src.read((16 << 20) + 1)).root()
        size = nbt['size']
        require(len(size) == 3 and all(1 <= n <= 64 for n in size), 'Oversized template')
        joints = []
        runs = []
        for block in sorted(nbt['blocks'], key=lambda b: (b['pos'][1], b['pos'][0], b['pos'][2])):
            x, y, z = block['pos']
            require(all(0 <= d < n for d, n in zip((x, y, z), size)), 'Out of range block')
            tab = nbt['palette'][block['state']]
            key, props = tab['id'], tab.get('properties', {})
            tag = block.get('nbt')
            marker = 0
            if key == 'minecraft:jigsaw':
                a, b = map(DIRECTIONS.index, props['orientation'].split('_'))
                roll = tag.get('joint') == 'rollable' if tag.get('joint') else a >= 4
                joints.extend((x, y, z, a, b, int(roll), entry(tags, tag['name']), entry(tags, tag['target']),
                               ids.index(tag['pool']), tag.get('selection_priority', 0), tag.get('placement_priority', 0)))
                key, props = final_state(tag['final_state'])
            elif key == 'minecraft:chest':
                marker = entry(marker_ids, tag['LootTable'])
            elif key == 'minecraft:spawner':
                marker = entry(marker_ids, tag['SpawnData']['entity']['id'])
            elif tag:
                raise ValueError(f'Unsupported block entity {key}')
            if key == 'minecraft:structure_void':
                continue
            pixel = state(key, tuple(sorted(props.items()))) | (marker << 16)
            pos = (y << 12) | (x << 6) | z
            if runs and runs[-1] == pixel and z > 0 and (runs[-2] & 0x3ffff) + (runs[-2] >> 18) + 1 == pos:
                runs[-2] += 1 << 18
            else:
                runs.extend((pos, pixel))
        entities = nbt['entities']
        require(len(entities) <= 1, 'Expected a single optional mob')
        mob = []
        if entities:
            require(entities[0]['nbt']['id'] in ('minecraft:hoglin', 'minecraft:piglin', 'minecraft:piglin_brute'),
                    'Unexpected bastion entity')
            mob = entities[0]['blockPos']
            require(len(mob) == 3 and all(0 <= d < n for d, n in zip(mob, size)), 'Unexpected mob anchor')
        templates.append(dict(name=local_id(name), size=size, joints=joints, runs=runs, mob=mob))
    require(len(palette) < 65536 and len(marker_ids) < 128, 'Palette too large')
    return dict(start=start, pools=weights, processors=processors(folder/'worldgen/processor_list', procs),
                palette=palette, markers=marker_ids, templates=templates)

def export(folder, destination):
    table = build_index(folder)
    payload = json.dumps(table, separators=(',', ':'), ensure_ascii=True).encode('ascii') + b'\n'
    require(0 < len(payload) <= (16 << 20), 'Invalid bastion table size')
    with destination.open('xb') as stream:
        stream.write(payload)
    return len(payload)
