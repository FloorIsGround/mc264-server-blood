#!/usr/bin/env python3
"""Measure mob melee mitigation, source packets, and intact equipment drops.

Use --reference or --host HOST for an isolated protocol 779 recording. A
stationary zombie is the credited source of controlled /damage commands.
The player equips and raises a real shield, then turns away. Run
--replay TRACE --check to verify the feedback in a saved packet stream.
The native tests cover an autonomous attack and exact shield timing.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from io import BytesIO
from math import isfinite
from pathlib import Path
from time import sleep
from types import SimpleNamespace
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_mining import Miner, MiningData
from beichen_placements import require
from beichen_reference import write_test_operator
from protocol import block, read_var, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla

PEN = SimpleNamespace(chest=(0, 160, 0), x=1, z=1)
TARGET = '@e[type=minecraft:zombie,tag=bam_guard,limit=1]'


class Feedback:
    """Interpret packet cues in either a live capture or an existing trace."""
    def __init__(self, reg):
        self.reg = reg
        entries = json.loads((FULL / 'data/registries.json').read_text())['minecraft:sound_event']['entries']
        self.sound = entries['minecraft:item.shield.block']['protocol_id']
        self.eid = None
        self.last_hp = 20.
        self.last_wear = {}
        self.rows = dict(order=[], angles=[], shield_events=[], block_sounds=[], pitch_ok=[], explicit_positions=[])

    def add(self, kind, data):
        rows = self.rows
        order = rows['order']
        src = BytesIO(data)
        if kind == 51:
            self.eid = struct.unpack_from('>i', data)[0]
        elif kind == 26 and read_var(src.read) == self.eid:
            for _ in range(3):
                read_var(src.read)
            location = src.read()
            require(location == bytes(1) or (len(location) == 25 and location[0] == 1), 'Bad damage position')
            rows['explicit_positions'].append(bool(location[0]))
            order.append('damage')
        elif kind == 44 and read_var(src.read) == self.eid:
            angle, = struct.unpack('>f', src.read())
            require(isfinite(angle), 'Non-finite hurt angle')
            rows['angles'].append(round(angle, 3))
            order.append('hurt')
        elif kind == 35:
            eid, event = struct.unpack('>ib', data)
            if eid == self.eid and event in (29, 30):
                rows['shield_events'].append(event)
        elif kind == 120:
            holder = read_var(src.read)
            if holder:
                if holder != self.sound + 1:
                    return
            else:
                if src.read(read_var(src.read)) != b'minecraft:item.shield.block':
                    return
                if src.read(1) == b'\\1':
                    src.read(4)
            group = read_var(src.read)
            x, y, z, volume, pitch, _ = struct.unpack('>iiiffq', src.read())
            rows['block_sounds'].append([group, x, y, z, volume])
            # The stock pitch and random seed can vary between runs.
            rows['pitch_ok'].append(.8 <= pitch <= 1.2)
            order.append('sound')
        elif kind == 21 and read_var(src.read) == 0:
            read_var(src.read)
            slot, = struct.unpack('>h', src.read(2))
            if slot in (6, 36):
                item, count, damage = self.reg.stack(src)
                label = 'shield' if slot == 36 else 'iron_chestplate'
                if item == self.reg.items[label]['id'] and count == 1 and damage > self.last_wear.get(slot, 0):
                    self.last_wear[slot] = damage
                    order.append('shield' if slot == 36 else 'plate')
        elif kind == 107:
            hp = struct.unpack_from('>f', data)[0]
            if hp < self.last_hp:
                order.append('health')
            self.last_hp = hp


def check_feedback(rows):
    order = ['sound', 'shield'] + ['damage', 'hurt', 'plate', 'health'] * 3
    expected = dict(order=order, angles=[270.] * 3, shield_events=[], block_sounds=[[7, 12, 1280, 4, 1.]],
                    pitch_ok=[True], explicit_positions=[False] * 3)
    require(rows == expected, ('Unexpected mob feedback', rows, expected))


def replay(path, reg):
    feedback = Feedback(reg)
    with path.open('rb') as trace:
        for line in trace:
            if not line.startswith(b'play '):
                continue
            # These seven packet IDs are all single-byte varints. Skip terrain.
            kind = int(line[5:7], 16)
            if kind in (21, 26, 35, 44, 51, 107, 120):
                feedback.add(kind, bytes.fromhex(line[7:].decode()))
    return feedback.rows


class Duel(Miner):
    def __init__(self, endpoint, trace, console, reg):
        super().__init__(endpoint, trace, console, reg)
        self.feedback = Feedback(reg)
        self.health = None
        self.hits = []
        self.source = None

    def recv(self):
        kind, data = super().recv()
        if self.state != 'play':
            return kind, data
        self.feedback.add(kind, data)
        src = BytesIO(data)
        if kind == 51:
            self.eid = struct.unpack_from('>i', data)[0]
        elif kind == 1:
            eid = read_var(src.read)
            src.read(16)
            read_var(src.read)
            if struct.unpack('>ddd', src.read(24)) == (1.5, 160., 1.5) and not self.source:
                self.source = eid
        elif kind == 26 and read_var(src.read) == self.eid:
            damage, cause, direct = [read_var(src.read) for _ in range(3)]
            self.hits.append([damage, cause - 1 == self.source, direct - 1 == self.source])
        elif kind == 107:
            self.health = struct.unpack_from('>f', data)[0]
        return kind, data

    def shield(self, yaw):
        self.send(31, struct.pack('>dddffB', 1.5, 160., .5, yaw, 0., 1))
        self.seq += 1
        self.events_seen.clear()
        self.send(67, var(0) + var(self.seq) + struct.pack('>ff', yaw, 0.))
        self.send(13)
        self.await_packet(5, lambda p: p == var(self.seq), seconds=10)
        self.phase('raised shield')
        sleep(.35)

    def release(self):
        self.seq += 1
        self.send(41, var(6) + block(0, 0, 0) + bytes(1) + var(self.seq))
        self.send(13)

    def hit(self, label):
        self.issue(f'damage {PROBE} 3 minecraft:mob_attack by {TARGET}')
        self.phase(label)
        return [round(self.health, 4), self.feedback.last_wear.get(6, 0), len(self.hits)]


def capture(endpoint, console, trace, reg):
    with closing(Duel(endpoint, trace, console, reg)) as c:
        c.login()
        c.phase('login')
        c.warp(1, 160, 0)
        c.issue('fill -4 159 -4 6 159 6 stone')
        c.issue('setblock 0 160 0 chest')
        c.issue('gamerule minecraft:spawn_mobs false')
        c.issue('gamerule minecraft:natural_health_regeneration false')
        c.issue('time set midnight')
        c.issue('difficulty normal')
        for slot, item in [(6, 'iron_chestplate'), (36, 'shield')]:
            c.send(57, struct.pack('>h', slot) + var(1) + var(reg.items[item]['id']) + bytes(2))
        c.send(13)
        expect = reg.items['shield']['id']
        require(c.inventory(PEN)[0] == [expect, 1, 0], 'Missing shield')
        c.switch(False)
        c.issue('summon minecraft:zombie 1.5 160 1.5 '
                '{NoAI:1b,PersistenceRequired:1b,Tags:["bam_guard"],'
                'equipment:{mainhand:{id:"minecraft:torch",count:13},offhand:{id:"minecraft:diamond",count:1}},'
                'drop_chances:{mainhand:2.0f,offhand:0.0f}}')
        c.phase('guard')
        require(c.source and c.health == 20., ('Invalid duel start', c.source, c.health))
        c.send(54, struct.pack('>h', 0))
        c.shield(0.)
        rows = {'blocked': c.hit('blocked')}
        c.release()
        rows['shield'] = c.inventory(PEN)[0]
        c.shield(180.)
        rows['rear'] = c.hit('rear')
        c.release()
        for difficulty in ('easy', 'hard'):
            c.issue('difficulty ' + difficulty)
            c.phase(difficulty + ' ready')
            rows[difficulty] = c.hit(difficulty)
        rows['shield_after'] = c.inventory(PEN)[0]
        rows['damage'] = c.hits
        rows['feedback'] = c.feedback.rows
        c.board = PEN
        c.issue(f'damage {TARGET} 100 minecraft:player_attack by {PROBE}')
        c.phase('equipment')
        c.phase('drops')
        for item in ('torch', 'diamond'):
            rows[item] = sum(n for i, n, _ in c.drops.values() if i == reg.items[item]['id'])
        return rows


def main():
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--reference', action='store_true')
    source.add_argument('--host')
    source.add_argument('--replay', type=Path, help='Check the feedback portion of an existing protocol trace')
    parser.add_argument('--trace', action='store_true')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not __debug__ or (args.workers and not args.host):
        parser.error('Use assertions. --workers requires --host.')
    if args.replay:
        rows = replay(args.replay, MiningData())
        print(json.dumps(rows, indent=2))
        if args.check:
            check_feedback(rows)
        return
    if not args.reference and (not args.host.strip() or args.host.startswith('-')):
        parser.error('Invalid host')
    reg = MiningData()
    kind = 'java' if args.reference else 'arm64'
    binary = digest(REPORT.parent / 'bam-arm64') if args.host else None
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'hostiles-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Incomplete hostile check\n')
    with path.with_suffix('.txt').open('w') if args.trace else nullcontext() as log:
        if args.reference:
            with vanilla(distance=2) as (endpoint, console):
                rows = capture(endpoint, console, log, reg)
        else:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(args.host, 'flat', 4, 2, full=True, reuse=work, workers=args.workers) as endpoint:
                    rows = capture(endpoint, None, log, reg)
            require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM binary changed')
    summary = dict(endpoint=kind, source=BUNDLE_DIGEST, binary=binary, rows=rows)
    pending.write_text(json.dumps(summary, indent=2) + '\n')
    pending.replace(path)
    print(json.dumps(summary, indent=2))
    if args.check:
        shield = [reg.items['shield']['id'], 1, 4]
        expected = dict(blocked=[20., 0, 0], shield=shield, rear=[17.54, 1, 1],
                        easy=[15.515, 2, 2], hard=[11.69, 3, 3], shield_after=shield,
                        damage=[[28, True, True]] * 3, torch=13, diamond=0)
        check_feedback(rows['feedback'])
        require(expected == {k: v for k, v in rows.items() if k != 'feedback'}, ('Expected controlled combat outcomes', expected, rows))


if __name__ == '__main__':
    main()
