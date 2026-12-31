#!/usr/bin/env python3
"""Exercise real piglin offers on a disposable peaceful Nether platform.

Use --reference or --host HOST with --trace --check. Initial inventory is
creative-seeded. The first exchange and denial checks use ordinary survival
packets. The first reward uses the untouched seed-34 named loot sequence.
Equipment timing and final pickup are observations.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from io import BytesIO
from time import monotonic
from types import SimpleNamespace
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_blazes import Watch, vector
from beichen_data import FULL
from beichen_dimensions import NETHER
from beichen_features import Explorer
from beichen_placements import Builder, require
from beichen_reference import write_test_operator
from protocol import read_var, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla

CHECK = SimpleNamespace(chest=(1, 154, 8))
ADULT = (4.5, 154., 8.5)
CHILD = (3.5, 154., 10.5)


def rewards():
    pool, = json.loads((FULL / 'data/loot_table/gameplay/piglin_bartering.json').read_text())['pools']
    result = {}
    for entry in pool['entries']:
        name = entry['name'].removeprefix('minecraft:')
        if name == 'book':
            name = 'enchanted_book'
        count = entry.get('modifier', {}).get('count', 1)
        result[name] = (count['min'], count['max']) if isinstance(count, dict) else (count, count)
    return result


class Trader(Watch):
    click = Builder.click
    inventory = Builder.inventory
    await_packet = Explorer.await_packet

    def __init__(self, endpoint, trace):
        super().__init__(endpoint, trace)
        data = json.loads((FULL / 'data/registries.json').read_text())
        self.kinds = {v['protocol_id']: k for k, v in data['minecraft:entity_type']['entries'].items()}
        self.items = {v['protocol_id']: k.removeprefix('minecraft:') for k, v in data['minecraft:item']['entries'].items()}
        self.ids = {v: k for k, v in self.items.items()}
        self.serial = json.loads((FULL / 'data/entity_data.json').read_text())['serializers']
        self.partners, self.gear = {}, {}
        self.offers, self.events_seen = [], []
        self.drops, self.rewards = {}, {}
        self.seq = 0

    def recv(self):
        kind, data = super().recv()
        if self.state != 'play' or self.world != NETHER:
            return kind, data
        if kind in (5, 19, 61):
            self.events_seen.append((kind, data))
        if kind not in (1, 102, 105):
            return kind, data
        src = BytesIO(data)
        eid = read_var(src.read)
        if kind == 1:
            src.read(16)
            species = self.kinds[read_var(src.read)]
            pos = struct.unpack('>ddd', src.read(24))
            if species == 'minecraft:piglin' and pos in (ADULT, CHILD):
                self.partners[pos] = eid
                self.gear[eid] = {}
            elif species == 'minecraft:item' and 0 <= pos[0] <= 10 and 153 <= pos[1] < 158:
                self.drops[eid] = (pos, vector(src))
        elif kind == 105 and eid in self.gear:
            while True:
                slot, = src.read(1)
                count = read_var(src.read)
                name = ''
                if count:
                    name = self.items[read_var(src.read)]
                    require(read_var(src.read) == read_var(src.read) == 0, 'Unexpected gear patch')
                if slot & 127 == 1:
                    self.offers.append((eid, name, count, self.elapsed()))
                self.gear[eid][slot & 127] = name
                if slot < 128:
                    break
            require(not src.read(), 'Trailing equipment')
        elif kind == 102 and eid in self.drops and eid not in self.rewards:
            while True:
                field, = src.read(1)
                if field == 255:
                    break
                codec = read_var(src.read)
                if field == 8:
                    require(codec == self.serial['ITEM_STACK'], 'Expected item metadata')
                    count = read_var(src.read)
                    name = self.items[read_var(src.read)]
                    self.rewards[eid] = (name, count, self.elapsed())
                    break
                if codec in (self.serial['BOOLEAN'], self.serial['BYTE']):
                    src.read(1)
                elif codec in (self.serial['INT'], self.serial['POSE']):
                    read_var(src.read)
                else:
                    raise ValueError(('Unknown item metadata', field, codec))
        return kind, data

    def seed(self):
        require(self.mode == 1, 'Creative kit required')
        for slot, name in enumerate(('gold_ingot', 'iron_ingot')):
            self.send(57, struct.pack('>h', 36 + slot) + var(5) + var(self.ids[name]) + bytes(2))
        self.send(13)

    def counts(self):
        first, second = self.inventory(CHECK)[:2]
        require(first[0] == self.ids['gold_ingot'] and second[0] == self.ids['iron_ingot'], 'Wrong player slots')
        return [first[1], second[1]]

    def offer(self, target, slot):
        self.send(54, struct.pack('>h', slot))
        self.send(26, var(self.partners[target]) + bytes.fromhex('00 29335fff9996 00'))
        self.send(13)


def capture(endpoint, console, trace):
    with closing(Trader(endpoint, trace)) as c:
        c.login()
        c.phase('login')
        if console:
            console(f'op {PROBE}')
        c.visit((NETHER, 2, 154, 8), console)
        c.issue('gamerule minecraft:spawn_mobs false')
        c.issue('difficulty peaceful')
        c.issue('fill -2 153 3 11 153 14 nether_bricks')
        c.issue('setblock 1 154 8 chest')
        for x, z in ((5, 8), (4, 7), (4, 9), (3, 8)):
            c.issue(f'setblock {x} 154 {z} glass')
        c.issue('summon minecraft:piglin 4.5 154 8.5 {Tags:["trader"],PersistenceRequired:1b,'
                'equipment:{mainhand:{id:"minecraft:golden_sword",count:1},head:{id:"minecraft:golden_helmet",count:1}}}')
        c.issue('summon minecraft:piglin 3.5 154 10.5 {Tags:["small"],PersistenceRequired:1b,IsBaby:1b,NoAI:1b}')
        c.wait(lambda: len(c.partners) == 2, 'Pairing piglins')
        c.settle(.5)
        adult = c.partners[ADULT]
        c.seed()
        rows = {'before': c.counts(), 'initial': c.gear[adult].copy()}
        c.switch(0)
        c.offer(ADULT, 1)
        c.offer(CHILD, 0)
        rows['denied'] = c.counts()
        c.offers.clear()
        c.start = monotonic()
        c.offer(ADULT, 0)
        c.offer(ADULT, 0)
        rows['busy'] = c.counts()
        print('Survival', rows, c.offers, flush=True)
        c.wait(lambda: bool(c.rewards), 'Missing payment', seconds=18)
        c.settle(.4)
        rows['offhand'] = [[who == adult, name, count] for who, name, count, _ in c.offers]
        rows['ending'] = c.gear[adult].copy()
        rows['loot'] = []
        for eid, (name, count, elapsed) in c.rewards.items():
            pos, speed = c.drops[eid]
            rows['loot'].append(dict(name=name, count=count, pos=pos, motion=speed, seconds=elapsed))
        print('Payment', rows['loot'], c.offers, flush=True)
        c.switch(1)
        c.issue('clear ' + PROBE)
        c.seed()
        c.offers.clear()
        c.offer(ADULT, 0)
        rows['creative'] = c.counts()
        c.settle(.3)
        rows['creative_offhand'] = [[who == adult, name, count] for who, name, count, _ in c.offers]
        return rows

def main():
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--reference', action='store_true')
    source.add_argument('--host')
    parser.add_argument('--trace', action='store_true')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not __debug__ or (args.workers and not args.host):
        parser.error('Use assertions. --workers requires --host.')
    if not args.reference and (not args.host.strip() or args.host.startswith('-')):
        parser.error('Invalid host')
    kind = 'java' if args.reference else 'arm64'
    binary = digest(REPORT.parent / 'bam-arm64') if args.host else None
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'barter-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Incomplete barter check\n')
    with path.with_suffix('.txt').open('w') if args.trace else nullcontext() as log:
        if args.reference:
            with vanilla(distance=2) as (endpoint, console):
                rows = capture(endpoint, console, log)
        else:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(args.host, 'vanilla', 4, 2, full=True, reuse=work, workers=args.workers) as endpoint:
                    rows = capture(endpoint, None, log)
            require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM binary changed')
    summary = dict(endpoint=kind, source=BUNDLE_DIGEST, binary=binary, rows=rows)
    pending.write_text(json.dumps(summary, indent=2) + '\n')
    pending.replace(path)
    print(json.dumps(summary, indent=2))
    if args.check:
        check(json.loads(path.read_text())['rows'])


def check(rows):
    require(rows['before'] == rows['denied'] == [5, 5], 'Denied trade consumed items')
    require(rows['busy'] == [4, 5], 'Expected one ingot spent')
    require(rows['offhand'] == [[True, 'gold_ingot', 1], [True, '', 0]], 'Trade offhand sequence')
    require(rows['creative'] == [5, 5] and rows['creative_offhand'] == [[True, 'gold_ingot', 1]], 'Creative trade')
    for slot, name in ((0, 'golden_sword'), (5, 'golden_helmet')):
        require(rows['initial'].get(str(slot)) == name and rows['ending'].get(str(slot)) == name, 'Lost gear')
    loot, = rows['loot']
    lo, hi = rewards()[loot['name']]
    require(lo <= loot['count'] <= hi, ('Bad barter quantity', loot))
    require((loot['name'], loot['count']) == ('crying_obsidian', 2), 'Seed 34 first reward')
    vx, vy, vz = loot['motion']
    speed = (vx * vx + vy * vy + vz * vz) ** .5
    require(vx < 0 and vy > 0 and abs(speed - .3) < .002, ('Payment trajectory', loot))
    require(abs(loot['pos'][1] - 155.49) < .2, ('Payment launch height', loot))


if __name__ == '__main__':
    main()
