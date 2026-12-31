#!/usr/bin/env python3
"""Inspect 779 survival crafting, cooking, returned items and reconnects.

Record --reference and --host HOST on fresh, private worlds. --check requires
complete matching observations and checks the recipes independently of parity.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from hashlib import sha256
from io import BytesIO
from time import monotonic, sleep
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_placements import Builder, Registry, Y, distinct_fields, require
from beichen_reference import write_test_operator
from protocol import read_var, unvar, var
from reference import BUNDLE_DIGEST, digest, vanilla


BOARD = {'crafting': (-2, Y, -2), 'generic_9x3': (-2, Y, 1), 'furnace': (1, Y, -2),
         'blast_furnace': (2, Y, 0), 'smoker': (1, Y, 2)}
KIT = [('oak_log', 2), ('cobblestone', 4), ('stick', 2), ('raw_iron', 2),
       ('coal', 2), ('raw_gold', 1), ('charcoal', 1), ('potato', 1), ('lava_bucket', 1)]
# Hotbar slots for feed and fuel. The regular furnace smelts twice.
DURATIONS = {'furnace': (1600, 200), 'blast_furnace': (800, 100), 'smoker': (10000, 100)}
JOBS = {'furnace': (3, 4, 'iron_ingot'), 'blast_furnace': (5, 6, 'gold_ingot'),
        'smoker': (7, 8, 'baked_potato')}
EMPTY = (0, 0)
QUICK, RIGHT = 1, 2


class MenuData(Registry):
    def __init__(self):
        super().__init__()
        entries = json.loads((FULL / 'data/registries.json').read_text())['minecraft:menu']['entries']
        self.menus = {name: entries['minecraft:' + name]['protocol_id'] for name in BOARD}
        manifest = [self.version, BOARD, KIT, JOBS, self.menus, DURATIONS,
                    [digest(FULL / 'menu' / f'{name}.json') for name in ('recipes', 'cooking', 'fuel')]]
        self.version = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()

    def item(self, name, n=1):
        return self.items[name]['id'], n

    def read(self, src):
        count = read_var(src.read)
        if not count:
            return EMPTY
        item = read_var(src.read)
        require(0 < count <= 99 and item > 0 and item in self.item_ids and src.read(2) == bytes(2),
                ('Expected plain menu stack', item, count))
        return item, count


def sparse(slots):
    return [[i, item, count] for i, (item, count) in enumerate(slots) if count]


class User(Builder):
    def __init__(self, endpoint, trace, console, reg):
        super().__init__(endpoint, trace, console)
        self.reg = reg
        self.window = None
        self.pending = None
        self.slots = []

    def recv(self):
        kind, data = super().recv()
        if self.state != 'play':
            return kind, data
        if kind == 61:
            cid, rest = unvar(data)
            require(self.pending and cid > 0 and unvar(rest)[0] == self.reg.menus[self.pending],
                    ('Unexpected screen', self.pending, cid, unvar(rest)[0]))
            self.name_ui = self.pending
            self.pending = None
            self.window = cid
            self.slots = []
            self.values = {}
            self.ignition = None
            self.version = None
            self.cursor = EMPTY
        elif self.window is not None and kind == 99:
            src = BytesIO(data)
            self.cursor = self.reg.read(src)
            require(not src.read(), 'Trailing cursor data')
        elif self.window is not None and kind in (18, 19, 20, 21):
            src = BytesIO(data)
            if read_var(src.read) != self.window:
                return kind, data
            if kind == 18:
                raise ValueError(('Server closed screen', self.name_ui))
            if kind == 20:
                field, value = struct.unpack('>hh', src.read(4))
                self.values[field] = value
                if field == 2 and value > 0 and self.ignition is None and self.values.get(1, 0) > 0:
                    self.ignition = self.values[0] + value - self.values[1]
            else:
                self.version = read_var(src.read)
                if kind == 19:
                    n = read_var(src.read)
                    expected = {'crafting': 46, 'generic_9x3': 63}.get(self.name_ui, 39)
                    require(n == expected, ('Unexpected screen size', self.name_ui, n))
                    self.slots = [self.reg.read(src) for _ in range(n)]
                    self.cursor = self.reg.read(src)
                else:
                    i, = struct.unpack('>h', src.read(2))
                    require(0 <= i < len(self.slots), ('Invalid slot update', i))
                    self.slots[i] = self.reg.read(src)
            require(not src.read(), ('Trailing menu data', kind))
        return kind, data

    def open_menu(self, name):
        require(self.window is None, 'Menu already open')
        self.pending = name
        self.click(BOARD[name])
        self.await_packet(61, seconds=8)
        self.await_packet(19, lambda p: unvar(p)[0] == self.window, seconds=8)
        require(self.version is not None and self.slots, 'Missing menu contents')

    def close_menu(self):
        self.send(19, var(self.window))
        self.send(13)
        self.window = None

    def inputs(self, *actions):
        # The final click deliberately uses a stale revision so the server
        # returns its full, authoritative inventory and cursor. Other clicks
        # use the latest observed revision without local slot prediction.
        self.events_seen.clear()
        for i, step in enumerate(actions):
            slot, how = step if isinstance(step, tuple) else (step, 0)
            require(0 <= slot < len(self.slots), ('Invalid click', slot))
            revision = self.version ^ 0x4000 if i == len(actions) - 1 else self.version
            body = var(self.window) + var(revision)
            body += struct.pack('>hBB', slot, int(how == RIGHT), int(how == QUICK))
            self.send(18, body + bytes(2))
        self.send(13)
        self.await_packet(19, lambda p: unvar(p)[0] == self.window, seconds=8)

    def snapshot(self, rows, label, wait=True):
        if wait:
            self.phase(label)
        top, bag = self.slots[:-36], self.slots[-36:]
        require(label not in rows, ('Repeated observation', label))
        row = dict(screen=self.reg.menus[self.name_ui], top=sparse(top), player=sparse(bag),
                   cursor=list(self.cursor))
        rows[label] = row
        print(label, 'menu', row['top'], 'cursor', row['cursor'], 'occupied', len(row['player']), flush=True)

    def stock(self, rows, label):
        self.open_menu('generic_9x3')
        self.snapshot(rows, label, False)
        self.close_menu()

    def start(self):
        self.switch(True)
        self.warp(-1, Y + 2, 0)
        self.issue(f'fill -5 {Y-1} -5 5 {Y-1} 5 stone')
        for name, (x, y, z) in BOARD.items():
            block = {'crafting': 'crafting_table', 'generic_9x3': 'chest'}.get(name, name)
            self.issue(f'setblock {x} {y} {z} {block}')
        self.warp(-1, Y, 0)
        for i, (name, n) in enumerate(KIT):
            item, count = self.reg.item(name, n)
            self.send(57, struct.pack('>h', 36 + i) + var(count) + var(item) + bytes(2))
        self.send(13)
        self.switch(False)

    def craft(self, rows):
        self.open_menu('crafting')
        self.snapshot(rows, 'supplies', False)
        self.inputs(37, 5)
        self.snapshot(rows, 'planks_preview')
        self.inputs((0, QUICK))
        self.snapshot(rows, 'planks_taken')
        self.inputs(38, (1, RIGHT), (2, RIGHT), (3, RIGHT), 38, 39, (5, RIGHT), 8)
        self.snapshot(rows, 'pickaxe_preview')
        self.inputs(0)
        self.snapshot(rows, 'pickaxe_on_cursor')
        self.inputs(39, 37, (1, RIGHT), (2, RIGHT), (4, RIGHT), (5, RIGHT), 37)
        self.snapshot(rows, 'table_preview')
        self.inputs((0, QUICK))
        self.snapshot(rows, 'table_taken')
        self.inputs(37, (5, RIGHT))
        self.snapshot(rows, 'close_with_grid_and_cursor')
        self.close_menu()
        self.stock(rows, 'craft_closed')

    def cook(self, rows):
        for name, (feed, fuel, _) in JOBS.items():
            self.open_menu(name)
            if name == 'furnace':
                self.inputs(30 + feed, 2)
                self.snapshot(rows, 'blocked_output')
                self.inputs(0)
            else:
                self.inputs((30 + feed, QUICK))
            self.snapshot(rows, name + '_input')
            self.inputs((30 + fuel, QUICK))
            label = name + '_started'
            self.snapshot(rows, label)
            row = rows[label]
            row['burn_duration'] = self.values.get(1)
            row['cook_total'] = self.values.get(3)
            row['progress'] = self.values.get(0, 0) > 0 and self.values.get(2, 0) > 0
            row['ignition'] = self.ignition
            row['lit'] = self.state_at(BOARD[name])
            print(name, 'progress', self.values, 'ignition', self.ignition, 'state', row['lit'], flush=True)
            self.close_menu()

    def full_bag(self, rows):
        # Separate capacity test after the reconnect inventory was recorded.
        self.switch(True)
        for i in range(9, 45):
            item, n = self.reg.item('oak_log', 2) if i == 36 else self.reg.item('stone', 64)
            self.send(57, struct.pack('>h', i) + var(n) + var(item) + bytes(2))
        self.send(13)
        self.switch(False)
        self.open_menu('crafting')
        self.inputs(37, (5, RIGHT), 37)
        self.snapshot(rows, 'full_preview')
        self.inputs((0, QUICK))
        self.snapshot(rows, 'full_refused')
        self.close_menu()
        self.stock(rows, 'full_closed')

    def finish(self, rows, take):
        for name, (feed, fuel, _) in JOBS.items():
            self.open_menu(name)
            if not take:
                deadline = monotonic() + (30 if name == 'furnace' else 10)
                while self.slots[2][1] < KIT[feed][1] and monotonic() < deadline:
                    self.observe()
            label = name + ('_reloaded' if take else '_cooked')
            self.snapshot(rows, label, False)
            rows[label]['lit'] = self.state_at(BOARD[name])
            if take:
                self.inputs((2, QUICK), (1, QUICK))
                self.snapshot(rows, name + '_taken')
            self.close_menu()


def capture(endpoint, console, trace, reg):
    rows = {}
    for step in ('craft', 'cook', 'finish', 'take', 'inventory'):
        if step != 'craft':
            sleep(.6)
        with closing(User(endpoint, trace, console, reg)) as c:
            c.login()
            c.phase('workstation ' + step)
            if step == 'craft':
                c.start()
                c.craft(rows)
                continue
            if c.pos != (-.5, Y, .5):
                c.warp(-1, Y, 0)
            c.switch(False)
            if step == 'cook':
                c.stock(rows, 'craft_reloaded')
                c.cook(rows)
            elif step == 'inventory':
                c.stock(rows, 'final_reloaded')
                c.full_bag(rows)
            else:
                c.finish(rows, step == 'take')
                if step == 'take':
                    c.stock(rows, 'final_closed')
    return rows


def targets(reg):
    """Expected recipes and transfers, separate from the captured data."""
    rows = {}
    bag = [EMPTY] * 27 + [reg.item(*s) for s in KIT]

    def add(label, screen='crafting', top=(), cursor=EMPTY, **extra):
        rows[label] = dict(screen=reg.menus[screen], top=[[i, *s] for i, s in top],
                           player=sparse(bag), cursor=list(cursor), **extra)

    item = reg.item
    add('supplies')
    bag[27] = EMPTY
    add('planks_preview', top=[(0, item('oak_planks', 4)), (5, item('oak_log', 2))])
    bag[27] = item('oak_planks', 8)
    add('planks_taken')
    bag[28], bag[29] = item('cobblestone'), EMPTY
    add('pickaxe_preview', top=[(0, item('stone_pickaxe')), *[(n, item('cobblestone')) for n in (1, 2, 3)],
                                (5, item('stick')), (8, item('stick'))])
    add('pickaxe_on_cursor', cursor=item('stone_pickaxe'))
    bag[29], bag[27] = item('stone_pickaxe'), item('oak_planks', 4)
    add('table_preview', top=[(0, item('crafting_table')), *[(n, item('oak_planks')) for n in (1, 2, 4, 5)]])
    bag[26] = item('crafting_table')
    add('table_taken')
    bag[27] = EMPTY
    add('close_with_grid_and_cursor', top=[(0, item('oak_button')), (5, item('oak_planks'))],
        cursor=item('oak_planks', 3))
    bag[27] = item('oak_planks', 4)
    add('craft_closed', 'generic_9x3')
    add('craft_reloaded', 'generic_9x3')

    lit, cooked = {}, {}
    for name, (feed, fuel, product) in JOBS.items():
        b = reg.blocks[name]
        state, = [i for i in range(b['state_min'], b['state_max'] + 1)
                  if reg.state(i)[1] == {'facing': 'north', 'lit': 'true'}]
        lit[name] = state
        material = bag[27 + feed]
        bag[27 + feed] = EMPTY
        if name == 'furnace':
            add('blocked_output', name, cursor=material)
        add(name + '_input', name, [(0, material)])
        bag[27 + fuel] = EMPTY
        remaining = [(1, item('coal'))] if name == 'furnace' else [(1, item('bucket'))] if name == 'smoker' else []
        duration, total = DURATIONS[name]
        add(name + '_started', name, [(0, material), *remaining], burn_duration=duration, cook_total=total,
            progress=True, ignition=1, lit=state)
        cooked[name] = [*remaining, (2, item(product, material[1]))]
    for name in JOBS:
        add(name + '_cooked', name, cooked[name], lit=lit[name])
    for n, name in enumerate(JOBS):
        add(name + '_reloaded', name, cooked[name], lit=lit[name])
        bag[35-n] = cooked[name][-1][1]
        if name == 'furnace':
            bag[0] = item('coal')
        elif name == 'smoker':
            bag[1] = item('bucket')
        add(name + '_taken', name)
    add('final_closed', 'generic_9x3')
    add('final_reloaded', 'generic_9x3')
    bag = [item('stone', 64)] * 36
    bag[27] = item('oak_log')
    for label in ('full_preview', 'full_refused'):
        add(label, top=[(0, item('oak_planks', 4)), (5, item('oak_log'))])
    bag[27] = item('oak_log', 2)
    add('full_closed', 'generic_9x3')
    return rows


def inspect(rows, reg):
    goals = targets(reg)
    require(type(rows) is dict and set(rows) == set(goals), 'Missing or extra workstation observation')
    values, errors = {}, {}
    for label, goal in goals.items():
        row = rows[label]
        require(type(row) is dict and set(row) == set(goal), ('Wrong fields', label))
        for field, expected in goal.items():
            name = label + '/' + field
            value = row[field]
            if field in ('top', 'player'):
                require(type(value) is list, name)
                limit = 36 if field == 'player' else {reg.menus['crafting']: 10, reg.menus['generic_9x3']: 27}.get(row['screen'], 3)
                last = -1
                for entry in value:
                    require(type(entry) is list and len(entry) == 3 and all(type(v) is int for v in entry), name)
                    slot, item, count = entry
                    require(last < slot < limit and item in reg.item_ids and item > 0 and 0 < count <= 99, name)
                    last = slot
            elif field == 'cursor':
                require(type(value) is list and len(value) == 2 and all(type(v) is int for v in value)
                        and (value == [0, 0] or value[0] in reg.item_ids and value[0] > 0 and 0 < value[1] <= 99), name)
            elif field == 'lit':
                reg.state(value)
            elif value is not None:
                require(type(value) is type(expected), name)
            values[name] = value
            if value != expected:
                errors[name] = dict(observed=value, expected=expected)
    return values, errors


def record(reg, host, workers, trace):
    kind = 'arm64' if host else 'java'
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'workstations-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Workstation run incomplete\n')
    binary = digest(REPORT.parent / 'bam-arm64') if host else None
    with (REPORT / f'workstations-{kind}.txt').open('w') if trace else nullcontext() as log:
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
        path = REPORT / f'workstations-{kind}.json'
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
    for name, fields in [('menus', ('screen',)), ('contents', ('top', 'player', 'cursor')),
                         ('cooking', ('burn_duration', 'cook_total', 'progress', 'ignition', 'lit'))]:
        keys = [k for k in java if k.rsplit('/', 1)[-1] in fields]
        require(keys, ('No observations', name))
        counts[name] = dict(matched=sum(k not in diff for k in keys), total=len(keys))
    summary = dict(source=BUNDLE_DIGEST, binary=binary, registry_and_plan=reg.version,
                   observations=counts, expectation_errors=failures, differences=diff)
    (REPORT / 'workstations-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if check:
        require(not diff and not any(failures.values()), 'Workstation parity failed')
        print('PASS complete Java and ARM workstation observations and expectations')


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
    reg = MenuData()
    if args.reference:
        record(reg, None, None, args.trace)
    if args.host:
        record(reg, args.host, args.workers, args.trace)
    if args.compare or args.check:
        compare(reg, args.check)


if __name__ == '__main__':
    main()
