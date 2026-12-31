#!/usr/bin/env python3
"""Two real protocol 779 connections in a disposable world.

Record --reference and --host HOST separately, then run --check. Commands set
up a safe platform, change modes, read age and transport the two players.
Both players move and interact via ordinary survival packets. Clock ticks,
entity IDs, UUIDs and random drops are not compared between servers.
"""
from argparse import ArgumentParser
from contextlib import ExitStack, closing
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace
import json
import re
import struct

from anvil import _Nbt
from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_mining import Miner, MiningData
from beichen_placements import distinct_fields, require
from beichen_reference import write_test_operator
from protocol import read_var, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from travel import command

GUEST = 'HerdWitness'
HOME = (8, 0)
CHEST = SimpleNamespace(chest=(134, 160, 9))
SHEEP = {'adult': (137.5, 160., 8.5), 'lamb': (137.5, 160., 10.5)}
PEN = [(135.5, 160., 8.5), (135.5, 160., 10.5)]
AWAY = [(-120.5, 160., 8.5), (-120.5, 160., 10.5)]


class HerdData(MiningData):
    def __init__(self):
        super().__init__()
        entries = json.loads((FULL / 'data/registries.json').read_text())['minecraft:entity_type']['entries']
        self.sheep = entries['minecraft:sheep']['protocol_id']
        self.player = entries['minecraft:player']['protocol_id']
        self.version = sha256((self.version + digest(Path(__file__))).encode()).hexdigest()


def age_in_chat(data):
    # Java supplies a translated component. Blood can supply literal text.
    reader = _Nbt(data)
    tag = reader.value(reader.number(1))
    text = json.dumps(tag, default=lambda _: None)  # ignore binary UUID hover data
    if 'commands.data.entity.' in text or 'following entity data' in text:
        values = re.findall(r'(?<!\d)-\d{4,5}(?!\d)', text)
        if values:
            return int(values[-1])


def metadata(src, state, codecs):
    while True:
        field, = src.read(1)
        if field == 255:
            require(not src.read(), 'Trailing sheep metadata')
            return
        codec = read_var(src.read)
        if field in (16, 18):
            require(codec == codecs['BOOLEAN' if field == 16 else 'BYTE'], ('Sheep codec', field, codec))
            state[field] = src.read(1)[0]
        elif codec in (codecs['BOOLEAN'], codecs['BYTE']):
            src.read(1)
        elif codec in (codecs['INT'], codecs['POSE']):
            read_var(src.read)
        elif codec == codecs['FLOAT']:
            src.read(4)
        else:
            raise ValueError(('Unexpected sheep data', field, codec))


def movement(kind, src, previous):
    if kind == 36:
        path = read_var(src.read)
        if path == 0:
            return struct.unpack('>ddd', src.read(24))
        count = read_var(src.read)
        require(path == 1 and 0 < count <= 1024, 'Invalid absolute path')
        for _ in range(count):
            pos = struct.unpack('>ddd', src.read(24))
            read_var(src.read)  # tick offset
        src.read(1)  # start immediately
        return pos
    steps = read_var(src.read) >> 1  # low bit is on-ground
    require(steps <= 1024, 'Invalid relative path')
    if steps:
        src.read(1)
    for _ in range(steps or 1):
        if steps:
            read_var(src.read)
        delta = struct.unpack('>hhh', src.read(6))
        previous = tuple(x + dx / 4096 for x, dx in zip(previous, delta))
    return previous


class Farmer(Miner):
    def __init__(self, endpoint, trace, console, reg, name):
        super().__init__(endpoint, trace, console, reg)
        self.name = name
        self.players, self.animals, self.fields = {}, {}, {}
        self.removed, self.hearts, self.moves = [], [], []
        self.clocks = 0

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play':
            self.track(kind, data)
        return kind, data

    def track(self, kind, data):
        if kind == 51:
            self.eid = struct.unpack_from('>i', data)[0]
        elif kind == 116:
            self.clocks += 1
        elif kind == 1:
            src = BytesIO(data)
            eid, uid, species = read_var(src.read), src.read(16), read_var(src.read)
            pos = struct.unpack('>ddd', src.read(24))
            if species == self.reg.player:
                self.players[eid] = pos
            if species == self.reg.sheep and pos in SHEEP.values():
                label = next(k for k, v in SHEEP.items() if v == pos)
                # Stock Java can pair the pen early during a teleport.
                # Native tracking intentionally waits for delivered terrain.
                if self.console is None:
                    require(HOME in self.loaded, ('Sheep before column', self.name, label))
                require(label not in self.animals and eid not in self.fields, ('Duplicate sheep', self.name, label))
                self.animals[label] = eid, uid
                self.fields[eid] = {16: 0, 18: 0}
        elif kind == 79:
            src = BytesIO(data)
            for _ in range(read_var(src.read)):
                eid = read_var(src.read)
                self.players.pop(eid, None)
                if self.fields.pop(eid, None) is not None:
                    label = next(k for k, v in self.animals.items() if v[0] == eid)
                    self.removed.append(self.animals.pop(label))
        elif kind == 102:
            src = BytesIO(data)
            eid = read_var(src.read)
            if eid in self.fields:
                metadata(src, self.fields[eid], self.reg.serial)
        elif kind == 35:
            eid, event = struct.unpack('>ib', data)
            if eid in self.fields and event == 18:
                self.hearts.append(eid)
        elif kind in (36, 55, 56):
            src = BytesIO(data)
            eid = read_var(src.read)
            if eid in self.players:
                self.players[eid] = movement(kind, src, self.players[eid])
                self.moves.append((eid, self.players[eid]))

    def wait(self, check, detail, timeout=8):
        end = monotonic() + timeout
        while not check():
            require(monotonic() < end, (self.name, detail, self.fields, self.players, self.moves[-3:], self.packets[-12:]))
            self.observe()

    def pair(self, wool):
        require(HOME in self.loaded, ('Missing pen', self.name))
        def ready():
            return (self.animals.keys() == SHEEP.keys()
                    and self.fields[self.animals['adult'][0]] == {16: 0, 18: wool}
                    and self.fields[self.animals['lamb'][0]] == {16: 1, 18: 0})
        self.wait(ready, ('Waiting for adult fleece and lamb', wool))
        return self.animals.copy()

    def kit(self, names):
        require(self.mode == 1, 'Need creative to seed hotbar')
        for slot, (item, count) in enumerate(names):
            self.send(57, struct.pack('>h', 36 + slot) + var(count) + var(self.reg.items[item]['id']) + bytes(2))
        self.send(13)

    def use(self, label, slot):
        require(self.mode == 0, 'Interactions must be in survival')
        self.send(54, struct.pack('>h', slot))
        self.send(26, var(self.animals[label][0]) + bytes.fromhex('00 29335fff9996 00'))
        self.send(13)

    def age(self):
        self.events_seen.clear()
        command(self, 'data get entity @e[type=minecraft:sheep,tag=bam_lamb,limit=1] Age')
        self.send(13)
        return age_in_chat(self.await_packet(125, lambda p: age_in_chat(p) is not None, seconds=8))


def travel(actor, target, pos):
    x, y, z = pos
    actor.issue(f'tp {target.name} {x} {y} {z}')
    target.phase('tp ' + target.name, (int(x // 16), int(z // 16)), pos)
    target.move(*pos)
    if pos in AWAY:
        require(HOME not in target.loaded and not target.animals, ('Sheep left in view', target.name))


def survival(actor, target):
    actor.issue(f'gamemode survival {target.name}')
    target.wait(lambda: target.mode == 0, 'Survival mode')


def walk(actor, other, pos):
    # Verify the exact new coordinates, never just a look or an old teleport.
    actor.move(*actor.pos)
    other.wait(lambda: actor.eid in other.players, 'Missing other player')
    other.moves.clear()
    actor.move(*pos)
    other.wait(lambda: (actor.eid, pos) in other.moves, ('Movement', actor.eid, pos))
    return list(other.players[actor.eid])


def actions(a, b, rows):
    a.kit([('wheat', 8)])
    b.kit([('green_dye', 1), ('shears', 1)])
    # Console commands execute on a separate channel. A chest round trip
    # on each connection confirms its creative packets were applied first.
    require(a.inventory(CHEST)[0] == [a.reg.items['wheat']['id'], 8, 0], 'Wheat kit')
    require(b.inventory(CHEST)[1] == [b.reg.items['shears']['id'], 1, 0], 'Shears kit')
    survival(a, a)
    survival(a, b)
    rows['walk_a'] = walk(a, b, (135.5, 160., 8.75))
    rows['walk_b'] = walk(b, a, (135.5, 160., 10.25))
    for name, (x, y, z) in SHEEP.items():
        age = -24000 if name == 'lamb' else 0
        a.issue(f'summon minecraft:sheep {x} {y} {z} '
                f'{{NoAI:1b,PersistenceRequired:1b,Color:0b,Age:{age},Tags:["bam_{name}"]}}')
    initial = a.pair(0)
    require(initial == b.pair(0) and len({u for _, u in initial.values()}) == 2, 'Initial sheep disagreement')
    adult = initial['adult'][0]
    rows['wheat'] = [a.inventory(CHEST)[0]]
    rows['kit'] = b.inventory(CHEST)[:2]
    for _ in range(2):
        a.use('adult', 0)
        if len(rows['wheat']) == 1:
            for c in (a, b):
                c.wait(lambda: adult in c.hearts, 'Missing breeding hearts')
        rows['wheat'].append(a.inventory(CHEST)[0])
    before = a.age()
    a.use('lamb', 0)
    rows['wheat'].append(a.inventory(CHEST)[0])
    after = a.age()
    b.use('adult', 0)
    for c in (a, b):
        require(c.pair(13) == initial, 'Identity changed on dye')
    rows['dye'] = b.inventory(CHEST)[:2]
    for _ in range(2):
        b.use('adult', 1)
        for c in (a, b):
            require(c.pair(29) == initial, 'Identity changed on shear')
        rows.setdefault('shears', []).append(b.inventory(CHEST)[1])
    rows['hearts'] = [c.hearts.count(adult) for c in (a, b)]
    rows['ages'] = [before, after]
    print('Survival checks', rows, flush=True)
    return initial


def capture(endpoint, console, trace, reg, witness=None, reconnect=None):
    rows = {}
    with closing(Farmer(endpoint, trace, console, reg, PROBE)) as a:
        a.login()
        a.phase('first login')
        if console:
            console(f'op {PROBE}')
        with closing(Farmer(endpoint, witness, console, reg, GUEST)) as b:
            b.login()
            b.phase('second login')
            travel(a, a, PEN[0])
            a.issue('fill 130 159 2 142 159 14 stone')
            a.issue('setblock 134 160 9 chest')
            travel(a, b, PEN[1])
            initial = actions(a, b, rows)
            # The witness leaves and returns while the actor keeps the pair resident.
            a.issue('gamemode creative ' + GUEST)
            b.wait(lambda: b.mode == 1, 'Travel mode')
            travel(a, b, AWAY[1])
            a.issue('fill -124 159 6 -118 159 13 stone')
            travel(a, b, PEN[1])
            require(initial == b.pair(29) and not a.removed, 'Resident identity changed')
            travel(a, b, AWAY[1])
            a.switch(True)
            travel(a, a, AWAY[0])
            for c, n in ((a, 1), (b, 2)):
                for identity in initial.values():
                    require(c.removed.count(identity) == n, ('Missing view removal', c.name, n))
            # Let dirty entities save and release. Neither client holds a ticket here.
            for _ in range(5):
                for c in (a, b):
                    previous = c.clocks
                    c.wait(lambda: c.clocks > previous, 'World clock')
                    require(not c.animals, ('Out-of-view sheep', c.name))
            travel(a, a, PEN[0])
            reloaded = a.pair(29)
            travel(a, b, PEN[1])
            require(b.pair(29) == reloaded, 'Views diverged after returning')
            require(all(reloaded[k][1] == initial[k][1] for k in SHEEP), 'Lost sheep UUID')
            rows['reallocated'] = [reloaded[k][0] != initial[k][0] for k in SHEEP]
            rows['ages'].append(a.age())
            rows['removals'] = [len(a.removed), len(b.removed)]
            survival(a, a)
            survival(a, b)
            rows['wheat'].append(a.inventory(CHEST)[0])
            previous_guest = b.eid
        a.wait(lambda: previous_guest not in a.players, 'Disconnected player still visible')
        sleep(.5)
        with closing(Farmer(endpoint, reconnect, console, reg, GUEST)) as b:
            b.login()
            b.phase('witness reconnect')
            require(b.center == HOME and b.mode == 0, ('Lost witness state', b.pos, b.mode))
            require(b.pair(29) == reloaded == a.pair(29), 'Lost sheep on reconnect')
            rows['saved_shears'] = b.inventory(CHEST)[1]
            rows['walk_again'] = walk(b, a, (135.5, 160., 10.25))
    return rows


def inspect(rows, reg, native):
    def stack(name, count=1, damage=0):
        return [reg.items[name]['id'], count, damage]
    expected = {
        'walk_a': [135.5, 160., 8.75], 'walk_b': [135.5, 160., 10.25], 'walk_again': [135.5, 160., 10.25],
        'wheat': [stack('wheat', n) for n in (8, 7, 7, 6, 6)],
        'kit': [stack('green_dye'), stack('shears')],
        'dye': [[0, 0, 0], stack('shears')],
        'shears': [stack('shears', damage=1)] * 2, 'saved_shears': stack('shears', damage=1),
        'hearts': [1, 1], 'removals': [2, 4], 'growth': True, 'age_retained': True,
    }
    require(rows.keys() == expected.keys() - {'growth', 'age_retained'} | {'ages', 'reallocated'},
            'Wrong mob observation set')
    observed = rows.copy()
    before, after, saved = observed.pop('ages')
    require(all(type(x) is int and -24000 <= x < 0 for x in (before, after, saved)), 'Invalid baby ages')
    # Feeding advances one tenth of remaining childhood, rounded to seconds.
    # Wall-clock scheduling between the two reads adds a few ordinary ticks.
    observed['growth'] = abs((after - before) - (-before // 200) * 20) <= 100
    observed['age_retained'] = 0 <= saved - after < 1200
    recycled = observed.pop('reallocated')
    require(type(recycled) is list and len(recycled) == 2 and all(type(v) is bool for v in recycled),
            'Missing runtime ID observation')
    errors = {k: dict(observed=v, expected=expected[k]) for k, v in observed.items()
              if json.dumps(v) != json.dumps(expected[k])}
    # A Java server can retain a ticket longer. On the native server insist
    # that we exercised the save and restore path rather than just re-pairing.
    if native and not all(recycled):
        errors['reallocated'] = dict(observed=recycled, expected=[True, True])
    return observed, errors


def record(reg, host, workers, trace):
    kind = 'arm64' if host else 'java'
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'mobs-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Incomplete two-player run\n')
    binary = digest(REPORT.parent / 'bam-arm64') if host else None
    with ExitStack() as streams:
        logs = [streams.enter_context((REPORT / f'mobs-{kind}{suffix}.txt').open('w')) if trace else None
                for suffix in ('', '-witness', '-reconnect')]
        log, witness, reconnect = logs
        if host:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(host, 'flat', 4, 2, full=True, reuse=work, workers=workers) as endpoint:
                    rows = capture(endpoint, None, log, reg, witness, reconnect)
            require(digest(REPORT.parent / 'bam-arm64') == binary, 'ARM binary changed during recording')
        else:
            with vanilla(distance=2) as (endpoint, console):
                rows = capture(endpoint, console, log, reg, witness, reconnect)
    _, errors = inspect(rows, reg, bool(host))
    doc = dict(endpoint=kind, source=BUNDLE_DIGEST, registry_and_plan=reg.version, binary=binary, rows=rows)
    pending.write_text(json.dumps(doc, indent=2) + '\n')
    pending.replace(path)
    print('Recorded', kind, 'ages', rows['ages'], 'changed IDs', rows['reallocated'], 'failures', errors)


def compare(reg, check):
    captures, errors = {}, {}
    binary = digest(REPORT.parent / 'bam-arm64')
    for kind in ('java', 'arm64'):
        path = REPORT / f'mobs-{kind}.json'
        require(path.is_file() and not path.with_suffix('.pending').exists(), ('Missing or incomplete run', kind))
        doc = json.loads(path.read_text(), object_pairs_hook=distinct_fields)
        require(doc['endpoint'] == kind and doc['source'] == BUNDLE_DIGEST and doc['registry_and_plan'] == reg.version
                and doc['binary'] == (None if kind == 'java' else binary), ('Incompatible recording', kind))
        captures[kind], errors[kind] = inspect(doc['rows'], reg, kind == 'arm64')
    arm = captures['arm64']
    diff = {k: dict(java=v, arm64=arm[k]) for k, v in captures['java'].items() if v != arm[k]}
    summary = dict(source=BUNDLE_DIGEST, binary=binary, registry_and_plan=reg.version,
                   matched=len(arm) - len(diff), total=len(arm), differences=diff, expectation_errors=errors)
    (REPORT / 'mobs-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if check:
        require(not diff and not any(errors.values()), 'Two-player mob checks failed')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--reference', action='store_true')
    parser.add_argument('--host')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--trace', action='store_true', help='Record all three client packet streams separately')
    parser.add_argument('--compare', action='store_true')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run without -O, protocol decoders require assertions')
    if args.host is not None and (not args.host.strip() or args.host.startswith('-')):
        parser.error('Invalid host')
    if args.workers and not args.host:
        parser.error('--workers requires --host')
    if not (args.reference or args.host or args.compare or args.check):
        parser.error('Choose --reference, --host, --compare or --check')
    reg = HerdData()
    if args.reference:
        record(reg, None, None, args.trace)
    if args.host:
        record(reg, args.host, args.workers, args.trace)
    if args.compare or args.check:
        compare(reg, args.check)


if __name__ == '__main__':
    main()
