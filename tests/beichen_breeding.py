#!/usr/bin/env python3
"""Exercise actual survival feeding, family metadata, XP and growth.

Use --reference or --host HOST with --trace on a disposable instance.
The pens constrain distance and only deterministic inheritance cases are
checked. AI latency, orb count, XP amount and exact ages are observations.
"""
from argparse import ArgumentParser
from contextlib import closing, ExitStack
from io import BytesIO
from time import monotonic
from types import SimpleNamespace
import json
import re
import struct

from anvil import _Nbt
from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_mobs import Farmer, GUEST, HerdData, survival, travel
from beichen_placements import require
from beichen_reference import write_test_operator
from protocol import read_var, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from travel import command


class FarmData(HerdData):
    def __init__(self):
        super().__init__()
        entries = json.loads((FULL / 'data/registries.json').read_text())['minecraft:entity_type']['entries']
        self.species = {entries['minecraft:' + k]['protocol_id']: k for k in ('cow', 'sheep', 'experience_orb')}


def age_message(data):
    n = _Nbt(data)
    tag = n.value(n.number(1))
    if isinstance(tag, dict) and tag.get('translate', '').startswith('commands.data.entity.'):
        value = tag['with'][-1]
        text = json.dumps(value, default=lambda _: None)
    else:
        text = json.dumps(tag, default=lambda _: None)
        if 'following entity data' not in text:
            return None
        text = text.split('following entity data')[-1]
    matches = re.findall(r'(?<![\da-f])-?\d{1,6}(?![\da-f])', text)
    return int(matches[-1]) if matches else None


class Keeper(Farmer):
    def __init__(self, *args):
        super().__init__(*args)
        self.family, self.orbs, self.grown = {}, set(), set()

    def track(self, kind, data):
        src = BytesIO(data)
        if kind == 1:
            eid, uid, typ = read_var(src.read), src.read(16), read_var(src.read)
            x, y, z = struct.unpack('>ddd', src.read(24))
            species = self.reg.species.get(typ)
            if not species or not (0 <= x < 10 and 159 <= y < 164 and 0 <= z < 16):
                return
            if species == 'experience_orb':
                self.orbs.add(eid)
                return
            require(eid not in self.family and uid not in [v[1] for v in self.family.values()], 'Duplicate resident')
            self.family[eid] = (species, uid)
            self.fields[eid] = {16: 0, 18: 0 if species == 'sheep' else 1}
        elif kind == 102:
            eid = read_var(src.read)
            if eid not in self.family:
                return
            fields = self.fields[eid]
            codecs = self.reg.serial
            while True:
                idx, = src.read(1)
                if idx == 255:
                    break
                codec = read_var(src.read)
                if codec in (codecs['BOOLEAN'], codecs['BYTE']):
                    value = src.read(1)[0]
                elif codec in (codecs['INT'], codecs['POSE'], codecs['COW_VARIANT'], codecs['COW_SOUND_VARIANT']):
                    value = read_var(src.read)
                elif codec == codecs['FLOAT']:
                    src.read(4)
                    continue
                else:
                    raise ValueError(('Unexpected family metadata', idx, codec))
                if idx == 16:
                    require(codec == codecs['BOOLEAN'], 'Incorrect baby field')
                    if fields[idx] and not value:
                        self.grown.add(eid)
                if idx == 18:
                    expect = 'BYTE' if self.family[eid][0] == 'sheep' else 'COW_VARIANT'
                    require(codec == codecs[expect], ('Incorrect species field', expect))
                if idx in fields:
                    fields[idx] = value
            require(not src.read(), 'Trailing metadata')
        elif kind == 35:
            eid, ev = struct.unpack('>ib', data)
            if eid in self.family and ev == 18:
                self.hearts.append(eid)
        elif kind == 79:
            for _ in range(read_var(src.read)):
                eid = read_var(src.read)
                require(eid not in self.family, ('Unexpected pen removal', self.name, eid))

    def age_of(self, tag):
        self.events_seen.clear()
        command(self, f'data get entity @e[tag={tag},limit=1] Age')
        self.send(13)
        return age_message(self.await_packet(125, lambda p: age_message(p) is not None, seconds=8))

    def feed(self, eid):
        require(self.mode == 0, 'Expected survival feeding')
        self.send(54, struct.pack('>h', 0))
        self.send(26, var(eid) + bytes.fromhex('00 29335fff9996 00'))
        self.send(13)


def summon(a, b, species, z, tag, settings, baby, variant):
    prior = set(a.family)
    a.issue(f'summon minecraft:{species} 5.5 160 {z + .5} '
            f'{{PersistenceRequired:1b,Tags:["{tag}"],{settings}}}')
    a.wait(lambda: set(a.family) != prior, ('Summon', tag))
    eid, = set(a.family) - prior
    for c in (a, b):
        c.wait(lambda: c.fields.get(eid) == {16: baby, 18: variant}, ('Pairing', tag, variant))
    require(a.family[eid] == b.family[eid], ('Identity', tag))
    return eid


def breed(a, b, species, z):
    chest = SimpleNamespace(chest=(2, 161, z))
    travel(a, a, (3.5, 161., float(z)))
    settings = [('Color:14b', 14), ('Color:11b', 11)] if species == 'sheep' else [('variant:"minecraft:warm"', 2)] * 2
    parents = [summon(a, b, species, z - 1 + i, f'bam_{species}_{i}', nbt, 0, v)
               for i, (nbt, v) in enumerate(settings)]
    before = set(a.family)
    old = [set(c.orbs) for c in (a, b)]
    start = a.inventory(chest)[0]
    for eid in parents:
        a.feed(eid)
        for c in (a, b):
            c.wait(lambda: eid in c.hearts, ('No feeding event', species, eid))
    began = monotonic()
    a.wait(lambda: set(a.family) != before, ('No offspring', species), timeout=18)
    elapsed = round(monotonic() - began, 2)
    child, = set(a.family) - before
    for c in (a, b):
        c.wait(lambda: c.fields.get(child, {}).get(16) == 1, ('Missing baby', species))
        c.phase('new ' + species)
    require(a.family[child] == b.family[child] and a.family[child][0] == species, 'Offspring mismatch')
    ages = [a.age_of(f'bam_{species}_{i}') for i in range(2)]
    a.feed(parents[0])
    end = a.inventory(chest)[0]
    row = dict(parent_ages=ages, seconds=elapsed, food=start[1] - end[1],
               inherited=[c.fields[child][18] for c in (a, b)],
               xp=[len(c.orbs - prev) for c, prev in zip((a, b), old)])
    print(species, row, flush=True)
    return row


def capture(endpoint, console, traces, reg):
    with closing(Keeper(endpoint, traces[0], console, reg, PROBE)) as a:
        a.login()
        a.phase('login')
        if console:
            console(f'op {PROBE}')
        a.warp(3, 163, 4)
        a.issue('fill 0 159 0 10 159 15 stone')
        a.issue('fill 1 160 1 3 160 14 stone')
        for z in (4, 9, 13):
            a.issue(f'fill 4 160 {z-2} 6 162 {z+1} stone')
            a.issue(f'fill 5 160 {z-1} 5 161 {z} air')
            a.issue(f'fill 4 161 {z-1} 4 161 {z} air')
            a.issue(f'setblock 2 161 {z} chest')
        travel(a, a, (3.5, 161., 4.))
        a.kit([('wheat', 12)])
        require(a.inventory(SimpleNamespace(chest=(2, 161, 4)))[0] == [reg.items['wheat']['id'], 12, 0], 'Missing food')
        with closing(Keeper(endpoint, traces[1], console, reg, GUEST)) as b:
            b.login()
            b.phase('observer')
            travel(a, b, (1.5, 161., 6.5))
            survival(a, a)
            survival(a, b)
            rows = {species: breed(a, b, species, z) for species, z in [('sheep', 4), ('cow', 9)]}
            travel(a, a, (3.5, 161., 13.))
            young = summon(a, b, 'sheep', 13, 'bam_growth', 'Color:4b,Age:-80,NoAI:1b', 1, 4)
            for c in (a, b):
                c.wait(lambda: young in c.grown, 'No natural growth metadata', timeout=14)
                require(c.fields[young] == {16: 0, 18: 4}, 'Maturity changed fleece')
            rows['mature_age'] = a.age_of('bam_growth')
            rows['residents'] = [len(a.family), len(b.family)]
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
    reg = FarmData()
    kind = 'java' if args.reference else 'arm64'
    binary = digest(REPORT.parent / 'bam-arm64') if args.host else None
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'breeding-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Incomplete breeding check\n')
    with ExitStack() as streams:
        logs = [streams.enter_context((REPORT / f'breeding-{kind}{label}.txt').open('w')) if args.trace else None
                for label in ('', '-observer')]
        if args.reference:
            with vanilla(distance=2) as (endpoint, console):
                rows = capture(endpoint, console, logs, reg)
        else:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(args.host, 'flat', 4, 2, full=True, reuse=work, workers=args.workers) as endpoint:
                    rows = capture(endpoint, None, logs, reg)
            require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM binary changed')
    summary = dict(endpoint=kind, source=BUNDLE_DIGEST, binary=binary, rows=rows)
    pending.write_text(json.dumps(summary, indent=2) + '\n')
    pending.replace(path)
    print(json.dumps(summary, indent=2))
    if args.check:
        for species, expected in [('sheep', 10), ('cow', 2)]:
            row = rows[species]
            require(row['food'] == 2 and row['inherited'] == [expected] * 2, (species, row))
            require(all(0 < age <= 6000 for age in row['parent_ages']), ('Cooldown', species, row))
            require(all(row['xp']), ('XP', species, row))
        require(rows['mature_age'] == 0 and rows['residents'] == [7, 7], rows)


if __name__ == '__main__':
    main()
