#!/usr/bin/env python3
"""Check a stopped bastion visit and its clientbound packets, entirely offline.

Use beichen_structures.py to record the four Java sites. Run this script
alone to validate those controls, then with --arm64 to compare the native
recordings. Each site's Java piece order and the private 779 templates
determine its original residents. Wild arrivals are counted separately.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import cache
from io import BytesIO
import gzip
import json
import struct

from anvil import _EntityNBT
from beichen import REPORT
from beichen_blazes import vector
from beichen_data import FULL
from beichen_reference import read_capture
from protocol import read_var, window

SITES = {'treasure': 23, 'housing': 18, 'stables': 21, 'bridge': 21}
ARMS = ('head', 'chest', 'legs', 'feet')
GOLD = ('helmet', 'chestplate', 'leggings', 'boots')
SLOTS = ('mainhand', 'offhand', 'feet', 'legs', 'chest', 'head', 'body', 'saddle')
ROTATIONS = ('NONE', 'CLOCKWISE_90', 'CLOCKWISE_180', 'COUNTERCLOCKWISE_90')


class Legacy:
    """The Java random draw widths used by Nether generation."""

    def __init__(self, seed):
        self.state = (seed ^ 25214903917) & (2**48 - 1)

    def draw(self, bits):
        self.state = (self.state * 25214903917 + 11) & (2**48 - 1)
        return self.state >> (48 - bits)

    def long(self):
        return (signed(self.draw(32), 32) << 32) + signed(self.draw(32), 32)

    def single(self):
        return self.draw(24) / 2**24

    def double(self):
        return (self.draw(26) * 2**27 + self.draw(27)) / 2**53


def signed(value, bits):
    half = 1 << (bits - 1)
    return (value + half) % (2 * half) - half


def region(seed, cx, cz):
    name = 0
    for c in 'minecraft:worldgen_region_random':
        name = signed(name * 31 + ord(c), 32)
    factory = Legacy(Legacy(seed).long() ^ name).long()
    pos = signed(cx * 16 * 3129871, 32) ^ (cz * 16 * 116129781)
    return Legacy(factory ^ (signed(pos * pos * 42317861 + pos * 11, 64) >> 16))


@cache
def local_template(name):
    assert name in ('sword_piglin', 'crossbow_piglin')
    path = FULL / 'worldgen/structure/bastion/mobs' / (name + '.nbt')
    assert path.is_file() and not path.is_symlink()
    with gzip.open(path, 'rb') as f:
        entry, = _EntityNBT(f.read(1048577)).root()['entities']
    assert entry['nbt']['id'] == 'minecraft:piglin'
    return entry['pos'], entry['nbt']['equipment']['mainhand']['id']


def expected(record):
    """Advance only for mobs permitted on Peaceful. Keep original piece order."""
    groups = defaultdict(list)
    visible = window(record['center'], 2)
    for start in record['records']:
        for piece in start['parts']:
            name = piece.get('template', '').split('/')[-1]
            if name not in ('sword_piglin', 'crossbow_piglin'):
                continue
            (x, y, z), hand = local_template(name)
            turns = ROTATIONS.index(piece['rotation'])
            for _ in range(turns):
                x, z = 1 - z, x
            at = (piece['PosX'] + x, piece['PosY'] + y, piece['PosZ'] + z)
            cp = int(at[0] // 16), int(at[2] // 16)
            if cp in visible:
                groups[cp].append((hand, at, turns))
    results = {}
    for cp, rows in groups.items():
        roll = region(record['seed'], *cp)
        for hand, at, turns in rows:
            # One bounded draw for hunt memory, then armour and one
            # equipment roll for each occupied slot, including mainhand.
            while roll.draw(31) >= 2**31 - 2**31 % 1801:
                pass
            gear = {'mainhand': hand}
            for slot, kind in zip(ARMS, GOLD):
                if roll.single() < .1:
                    gear[slot] = 'minecraft:golden_' + kind
            for _ in gear:
                roll.single()
            bonus = .11485000000000001 * (roll.double() - roll.double())
            assert bonus not in results
            results[bonus] = gear, at, turns, roll.single() < .05
    return results


@cache
def registry(name):
    entries = json.loads((FULL / 'data/registries.json').read_text())['minecraft:' + name]['entries']
    return {entry['protocol_id']: key for key, entry in entries.items()}


def observed_equipment(src):
    gear = {}
    while True:
        field, = src.read(1)
        slot = SLOTS[field & 127]
        assert slot not in gear
        count = read_var(src.read)
        if count:
            assert count == 1
            gear[slot] = registry('item')[read_var(src.read)]
            assert read_var(src.read) == read_var(src.read) == 0
        if not field & 128:
            break
    assert not src.read()
    return gear


def wire(path, residents):
    """Compare first tracking packets. Timing can change the visible subset."""
    paired, equipped, anchors, yaws = {}, set(), 0, 0
    with path.open() as trace:
        for line in trace:
            if not line.startswith(('play 01', 'play 69')):
                continue
            src = BytesIO(bytes.fromhex(line.split()[1]))
            packet, eid = read_var(src.read), read_var(src.read)
            if packet == 1:
                uid = src.read(16)
                if uid not in residents or eid in paired:
                    continue
                assert registry('entity_type')[read_var(src.read)] == 'minecraft:piglin'
                x, _, z = struct.unpack('>ddd', src.read(24))
                vector(src)
                _, yaw, _ = src.read(3)
                assert read_var(src.read) == 0 and not src.read()
                gear, at, turns, _ = residents[uid]
                paired[eid] = gear
                anchors += int((x, z) == (at[0], at[2]))
                yaws += int(yaw == turns * 64)
            elif eid in paired and eid not in equipped:
                gear = observed_equipment(src)
                assert gear == paired[eid], (eid, gear, paired[eid])
                equipped.add(eid)
    assert paired.keys() == equipped, ('Unpaired or missing equipment', len(paired), len(equipped))
    return dict(visible=len(paired), equipment=len(equipped), original_xz=anchors, original_yaw=yaws)


def check(key, arm):
    ref = read_capture('area-' + key)
    plan = expected(ref)
    assert len(plan) == SITES[key], (key, len(plan))
    data = read_capture('area-' + key + '-arm64') if arm else ref
    assert (data['seed'], data['center'], data['world']) == (ref['seed'], ref['center'], ref['world'])
    endpoint = 'arm64' if arm else 'java'
    residents, totals = {}, Counter()
    for m in data['entities']:
        assert m['id'] not in ('minecraft:hoglin', 'minecraft:piglin_brute')
        if m['id'] != 'minecraft:piglin':
            continue
        if not m.get('CannotHunt') and not m.get('PersistenceRequired'):
            totals['wild'] += 1
            continue
        assert m.get('PersistenceRequired') and m.get('CannotHunt') and m.get('CanPickUpLoot')
        assert not m.get('IsBaby')
        bonus, = [mod['amount'] for attr in m['attributes'] if attr['id'] == 'minecraft:follow_range'
                  for mod in attr['modifiers'] if mod['id'] == 'minecraft:random_spawn_bonus']
        assert bonus in plan, (key, 'unexpected bonus', bonus)
        gear, at, turns, left = plan.pop(bonus)
        actual = {slot: item['id'] for slot, item in m.get('equipment', {}).items()}
        assert actual == gear and bool(m['LeftHanded']) == left, (key, at, gear, actual)
        assert m['UUID'] not in residents
        residents[m['UUID']] = gear, at, turns, left
        totals[gear['mainhand'].split(':')[-1]] += 1
        totals['armour_pieces'] += len(gear) - 1
    assert not plan, (key, 'missing residents', list(plan.values()))
    packets = wire(REPORT / f'area-{key}-{endpoint}.txt', residents)
    print(key, endpoint, len(residents), dict(totals), packets, flush=True)
    return packets


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--arm64', action='store_true')
    parser.add_argument('sites', nargs='*', help='Select treasure, housing, stables or bridge')
    args = parser.parse_args()
    sites = args.sites or list(SITES)
    for arm in ([False, True] if args.arm64 else [False]):
        total = Counter()
        for site in sites:
            assert site in SITES
            total.update(check(site, arm))
        if set(sites) == set(SITES):
            # The high viewing platform can miss a whole site. The complete
            # recording set must still verify actual tracking packets.
            assert total['visible'] and total['original_xz'] and total['original_yaw'], total
