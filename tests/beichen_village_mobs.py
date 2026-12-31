#!/usr/bin/env python3
"""Check village residents in closed 779 structure visits and actual wire metadata.

Use beichen_structures.py to record the villages first. The public test
fixture reads operator-local templates and never exports those files.
No assumptions about the order in which clients first see a resident.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import cache
from hashlib import md5
from io import BytesIO
from pathlib import PurePosixPath
import gzip
import struct

from anvil import _EntityNBT
from beichen_bastion_mobs import ROTATIONS, registry
from beichen_data import FULL
from beichen_placements import require
from beichen_structures import REPORT, read_capture, window
from protocol import read_var


SITES = ('village-plains', 'village-snowy', 'village-taiga')
MASK = 2**64 - 1


def mix(value):
    value &= MASK
    value = ((value ^ (value >> 30)) * 0xbf58476d1ce4e5b9) & MASK
    value = ((value ^ (value >> 27)) * 0x94d049bb133111eb) & MASK
    return value ^ (value >> 31)


def rotate(n, width):
    n &= MASK
    return (n << width) & MASK | (n >> (64 - width))


def sequence(a, b):
    while True:
        yield (rotate(a + b, 17) + a) & MASK
        b ^= a
        a = rotate(a, 49) ^ b ^ ((b << 21) & MASK)
        b = rotate(b, 28)


def random_stream(seed, cx, cz):
    base = seed ^ 7640891576956012809
    world = sequence(mix(base), mix(base - 7046029254386353131))
    label = md5(b'minecraft:worldgen_region_random', usedforsecurity=False).digest()
    p, q = struct.unpack('>QQ', label)
    named = sequence(next(world) ^ p, next(world) ^ q)
    source = (16 * cx * 3129871 + 2**31) % 2**32 - 2**31
    source ^= 16 * cz * 116129781
    salt = (source * source * 42317861 + source * 11 + 2**63) % 2**64 - 2**63
    return sequence(next(named) ^ ((salt >> 16) & MASK), next(named))


def pick(rng, count):
    while True:
        n = (next(rng) & 0xffffffff) * count
        if n & 0xffffffff >= 2**32 % count:
            return n >> 32


def bonus(tag):
    values = [m['amount'] for a in tag.get('attributes', []) if a['id'] == 'minecraft:follow_range'
              for m in a.get('modifiers', []) if m['id'] == 'minecraft:random_spawn_bonus']
    require(len(values) <= 1, 'Duplicate spawn bonus')
    return values[0] if values else None


@cache
def residents(template):
    require(template.startswith('minecraft:village/'), 'Unexpected piece type')
    relative = PurePosixPath(template.split(':', 1)[1] + '.nbt')
    require(not relative.is_absolute() and '..' not in relative.parts, 'Invalid local path')
    path = FULL / 'worldgen/structure' / relative
    require(path.is_file() and not path.is_symlink(), 'Missing village piece')
    with gzip.open(path, 'rb') as raw:
        return _EntityNBT(raw.read(1 << 20)).root()['entities']


def pieces(record):
    by_owner = defaultdict(list)
    visible = window(record['center'], 2)
    for start in record['records']:
        if not start['kind'].startswith('minecraft:village_'):
            continue
        for piece in start['parts']:
            if not piece.get('template'):
                continue
            for entry in residents(piece['template']):
                x, _, z = entry['blockPos']
                for _ in range(ROTATIONS.index(piece['rotation'])):
                    x, z = -z, x
                cp = (piece['PosX'] + x) // 16, (piece['PosZ'] + z) // 16
                if cp in visible:
                    by_owner[cp].append(entry['nbt'])
    return by_owner


def traits(tag, rng):
    kind = tag['id'].split(':', 1)[1]
    expected = {}
    if kind in ('pig', 'cow'):
        pick(rng, 1)
        sounds = ('big', 'classic', 'mini') if kind == 'pig' else ('classic', 'moody')
        expected['sound_variant'] = 'minecraft:' + sounds[pick(rng, len(sounds))]
    elif kind == 'horse':
        expected['Variant'] = pick(rng, 7) + 256 * pick(rng, 5)
        for _ in range(8):
            next(rng)
    elif kind == 'villager':
        expected['type'] = tag['VillagerData']['type']
        expected['nitwit'] = tag['VillagerData']['profession'] == 'minecraft:nitwit'
        expected['baby'] = tag['Age'] < 0
    elif kind == 'iron_golem':
        expected['PlayerCreated'] = 0
    else:
        require(kind == 'cat', ('Unmeasured village species', kind))
    value = bonus(tag)
    if value is None:
        value = .11485000000000001 * ((next(rng) >> 11) - (next(rng) >> 11)) / 2**53
    expected['LeftHanded'] = int((next(rng) >> 40) / 2**24 < .05)
    if kind == 'cat':
        coats = ('all_black', 'black', 'british_shorthair', 'calico', 'jellie', 'persian',
                 'ragdoll', 'red', 'siamese', 'tabby', 'white')
        expected['variant'] = 'minecraft:' + coats[pick(rng, len(coats))]
        expected['sound_variant'] = ('minecraft:classic', 'minecraft:royal')[pick(rng, 2)]
    return (tag['id'], value), expected


def expect(ref):
    wanted = []
    for (x, z), tags in pieces(ref).items():
        rng = random_stream(ref['seed'], x, z)
        for tag in tags:
            wanted.append(traits(tag, rng))
    require(wanted, 'No residents in the recorded view')
    return wanted


def observed(m, fields):
    result = {k: m.get(k) for k in fields}
    if m['id'] == 'minecraft:villager':
        data = m['VillagerData']
        result.update(type=data['type'], nitwit=data['profession'] == 'minecraft:nitwit', baby=m['Age'] < 0)
        require(m['CanPickUpLoot'] and not m['PersistenceRequired'], 'Incorrect villager flags')
        require(data['level'] == 1, 'Wrong new villager level')
    else:
        require(m['PersistenceRequired'], ('Unexpected nonresident', m['id']))
    return result


def profile(src):
    """Decode the first living metadata packet. Unsent values are defaults."""
    data = dict(type='minecraft:plains', profession='minecraft:none', level=1)
    baby = finalized = False
    while True:
        idx, = src.read(1)
        if idx == 255:
            break
        codec = read_var(src.read)
        if codec in (0, 8):
            flag = bool(src.read(1)[0])
            if idx == 16:
                baby = flag
            if idx == 20:
                finalized = flag
        elif codec in (1, 20):
            read_var(src.read)
        elif codec == 3:
            src.read(4)
        elif codec == 18 and idx == 19:
            data = dict(type=registry('villager_type')[read_var(src.read)],
                        profession=registry('villager_profession')[read_var(src.read)], level=read_var(src.read))
        else:
            raise ValueError(('Unexpected villager metadata', idx, codec))
    return data, baby, finalized


def wire(site, label, villagers):
    pairs, first = {}, {}
    with (REPORT / f'area-{site}-{label}.txt').open() as stream:
        for row in stream:
            if not row.startswith(('play 01', 'play 66')):
                continue
            src = BytesIO(bytes.fromhex(row.split()[1]))
            pid, eid = read_var(src.read), read_var(src.read)
            if pid == 1:
                uid = src.read(16)
                if uid in villagers:
                    require(registry('entity_type')[read_var(src.read)] == 'minecraft:villager', 'Wrong wire identity')
                    pairs[eid] = uid
            elif eid in pairs and eid not in first:
                info, baby, done = profile(src)
                saved = villagers[pairs[eid]]
                require(done and baby == (saved['Age'] < 0), ('Missing finalization or wrong age', info))
                require(info['type'] == saved['VillagerData']['type'], ('Wrong clothing', info))
                require((info['profession'] == 'minecraft:nitwit') ==
                        (saved['VillagerData']['profession'] == 'minecraft:nitwit'), 'Wrong villager profession')
                first[eid] = info
    require(first.keys() == pairs.keys(), 'Missing villager metadata')
    return len(first)


def check(site, arm):
    ref = read_capture('area-' + site)
    source = read_capture('area-' + site + '-arm64') if arm else ref
    for field in ('seed', 'center', 'world'):
        require(source[field] == ref[field], ('Different view', field))
    wanted = expect(ref)
    actual = defaultdict(list)
    for mob in source['entities']:
        if mob['id'] in ('minecraft:villager', 'minecraft:iron_golem') or mob.get('PersistenceRequired'):
            actual[(mob['id'], bonus(mob))].append(mob)
    villagers, types = {}, Counter()
    for key, fields in wanted:
        options = actual[key]
        target = next((m for m in options if observed(m, fields) == fields), None)
        require(target is not None, ('Missing resident', site, key, fields, [observed(m, fields) for m in options]))
        options.remove(target)
        types[target['id'].split(':')[-1]] += 1
        if target['id'] == 'minecraft:villager':
            require(target['UUID'] not in villagers, 'Duplicate resident')
            villagers[target['UUID']] = target
    require(not any(actual.values()), ('Unexpected permanent residents', site))
    label = 'arm64' if arm else 'java'
    seen = wire(site, label, villagers)
    print(site, label, dict(types), 'wire villagers', seen, flush=True)
    return seen


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--arm64', action='store_true')
    cli.add_argument('sites', nargs='*')
    args = cli.parse_args()
    sites = args.sites or SITES
    require(all(site in SITES for site in sites), 'Unknown village')
    for arm in ([False, True] if args.arm64 else [False]):
        count = sum(check(site, arm) for site in sites)
        if set(sites) == set(SITES):
            require(count > 0, 'No villager tracking packets')
