#!/usr/bin/env python3
"""Measure 779 survival block breaks, item drops and tool wear on disposable worlds.

Record --reference and --host HOST separately. Use --check to require agreement.
Drops are initial item entity stacks, before pickup or merging. Reconnect checks
use a fresh chunk and a real container screen's player slots.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from math import ceil, floor
from time import sleep
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_placements import Builder, OFFSETS, Registry, Station, Y, distinct_fields, require
from beichen_reference import write_test_operator
from protocol import block, read_var, unvar, var
from reference import BUNDLE_DIGEST, digest, vanilla


# PlayerAction ordinal 1 changes the hit direction in protocol 779.
START, ABORT, FINISH = 0, 2, 3


@dataclass(frozen=True)
class Dig:
    block: str
    tool: str
    drop: str
    damage: int = 1
    count: int = 1
    delay: float = 1.1


# Conservative delays exercise completed breaks, not exact mining speed.
BOARDS = (
    Station('tools', -1, 0, False, (
        Dig('stone', 'iron_pickaxe', 'cobblestone'),
        Dig('oak_log', 'diamond_axe', 'oak_log'),
        Dig('clay', 'diamond_shovel', 'clay_ball', count=4),
        Dig('dirt', 'diamond_sword', 'dirt', damage=2, delay=1.4),
        Dig('sand', 'bow', 'sand', damage=0, delay=1.4),
        Dig('torch', 'diamond_pickaxe', 'torch', damage=0, delay=0),
        Dig('glass', 'iron_pickaxe', ''),
        Dig('iron_ore', 'iron_pickaxe', 'raw_iron', delay=1.5),
        Dig('oak_slab[type=double]', 'diamond_axe', 'oak_slab', count=2))),
    Station('harvest', 9, 0, False, (
        Dig('stone_slab[type=double]', 'diamond_pickaxe', 'stone_slab', count=2),
        Dig('snow[layers=5]', 'diamond_shovel', 'snowball', count=5),
        Dig('white_wool', 'shears', 'white_wool'),
        Dig('sea_pickle[pickles=3,waterlogged=false]', 'iron_axe', 'sea_pickle', damage=0, count=3, delay=0),
        Dig('candle[candles=4]', 'golden_axe', 'candle', count=4),
        Dig('cobweb', 'shears', 'cobweb'),
        Dig('dandelion', 'diamond_hoe', 'dandelion', damage=0, delay=0),
        Dig('moss_block', 'diamond_hoe', 'moss_block'),
        Dig('bedrock', 'iron_pickaxe', '', damage=0, delay=0))),
)


def point(board, slot):
    dx, dz = OFFSETS[slot]
    return board.x + dx, Y, board.z + dz


def key(board, slot):
    dig = board.actions[slot]
    return f'{board.name}/{slot}/{dig.tool}/{dig.block}'


class MiningData(Registry):
    def __init__(self):
        super().__init__()
        kinds = json.loads((FULL / 'data/registries.json').read_text())
        self.item_entity = kinds['minecraft:entity_type']['entries']['minecraft:item']['protocol_id']
        self.damage = kinds['minecraft:data_component_type']['entries']['minecraft:damage']['protocol_id']
        path = FULL / 'data/entity_data.json'
        data = json.loads(path.read_text())
        self.serial = data['serializers']
        fields = data['accessors']['net.minecraft.world.entity.item.ItemEntity']
        self.field, = [f['id'] for f in fields if f['serializer'] == self.serial['ITEM_STACK']]
        manifest = [self.version, digest(path), START, ABORT, FINISH, [asdict(b) for b in BOARDS]]
        self.version = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()

    def state_id(self, text):
        name, _, props = text.partition('[')
        block = self.blocks[name]
        if not props:
            return block['default_state']
        expected = self.state(block['default_state'])[1]
        expected.update(dict(k.split('=') for k in props.removesuffix(']').split(',')))
        found, = [i for i in range(block['state_min'], block['state_max'] + 1) if self.state(i)[1] == expected]
        return found

    def stack(self, src):
        count = read_var(src.read)
        if count == 0:
            return [0, 0, 0]
        item, added, removed = [read_var(src.read) for _ in range(3)]
        require(item in self.item_ids and item > 0 and 1 <= count <= 99, ('Bad item', item, count))
        require(added in (0, 1) and not removed, ('Unexpected stack patch', item, added, removed))
        damage = 0
        if added:
            require(read_var(src.read) == self.damage, ('Unexpected component', item))
            damage = read_var(src.read)
        return [item, count, damage]


class Miner(Builder):
    def __init__(self, endpoint, trace, console, reg):
        super().__init__(endpoint, trace, console)
        self.reg = reg
        self.board = None
        self.entities = {}
        self.drops = {}

    def recv(self):
        kind, data = super().recv()
        if self.board is None or kind not in (1, 102):
            return kind, data
        src = BytesIO(data)
        eid = read_var(src.read)
        if kind == 1:
            src.read(16)
            if read_var(src.read) == self.reg.item_entity:
                x, y, z = map(floor, struct.unpack('>ddd', src.read(24)))
                if y == Y and abs(x - self.board.x) <= 4 and abs(z - self.board.z) <= 4:
                    self.entities[eid] = x, y, z
        elif eid in self.entities and eid not in self.drops:
            while True:
                index, = src.read(1)
                if index == 255:
                    break
                codec = read_var(src.read)
                types = self.reg.serial
                if index == self.reg.field:
                    require(codec == types['ITEM_STACK'], 'Bad item metadata type')
                    self.drops[eid] = self.reg.stack(src)
                elif codec in (types['BYTE'], types['BOOLEAN']):
                    src.read(1)
                elif codec in (types['INT'], types['POSE']):
                    read_var(src.read)
                else:
                    raise ValueError(('Unexpected item metadata', index, codec))
            require(not src.read(), 'Trailing metadata')
        return kind, data

    def inventory(self, board):
        self.click(board.chest)
        menu, tail = unvar(self.await_packet(61, seconds=8))
        require(menu > 0 and unvar(tail)[0] == 2, 'Expected single chest')
        src = BytesIO(self.await_packet(19, lambda p: unvar(p)[0] == menu, seconds=8))
        read_var(src.read)
        read_var(src.read)
        require(read_var(src.read) == 63, 'Unexpected chest size')
        stacks = [self.reg.stack(src) for _ in range(64)]
        require(not src.read() and not any(s[1] for s in stacks[:27] + stacks[-1:]), 'Chest or cursor occupied')
        self.send(19, var(menu))
        self.send(13)
        return stacks[54:63]

    def action(self, pos, action):
        self.seq += 1
        self.events_seen.clear()
        self.send(41, var(action) + block(*pos) + b'\1' + var(self.seq))
        self.send(13)
        ack = self.await_packet(5, seconds=10)
        require(ack == var(self.seq), ('Bad mining acknowledgement', pos, action, self.seq))

    def mine(self, board, rows):
        self.switch(True)
        self.warp(board.x, Y, board.z)
        for slot, dig in enumerate(board.actions):
            self.send(57, struct.pack('>h', 36 + slot) + var(1) + var(self.reg.items[dig.tool]['id']) + bytes(2))
        self.send(13)
        self.switch(False)
        start = self.inventory(board)
        self.board = board
        for slot, dig in enumerate(board.actions):
            pos = point(board, slot)
            label = key(board, slot)
            rows[label] = dict(before=self.state_at(pos), start=start[slot])
            self.send(54, struct.pack('>h', slot))
            self.send(31, struct.pack('>dddffB', board.x + .5, Y, board.z + .5, 180., 25., 1))
            if slot == 0:
                self.action(pos, START)
                self.action(pos, ABORT)
                rows[label]['cancelled'] = self.state_at(pos)
            self.action(pos, START)
            if dig.delay:
                for _ in range(ceil(dig.delay * 20)):
                    sleep(.05)
                    self.send(13)
                self.action(pos, FINISH)
        self.phase('settle ' + board.name)
        end = self.inventory(board)
        require(self.entities.keys() == self.drops.keys(), 'Item spawned without an observed stack')
        require(set(self.entities.values()) <= {point(board, i) for i in range(9)}, 'Unexpected drop position')
        for slot, dig in enumerate(board.actions):
            pos = point(board, slot)
            totals = {}
            for eid, at in self.entities.items():
                if at == pos:
                    item, count, damage = self.drops[eid]
                    require(not damage and count, 'Invalid harvested drop')
                    totals[item] = totals.get(item, 0) + count
            drops = [list(stack) for stack in sorted(totals.items())]
            rows[key(board, slot)].update(live=self.state_at(pos), end=end[slot], drops=drops)
            print(board.name, dig.block, 'wear', end[slot][-1], 'drops', drops, flush=True)


def capture(endpoint, console, trace, reg):
    rows = {}
    with closing(Miner(endpoint, trace, console, reg)) as c:
        c.login()
        c.phase('setup login')
        c.warp(0, Y + 2, 0)
        c.issue('gamerule minecraft:random_tick_speed 0')
        c.issue('time set day')
        c.issue(f'fill -6 {Y-1} -5 15 {Y-1} 5 stone')
        for board in BOARDS:
            x, y, z = board.chest
            c.issue(f'setblock {x} {y} {z} chest')
            for slot, dig in enumerate(board.actions):
                x, y, z = point(board, slot)
                if dig.block == 'dandelion':
                    c.issue(f'setblock {x} {y-1} {z} dirt')
                c.issue(f'setblock {x} {y} {z} {dig.block}')
        c.warp(BOARDS[0].x, Y, BOARDS[0].z)
    previous = None
    for board in (*BOARDS, None):
        sleep(.6)
        with closing(Miner(endpoint, trace, console, reg)) as c:
            c.login()
            c.phase('mining login')
            if previous:
                if c.pos != (previous.x + .5, Y, previous.z + .5):
                    c.warp(previous.x, Y, previous.z)
                after = c.inventory(previous)
                for i in range(9):
                    rows[key(previous, i)].update(saved=after[i], reloaded=c.state_at(point(previous, i), fresh=True))
            if board:
                c.mine(board, rows)
            previous = board
    return rows


def inspect(rows, reg):
    labels = {key(b, i) for b in BOARDS for i in range(9)}
    require(type(rows) is dict and set(rows) == labels, 'Wrong mining case set')
    observed, errors = {}, {}
    for b in BOARDS:
        for i, dig in enumerate(b.actions):
            label = key(b, i)
            row = rows[label]
            tool = reg.items[dig.tool]['id']
            final = [tool, 1, dig.damage]
            after = reg.state_id('bedrock' if dig.block == 'bedrock' else 'air')
            target = dict(before=reg.state_id(dig.block), live=after, reloaded=after, start=[tool, 1, 0],
                          end=final, saved=final, drops=[[reg.items[dig.drop]['id'], dig.count]] if dig.drop else [])
            if i == 0:
                target['cancelled'] = target['before']
            require(type(row) is dict and set(row) == set(target), ('Unexpected fields', label))
            for field, goal in target.items():
                value = row[field]
                name = f'{label}/{field}'
                if field == 'drops':
                    require(type(value) is list, name)
                    for stack in value:
                        require(type(stack) is list and len(stack) == 2 and all(type(v) is int for v in stack)
                                and stack[0] in reg.item_ids and stack[0] > 0 and stack[1] > 0, name)
                elif field in ('start', 'end', 'saved'):
                    require(type(value) is list and len(value) == 3 and all(type(v) is int for v in value)
                            and (value == [0, 0, 0] or (value[0] in reg.item_ids and value[0] > 0
                                 and 1 <= value[1] <= 99 and 0 <= value[2] <= 65535)), name)
                else:
                    reg.state(value)
                observed[name] = value
                if value != goal:
                    errors[name] = dict(observed=value, expected=goal)
    return observed, errors


def record(reg, host, workers, trace):
    kind = 'arm64' if host else 'java'
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'mining-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Mining run incomplete\n')
    binary = digest(REPORT.parent / 'bam-arm64') if host else None
    with (REPORT / f'mining-{kind}.txt').open('w') if trace else nullcontext() as log:
        if host:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(host, 'flat', 4, 2, full=True, reuse=work, workers=workers) as endpoint:
                    rows = capture(endpoint, None, log, reg)
            require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM binary changed during recording')
        else:
            with vanilla() as (endpoint, console):
                rows = capture(endpoint, console, log, reg)
    observed, errors = inspect(rows, reg)
    document = dict(endpoint=kind, source=BUNDLE_DIGEST, registry_and_plan=reg.version, binary=binary, rows=rows)
    pending.write_text(json.dumps(document, indent=2) + '\n')
    pending.replace(path)
    print(f'Recorded {kind}, {len(observed)} observations, {len(errors)} expectation failures')
    if errors:
        print(json.dumps(errors, indent=2))


def compare(reg, check):
    captures, failures = {}, {}
    binary = digest(REPORT.parent / 'bam-arm64')
    for kind in ('java', 'arm64'):
        path = REPORT / f'mining-{kind}.json'
        require(path.is_file() and not path.with_suffix('.pending').exists(), ('Missing or unfinished run', kind))
        data = json.loads(path.read_text(), object_pairs_hook=distinct_fields)
        require(type(data) is dict and set(data) == {'endpoint', 'source', 'registry_and_plan', 'binary', 'rows'}
                and data['endpoint'] == kind and data['source'] == BUNDLE_DIGEST and data['registry_and_plan'] == reg.version,
                ('Incompatible recording', kind))
        require(data['binary'] == (None if kind == 'java' else binary), ('Stale binary', kind))
        captures[kind], failures[kind] = inspect(data['rows'], reg)
    java, arm = captures['java'], captures['arm64']
    require(java.keys() == arm.keys(), 'Different observation sets')
    diff = {k: dict(java=j, arm64=arm[k]) for k, j in java.items() if j != arm[k]}
    counts = {}
    for name, fields in [('states', ('before', 'cancelled', 'live', 'reloaded')),
                         ('tools', ('start', 'end', 'saved')), ('drops', ('drops',))]:
        keys = [k for k in java if k.rsplit('/', 1)[-1] in fields]
        require(keys, ('No observations', name))
        counts[name] = dict(matched=sum(k not in diff for k in keys), total=len(keys))
    summary = dict(source=BUNDLE_DIGEST, binary=binary, registry_and_plan=reg.version,
                   observations=counts, expectation_errors=failures, differences=diff)
    (REPORT / 'mining-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if check:
        require(not diff and not any(failures.values()), 'Mining parity failed')
        print('PASS complete Java and ARM mining observations and expectations')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--reference', action='store_true', help='Record on a new local loopback Java server')
    parser.add_argument('--host', help='Record via a temporary ARM64 server over SSH')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--trace', action='store_true', help='Save clientbound packets')
    parser.add_argument('--compare', action='store_true', help='Report differences from saved recordings')
    parser.add_argument('--check', action='store_true', help='Require complete matching observations and expectations')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run without -O, protocol decoders require assertions')
    if args.host is not None and (not args.host.strip() or args.host.startswith('-')):
        parser.error('Invalid host')
    if args.workers and not args.host:
        parser.error('--workers requires --host')
    if not (args.reference or args.host or args.compare or args.check):
        parser.error('Choose --reference, --host, --compare or --check')
    reg = MiningData()
    if args.reference:
        record(reg, None, None, args.trace)
    if args.host:
        record(reg, args.host, args.workers, args.trace)
    if args.compare or args.check:
        compare(reg, args.check)


if __name__ == '__main__':
    main()
