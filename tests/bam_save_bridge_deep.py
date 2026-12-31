#!/usr/bin/env python3
"""Deep two-way Java 26.4.1 <-> BAM save exchange across a region boundary.

Places passengers, block-post and entity leashes, nested container items,
container vehicles, locked hopper, furnace state, and rich player data on the
chunk boundary between regions r.-1.-1 and r.0.0, then performs cold restarts
in both writer orders and verifies identity, links, contents and zero drops.
"""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from hashlib import md5
import gzip
import json
import math
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from uuid import UUID

from anvil import _EntityNBT, read_entities, read_record
from bam_save_bridge import (
    LOCAL, SEED, Traveler, dat, items, local_bam, remote_bam, stage,
)
from reference import BUNDLE, BUNDLE_DIGEST, PROBE, _vanilla_run, digest


UID = UUID(bytes=md5(('OfflinePlayer:' + PROBE).encode(), usedforsecurity=False).digest(), version=3)


def fixed_uuid(label):
    return UUID(bytes=md5(('p0deep:' + label).encode(), usedforsecurity=False).digest(), version=3)


BOAT = fixed_uuid('boat')
BOAT_COW = fixed_uuid('boat_cow')
COW_POST = fixed_uuid('cow_post')
COW_HOLDER = fixed_uuid('cow_holder')
COW_LEASHED = fixed_uuid('cow_leashed')
CART = fixed_uuid('chest_minecart')

CHEST = (-1, 160, -1)
FENCE = (-5, 160, -5)
HOPPER = (4, 160, 0)
FURNACE = (5, 160, 0)
RAIL = (4, 160, 4)

ROOT_POSITIONS = {
    BOAT: (-2.5, 160.0, -4.5),
    COW_POST: (-5.5, 160.0, -5.5),
    COW_HOLDER: (-1.5, 160.0, -2.5),
    COW_LEASHED: (0.5, 160.0, 0.5),
    CART: (4.5, 160.0, 4.5),
}
EXPECTED_UUIDS = set(ROOT_POSITIONS) | {BOAT_COW}


def uuid_ints(value):
    return list(struct.unpack('>4i', value.bytes))


def uuid_tag(value):
    return '[I;' + ','.join(str(n) for n in uuid_ints(value)) + ']'


def norm_id(value):
    text = str(value)
    return text if ':' in text else 'minecraft:' + text


def norm_lock(value):
    if value is None:
        return None
    if isinstance(value, dict):
        pred = value.get('items')
        if isinstance(pred, str):
            return pred
        if isinstance(pred, list):
            if len(pred) == 1 and isinstance(pred[0], str):
                return pred[0]
            return tuple(sorted(pred))
        return repr(sorted(value.items()))
    return str(value)


def norm_recipes(value):
    if not isinstance(value, dict):
        return None
    return tuple(sorted((norm_id(k), int(v)) for k, v in value.items()))


def norm_item_component(value):
    return repr(value)


def nested_shulker_items(chest):
    for item in chest.get('Items', []):
        if item.get('id') != 'minecraft:shulker_box':
            continue
        comps = item.get('components') or {}
        container = comps.get('minecraft:container') or []
        return sorted(
            (int(entry['slot']), entry['item']['id'], int(entry['item'].get('count', 1)))
            for entry in container
        )
    return None


def item_list(lst):
    return sorted(
        (int(row.get('Slot', i)), norm_id(row['id']), int(row.get('count', 1)))
        for i, row in enumerate(lst or [])
    )


def block_entity(record, pos):
    for be in (record or {}).get('block_entities', []):
        if (be.get('x'), be.get('y'), be.get('z')) == pos:
            return be
    return {}


def entity_uuid(rec):
    raw = rec.get('UUID')
    if isinstance(raw, bytes) and len(raw) == 16:
        return UUID(bytes=raw)
    return None


def norm_pos(pos):
    if not isinstance(pos, (list, tuple)) or len(pos) != 3:
        return None
    return tuple(round(float(v), 4) for v in pos)


def flatten_entities(records, parent=None):
    out = []
    for rec in records:
        uid = entity_uuid(rec)
        out.append((rec, parent, uid))
        out.extend(flatten_entities(rec.get('Passengers', []), uid))
    return out


def norm_leash(value):
    if value is None:
        return None
    if isinstance(value, bytes):
        if len(value) == 12:
            return tuple(struct.unpack('>3i', value))
        if len(value) == 16:
            return ('uuid', str(UUID(bytes=value)))
        return ('bytes', value.hex())
    if isinstance(value, dict):
        raw = value.get('UUID')
        if isinstance(raw, bytes) and len(raw) == 16:
            return ('uuid', str(UUID(bytes=raw)))
        return ('compound', norm_item_component(value))
    return ('other', repr(value))


def observed_entities(overworld):
    records = []
    for cx, cz in ((-1, -1), (-1, 0), (0, -1), (0, 0)):
        records.extend(read_entities(overworld / 'entities', cx, cz))
    flat = flatten_entities(records)
    by_uuid = {}
    duplicates = []
    for rec, parent, uid in flat:
        key = str(uid) if uid else f'unnamed:{rec.get("id")}'
        if key in by_uuid:
            duplicates.append(key)
        by_uuid[key] = (rec, parent)
    roots = sorted(str(entity_uuid(rec)) for rec in records)
    passenger_links = sorted(
        (str(parent), str(uid)) if parent and uid else ('', '')
        for _, parent, uid in flat if parent and uid
    )
    expected = {}
    for name, value in (
        ('boat', BOAT), ('boat_cow', BOAT_COW), ('cow_post', COW_POST),
        ('cow_holder', COW_HOLDER), ('cow_leashed', COW_LEASHED), ('cart', CART),
    ):
        rec, parent = by_uuid.get(str(value), ({}, None))
        expected[name] = {
            'id': rec.get('id'),
            'uuid': str(entity_uuid(rec)) if entity_uuid(rec) else None,
            'parent': str(parent) if parent else None,
            'pos': norm_pos(rec.get('Pos')),
            'leash': norm_leash(rec.get('leash')),
            'riders': [str(entity_uuid(child)) for child in rec.get('Passengers', [])
                       if entity_uuid(child)],
            'items': items(rec.get('Items', [])),
        }
    knots = [
        (rec, parent, uid) for rec, parent, uid in flat
        if rec.get('id') == 'minecraft:leash_knot'
    ]
    expected['knots'] = [
        {'pos': tuple(math.floor(float(v)) for v in rec.get('Pos', (0, 0, 0))),
         'uuid': str(uid) if uid else None} for rec, _, uid in knots
    ]
    expected['roots'] = roots
    expected['passenger_links'] = passenger_links
    expected['duplicates'] = duplicates
    expected['all_uuids'] = sorted(by_uuid)
    expected['drops'] = sorted(
        rec.get('id') for rec, _, _ in flat if rec.get('id') in ('minecraft:item', 'minecraft:experience_orb')
    )
    return expected


def player_attributes(data):
    out = {}
    for attr in data.get('attributes', []) or []:
        aid = norm_id(attr.get('id'))
        mods = []
        for mod in attr.get('modifiers', []) or []:
            amount = mod.get('amount')
            if isinstance(amount, bytes):
                amount = struct.unpack('>f', amount)[0]
            mods.append((norm_id(mod.get('id')), round(float(amount), 6), mod.get('operation')))
        out[aid] = (attr.get('base'), sorted(mods))
    return out


def observed_world(world):
    overworld = world / 'dimensions/minecraft/overworld'
    files = world / 'data/minecraft'
    level = dat(world / 'level.dat')['Data']
    player = dat(world / 'players/data' / f'{UID}.dat')
    gen = dat(files / 'world_gen_settings.dat')['data']
    rules = dat(files / 'game_rules.dat')['data']
    chest_rec = read_record(overworld / 'region', -1, -1)
    origin_rec = read_record(overworld / 'region', 0, 0)
    chest = block_entity(chest_rec, CHEST)
    hopper = block_entity(origin_rec, HOPPER)
    furnace = block_entity(origin_rec, FURNACE)
    actors = observed_entities(overworld)
    return dict(
        version=level['DataVersion'],
        seed=gen.get('seed'),
        presets=sorted(gen.get('dimensions', {})),
        structures=sorted((chest_rec or origin_rec or {}).get('structures', {})),
        rules={k: rules.get('minecraft:' + k, rules.get(k))
               for k in ('spawn_mobs', 'keep_inventory', 'random_tick_speed', 'max_command_forks')},
        chest_items=item_list(chest.get('Items', [])),
        chest_shulker=nested_shulker_items(chest),
        hopper_items=item_list(hopper.get('Items', [])),
        hopper_lock=norm_lock(hopper.get('lock')),
        furnace_items=item_list(furnace.get('Items', [])),
        furnace_recipes=norm_recipes(furnace.get('RecipesUsed')),
        furnace_xp=(
            round(struct.unpack('>f', furnace['stored_xp'])[0]
                  if isinstance(furnace['stored_xp'], bytes)
                  else float(furnace['stored_xp']), 4)
            if 'stored_xp' in furnace else None
        ),
        player_uuid=str(UUID(bytes=player['UUID'])) if isinstance(player.get('UUID'), bytes)
                     and len(player['UUID']) == 16 else None,
        player_version=player.get('DataVersion'),
        pos=norm_pos(player.get('Pos')),
        rotation=tuple(round(float(v), 4) for v in (player.get('Rotation') or [])),
        inventory=item_list(player.get('Inventory', [])),
        ender=item_list(player.get('EnderItems', [])),
        effects=sorted((e.get('id'), int(e.get('amplifier', 0)), int(e.get('duration', 0)))
                       for e in player.get('active_effects', []) or []),
        attributes=player_attributes(player),
        actors=actors,
    )


def prepare(c, first):
    c.setup()
    lock_cmd = ('data merge block 4 160 0 {lock:"minecraft:gold_ingot"}'
                if first == 'bam'
                else 'data merge block 4 160 0 {lock:{items:["minecraft:gold_ingot"]}}')
    commands = [
        'difficulty normal',
        'gamerule natural_health_regeneration false',
        'gamerule random_tick_speed 0',
        'gamerule keep_inventory true',
        'gamerule max_command_forks 120',
        'gamerule spawn_mobs false',
        'setworldspawn 0 160 0',
        f'spawnpoint {PROBE} 2 160 2',
        'fill -8 159 -8 8 159 8 stone',
        'fill -8 160 -8 8 164 8 air',
        'setblock -1 160 -1 chest',
        ('item replace block -1 160 -1 container.0 with '
         'shulker_box[minecraft:container=[{slot:2,item:{id:"minecraft:diamond",count:5}},'
         '{slot:7,item:{id:"minecraft:apple",count:12}}]]'),
        'setblock 4 160 0 hopper',
        lock_cmd,
        'item replace block 4 160 0 container.0 with redstone 5',
        'setblock 5 160 0 furnace',
        ('data merge block 5 160 0 '
         '{RecipesUsed:{"minecraft:iron_ingot_from_smelting_raw_iron":2},'
         'stored_xp:1.75f,lit_time_remaining:0,lit_total_time:200,'
         'cooking_time_spent:0,cooking_total_time:200}'),
        'item replace block 5 160 0 container.0 with obsidian 9',
        'item replace block 5 160 0 container.1 with coal 7',
        'item replace block 5 160 0 container.2 with iron_ingot 1',
        'setblock 4 160 4 rail',
        ('summon chest_minecart 4.5 160 4.5 {'
         f'UUID:{uuid_tag(CART)},'
         'Items:[{Slot:2b,id:"minecraft:emerald",count:9},'
         '{Slot:8b,id:"minecraft:gold_ingot",count:3}],'
         'Motion:[0.0d,0.0d,0.0d]}'),
        'setblock -5 160 -5 oak_fence',
        ('summon cow -5.5 160 -5.5 {'
         f'UUID:{uuid_tag(COW_POST)},NoAI:1b,PersistenceRequired:1b,'
         'leash:[I;-5,160,-5]}'),
        'summon cow -1.5 160 -2.5 {' + f'UUID:{uuid_tag(COW_HOLDER)},NoAI:1b,PersistenceRequired:1b' + '}',
        ('summon cow 0.5 160 0.5 {'
         f'UUID:{uuid_tag(COW_LEASHED)},NoAI:1b,PersistenceRequired:1b,'
         'leash:{UUID:' + uuid_tag(COW_HOLDER) + '}}'),
        ('summon oak_boat -2.5 160 -4.5 {'
         f'UUID:{uuid_tag(BOAT)},'
         f'Passengers:[{{id:"minecraft:cow",UUID:{uuid_tag(BOAT_COW)},'
         'NoAI:1b,PersistenceRequired:1b}]}'),
        f'item replace entity {PROBE} hotbar.0 with stick 1',
        f'item replace entity {PROBE} hotbar.1 with apple 2',
        f'item replace entity {PROBE} hotbar.2 with diamond 3',
        f'item replace entity {PROBE} enderchest.4 with lapis_lazuli 9',
        f'attribute {PROBE} minecraft:movement_speed modifier add p0deep:bonus 0.2 add_multiplied_base',
        f'effect give {PROBE} speed infinite 1 true',
        f'tp {PROBE} 0.5 160 0.5 45 10',
    ]
    stage(c, commands)
    c.settle(.6)


def change(c):
    stage(c, [
        'gamerule max_command_forks 121',
        'setblock -2 160 2 gold_block',
        'item replace block -1 160 -1 container.1 with emerald 4',
        f'item replace entity {PROBE} hotbar.5 with iron_ingot 4',
        f'item replace entity {PROBE} enderchest.6 with diamond 2',
    ])
    c.settle(.5)


def check_world(disk, label, changed=False):
    actors = disk['actors']
    assert disk['version'] == 5141, (label, 'DataVersion', disk['version'])
    assert disk['seed'] == SEED, (label, 'seed', disk['seed'])
    wanted_chest = [(0, 'minecraft:shulker_box', 1)]
    if changed:
        wanted_chest.append((1, 'minecraft:emerald', 4))
    assert disk['chest_items'] == wanted_chest, (label, 'chest', disk['chest_items'])
    assert disk['chest_shulker'] == [(2, 'minecraft:diamond', 5), (7, 'minecraft:apple', 12)], (
        label, 'shulker', disk['chest_shulker'])
    assert disk['hopper_items'] == [(0, 'minecraft:redstone', 5)], (label, 'hopper', disk['hopper_items'])
    assert disk['furnace_items'] == [
        (0, 'minecraft:obsidian', 9), (1, 'minecraft:coal', 7), (2, 'minecraft:iron_ingot', 1)
    ], (label, 'furnace', disk['furnace_items'])
    assert disk['furnace_recipes'] == (('minecraft:iron_ingot_from_smelting_raw_iron', 2),), (
        label, 'recipes', disk['furnace_recipes'])
    wanted_inventory = [
        (0, 'minecraft:stick', 1), (1, 'minecraft:apple', 2), (2, 'minecraft:diamond', 3)
    ]
    if changed:
        wanted_inventory.append((5, 'minecraft:iron_ingot', 4))
    assert disk['inventory'] == sorted(wanted_inventory), (label, 'inventory', disk['inventory'])
    wanted_ender = [(4, 'minecraft:lapis_lazuli', 9)]
    if changed:
        wanted_ender.append((6, 'minecraft:diamond', 2))
    assert disk['ender'] == sorted(wanted_ender), (label, 'ender', disk['ender'])
    assert disk['effects'] and disk['effects'][0][0] in ('minecraft:speed', 'speed'), (
        label, 'effects', disk['effects'])
    speed = disk['attributes'].get('minecraft:movement_speed')
    assert speed and ('p0deep:bonus', 0.2, 'add_multiplied_base') in speed[1], (
        label, 'attribute modifier', disk['attributes'])

    assert not actors['duplicates'], (label, 'duplicate UUIDs', actors['duplicates'])
    assert not actors['drops'], (label, 'unexpected drops', actors['drops'])
    assert set(actors['all_uuids']) >= {str(u) for u in EXPECTED_UUIDS}, (
        label, 'missing entities', actors['all_uuids'])
    assert len(actors['knots']) == 0, (label, 'leash knots must not be saved (noSave)', actors['knots'])

    boat = actors['boat']
    assert boat['id'] == 'minecraft:oak_boat' and boat['uuid'] == str(BOAT), (label, 'boat', boat)
    assert boat['riders'] == [str(BOAT_COW)], (label, 'boat riders', boat['riders'])
    assert actors['boat_cow']['parent'] == str(BOAT), (label, 'cow parent', actors['boat_cow'])
    assert actors['cow_post']['leash'] == FENCE, (label, 'post leash', actors['cow_post'])
    assert actors['cow_leashed']['leash'] == ('uuid', str(COW_HOLDER)), (
        label, 'entity leash', actors['cow_leashed'])
    assert actors['cow_leashed']['parent'] is None and actors['cow_holder']['parent'] is None
    assert actors['cart']['id'] == 'minecraft:chest_minecart', (label, 'cart', actors['cart'])
    assert actors['cart']['items'] == [(2, 'minecraft:emerald', 9), (8, 'minecraft:gold_ingot', 3)], (
        label, 'cart items', actors['cart']['items'])
    assert actors['boat']['parent'] is None and actors['cart']['parent'] is None
    assert actors['passenger_links'] == sorted([
        (str(BOAT), str(BOAT_COW)),
    ]), (label, 'passenger links', actors['passenger_links'])

    roots = set(actors['roots'])
    expected_roots = {str(BOAT), str(COW_POST), str(COW_HOLDER), str(COW_LEASHED), str(CART)}
    assert expected_roots <= roots, (label, 'missing root entities', expected_roots - roots)
    assert str(BOAT_COW) not in roots, (label, 'passenger duplicated as root entity')

    for key, expected in (
        ('boat', ROOT_POSITIONS[BOAT]), ('cow_post', ROOT_POSITIONS[COW_POST]),
        ('cow_holder', ROOT_POSITIONS[COW_HOLDER]), ('cow_leashed', ROOT_POSITIONS[COW_LEASHED]),
        ('cart', ROOT_POSITIONS[CART]),
    ):
        pos = actors[key]['pos']
        assert pos and all(abs(float(a) - b) < 0.35 for a, b in zip(pos, expected)), (
            label, key, 'position', pos, expected)
    return actors


def observed_summary(disk):
    """Fields that must stay identical across a cold Java/BAM writer switch."""
    out = {k: v for k, v in disk.items() if k not in ('rules', 'hopper_lock', 'furnace_xp', 'actors')}
    actors = disk['actors']
    out['actors'] = {k: v for k, v in actors.items() if k not in ('roots', 'all_uuids')}
    return out


def differences(left, right):
    return sorted(key for key in set(left) | set(right) if left.get(key) != right.get(key))


def run(args):
    if digest(BUNDLE) != BUNDLE_DIGEST or 'eula=true' not in (LOCAL / 'eula.txt').read_text().splitlines():
        raise RuntimeError('The accepted private Java reference is required')
    info = dict(binary=digest(args.exe), java=BUNDLE_DIGEST, first=args.first, records=[], problems=[])
    native = remote_bam if args.host else local_bam
    with TemporaryDirectory(dir=LOCAL, prefix='deep-save-') as temp:
        root = Path(temp)
        (root / 'eula.txt').symlink_to(LOCAL / 'eula.txt')
        save = root / f'seed{SEED}'
        other = 'bam' if args.first == 'java' else 'java'
        prior = None
        for i, name in enumerate((args.first, other, args.first)):
            server = _vanilla_run(root, SEED, 3, None, None, 3, 2) if name == 'java' else native(args, root, save)
            print('opening', name, i, flush=True)
            with server as (address, console), closing(Traveler(address)) as c:
                c.join(console, operator=True)
                if i == 0:
                    prepare(c, args.first)
                if i == 1:
                    change(c)
                c.settle(.6)
                if c.actors:
                    assert any(t == 'cow' for t in c.actors.values()), (i, 'missing live cow')
                print('live actors', sorted(set(c.actors.values())), flush=True)
            disk = observed_world(save)
            check_world(disk, f'leg {i} ({name})', changed=(i >= 1))
            if i == 0:
                # Fixture-specific fields whose NBT form differs on Java 26.4.1.
                if name == 'java':
                    assert disk['hopper_lock'] == 'minecraft:gold_ingot', disk['hopper_lock']
                else:
                    assert disk['hopper_lock'] == 'minecraft:gold_ingot', disk['hopper_lock']
                    assert disk['furnace_xp'] == 1.75, disk['furnace_xp']
            print('disk', name, 'chest', disk['chest_shulker'], 'furnace', disk['furnace_items'],
                  'players', len(disk['inventory']), flush=True)
            if prior is not None:
                altered = differences(observed_summary(prior['disk']), observed_summary(disk))
                expected = {'chest_items', 'ender', 'inventory'} if i == 1 else set()
                print('on disk', altered, flush=True)
                info['problems'].extend(f'{i} disk {k}' for k in sorted(set(altered) ^ expected))
            prior = dict(server=name, disk=disk)
            info['records'].append(prior)
            if disk['structures'] != ['References', 'starts']:
                info['problems'].append(f'{i} missing structure records: {disk["structures"]}')
            if disk['presets'] != ['minecraft:overworld', 'minecraft:the_end', 'minecraft:the_nether']:
                info['problems'].append(f'{i} incomplete dimension set')
            if not disk['inventory'] or not disk['ender'] or not disk['effects']:
                info['problems'].append(f'{i} empty player data')
    assert info['binary'] == digest(args.exe)
    with args.output.open('x') as out:
        json.dump(info, out, indent=2, sort_keys=True, default=lambda v: v.hex())
    if info['problems']:
        raise AssertionError(info['problems'])
    print('Deep save exchange preserved identity, links, inventories and positions across all legs')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--first', choices=('java', 'bam'), required=True)
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--host')
    args = parser.parse_args()
    if not __debug__ or args.output.exists():
        parser.error('Use assertions and a fresh output file')
    os.umask(0o077)
    run(args)
