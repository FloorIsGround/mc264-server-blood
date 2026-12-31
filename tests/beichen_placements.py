#!/usr/bin/env python3
"""Measure 779 held-item placement and reconnect state on disposable worlds.

First record --reference, then record --host HOST [--workers 2], then --check.
--compare describes mismatches without requiring parity. A reconnect measures
the new session's initial chunk and actual hotbar. This is not a disk restart.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from dataclasses import asdict, dataclass
from hashlib import sha256
from io import BytesIO
from time import sleep
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_features import Explorer, wire_records
from beichen_reference import write_test_operator
from protocol import block, read_var, unvar, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from reference_water import changes
from travel import block_state


Y = 160
OFFSETS = ((-2, -2), (0, -2), (2, -2), (-2, 0), (2, 0),
           (-2, 2), (0, 2), (2, 2), (3, 1))
TARGETS = ('java', 'arm64')
CONTAINERS = ('chest', 'barrel', 'hopper', 'shulker_box', 'furnace', 'decorated_pot', 'brewing_stand')


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


@dataclass(frozen=True)
class Action:
    item: str
    result: str = ''
    support: str = 'grass_block'
    face: int = 1
    yaw: int = 180
    pair: str = ''
    wet: bool = False
    props: str = ''
    # Special use-item ray casts and a deposit into an earlier pot.
    ray: bool = False
    deposit: bool = False


@dataclass(frozen=True)
class Station:
    name: str
    x: int
    z: int
    creative: bool
    actions: tuple
    basin: bool = False

    @property
    def level(self):
        return Y + self.basin

    @property
    def chest(self):
        return self.x - 1, self.level, self.z + 1

    def point(self, slot):
        a = self.actions[slot]
        dx, dz = OFFSETS[5 if a.deposit else slot]
        return self.x + dx, Y + a.ray, self.z + dz

    def hit(self, slot):
        x, y, z = self.point(slot)
        a = self.actions[slot]
        if a.deposit:
            return x, y, z
        return {1: (x, y - 1, z), 3: (x, y, z - 1), 0: (x, y + 1, z)}[a.face]

    def cells(self, slot):
        x, y, z = self.point(slot)
        pair = self.actions[slot].pair
        if pair == 'bed':
            return [(x, y, z), (x + 1, y, z)]
        if pair:
            return [(x, y, z), (x, y + 1, z)]
        return [(x, y, z)]


def plant(item, block_name):
    return Action(item, block_name, 'farmland', props='age=0')


def wall(item, name, support='stone', yaw=180):
    return Action(item, name, support, face=3, yaw=yaw)


def wet(item):
    return Action(item, support='stone', wet=True, props='waterlogged=true')


STATIONS = (
    Station('crops', -8, -5, False, (
        plant('wheat_seeds', 'wheat'), plant('carrot', 'carrots'), plant('potato', 'potatoes'),
        plant('beetroot_seeds', 'beetroots'), plant('pumpkin_seeds', 'pumpkin_stem'),
        plant('melon_seeds', 'melon_stem'), plant('pitcher_pod', 'pitcher_crop'),
        plant('torchflower_seeds', 'torchflower_crop'), Action('wheat', 'air', 'farmland'))),
    Station('supports', 0, -5, False, (
        wall('vine', 'vine'), wall('ladder', 'ladder'), wall('cocoa_beans', 'cocoa', 'jungle_log'),
        Action('pale_hanging_moss', support='pale_oak_leaves[persistent=true]', face=0),
        Action('sweet_berries', 'sweet_berry_bush'), Action('small_dripleaf', support='clay', pair='plant'),
        Action('string', 'tripwire'), Action('redstone', 'redstone_wire'), Action('powder_snow_bucket', 'powder_snow'))),
    Station('walls', 8, -5, True, (
        wall('torch', 'wall_torch'), wall('oak_sign', 'oak_wall_sign'),
        wall('oak_hanging_sign', 'oak_wall_hanging_sign', yaw=90),
        wall('white_banner', 'white_wall_banner'), wall('skeleton_skull', 'skeleton_wall_skull'),
        wall('copper_torch', 'copper_wall_torch'), wall('soul_torch', 'soul_wall_torch'),
        wall('dead_tube_coral_fan', 'dead_tube_coral_wall_fan'), wall('redstone_torch', 'redstone_wall_torch'))),
    Station('pairs', -1, 5, False, (
        Action('oak_door', pair='door'), Action('red_bed', yaw=-90, pair='bed'), Action('sunflower', pair='plant'),
        Action('iron_door', pair='door'), Action('tall_grass', pair='plant'), Action('rose_bush', pair='plant'),
        Action('pitcher_plant', pair='plant'), Action('ladder', 'air'), Action('wheat_seeds', 'air'))),
    Station('containers', -9, 5, False, (
        Action('chest'), Action('barrel'), Action('hopper'), Action('shulker_box'), Action('furnace'),
        Action('decorated_pot'), Action('brewing_stand'), Action('composter'),
        Action('apple', 'decorated_pot', deposit=True))),
    Station('water', 8, 5, False, (
        wet('oak_slab'), Action('lily_pad', support='water', ray=True), wet('oak_stairs'),
        wet('iron_trapdoor'), wet('copper_grate'), wet('sea_pickle'),
        Action('frogspawn', support='water', ray=True, yaw=0), wet('decorated_pot'), wet('lantern')), True),
)


class Registry:
    def __init__(self):
        meta = json.loads((FULL / 'meta.json').read_text())
        require((meta['id'], meta['protocol_version']) == ('26.4.1', 779), 'Expected 26.4.1 runtime')
        blocks, items = [FULL / 'data' / f'{name}.json' for name in ('blocks', 'items')]
        data = json.loads(blocks.read_text())
        self.blocks = {b['name'].removeprefix('minecraft:'): b for b in data['blocks']}
        self.props = [row[0] for row in data['states']]
        self.owner = [None] * len(self.props)
        for name, b in self.blocks.items():
            for state in range(b['state_min'], b['state_max'] + 1):
                self.owner[state] = name
        self.items = {i['name'].removeprefix('minecraft:'): i for i in json.loads(items.read_text())['items']}
        self.item_ids = {i['id'] for i in self.items.values()}
        require(len(self.owner) == 37840 and all(self.owner) and len(self.items) == 1686, 'Wrong registry size')
        registry = FULL / 'data' / 'registries.json'
        entities = json.loads(registry.read_text())['minecraft:block_entity_type']['entries']
        self.kinds = {key.removeprefix('minecraft:'): item['protocol_id'] for key, item in entities.items()}
        require(len(self.kinds) == 49 and self.kinds.keys() >= set(CONTAINERS), 'Wrong block entity registry')
        manifest = [digest(blocks), digest(items), digest(registry), Y, OFFSETS, CONTAINERS,
                    [asdict(group) for group in STATIONS]]
        self.version = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()

    def stack(self, item):
        entry = self.items[item]
        return [entry['id'], min(2, entry['max_stack_size'])]

    def state(self, number):
        require(type(number) is int and 0 <= number < len(self.owner), ('Unknown state', number))
        name = self.owner[number]
        props = dict(zip(self.blocks[name]['property_keys'], self.props[number], strict=True))
        return name, props


def mode_from_login(data):
    src = BytesIO(data)
    src.read(5)
    for _ in range(read_var(src.read)):
        src.read(read_var(src.read))
    for _ in range(3):
        read_var(src.read)
    src.read(3)
    read_var(src.read)
    src.read(read_var(src.read))
    return read_var(src.read)


def hotbar(data):
    """A menu contains 27 empty chest cells, 36 real player slots and a cursor."""
    src = BytesIO(data)
    read_var(src.read)
    read_var(src.read)
    require(read_var(src.read) == 63, 'Expected single chest')
    stacks = []
    for _ in range(64):
        n = read_var(src.read)
        item = read_var(src.read) if n else 0
        if n:
            require(0 < n <= 99 and item > 0 and src.read(2) == b'\0\0', 'Expected a plain test stack')
        stacks.append([item, n])
    require(not src.read() and not any(row[1] for row in stacks[:27] + stacks[-1:]), 'Chest or cursor occupied')
    return stacks[54:63]


class Builder(Explorer):
    def __init__(self, endpoint, trace, console):
        super().__init__(endpoint, trace, console=console)
        self.mode = None
        self.seq = 0
        self.overlay = {}

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play':
            if kind == 51:
                self.mode = mode_from_login(data)
            if kind == 40 and data[:1] == b'\x03':
                mode, = struct.unpack('>f', data[1:])
                require(mode in (0, 1), ('Unexpected game mode', mode))
                self.mode = int(mode)
                self.events_seen.append((kind, data))
            if kind in (9, 87):
                for x, y, z, state in changes(kind, data):
                    self.overlay[x, y, z] = state
            if kind == 47:
                cx, cz = struct.unpack('>ii', data[:8])
                self.overlay = {p: v for p, v in self.overlay.items() if (p[0] // 16, p[2] // 16) != (cx, cz)}
        return kind, data

    def switch(self, creative):
        if self.mode != int(creative):
            self.issue('gamemode ' + ('creative ' if creative else 'survival ') + PROBE)
            self.await_packet(40, lambda p: p[:1] == b'\x03', seconds=10)
        require(self.mode == int(creative), ('Unexpected mode', self.mode, creative))

    def state_at(self, pos, fresh=False):
        if not fresh and pos in self.overlay:
            return self.overlay[pos]
        return block_state(self.loaded[pos[0] // 16, pos[2] // 16], *pos)

    def click(self, hit, face=1, ray=False, yaw=180, pitch=30):
        self.seq += 1
        self.events_seen.clear()
        if ray:
            self.send(67, b'\0' + var(self.seq) + struct.pack('>ff', yaw, pitch))
        else:
            cursor = (.5, {0: 0., 1: 1., 3: .5}[face], 1. if face == 3 else .5)
            self.send(66, b'\0' + block(*hit) + var(face) + struct.pack('>fffBB', *cursor, 0, 0) + var(self.seq))
        self.send(13)
        ack = self.await_packet(5, seconds=12)
        require(ack == var(self.seq), ('Unexpected block acknowledgement', self.seq, ack.hex()))

    def inventory(self, station):
        self.click(station.chest)
        menu, rest = unvar(self.await_packet(61, seconds=8))
        require(menu > 0 and unvar(rest)[0] == 2, 'Expected generic 9x3 menu')
        slots = hotbar(self.await_packet(19, lambda data: unvar(data)[0] == menu, seconds=8))
        self.send(19, var(menu))
        self.send(13)
        return slots

    def act(self, station, slot):
        a = station.actions[slot]
        pitch = 40 if a.ray else -30 if a.face == 0 else 0 if a.face == 3 else 30
        self.send(54, struct.pack('>h', slot))
        self.send(31, struct.pack('>dddffB', station.x + .5, station.level, station.z + .5, a.yaw, pitch, 1))
        self.click(station.hit(slot), a.face, a.ray, a.yaw, pitch)


def setup(c):
    c.warp(0, Y + 2, 0)
    c.issue('gamerule minecraft:random_tick_speed 0')
    c.issue('time set day')
    c.issue(f'fill -13 {Y - 1} -10 13 {Y - 1} 10 grass_block')
    c.issue(f'fill -11 {Y - 1} -8 -4 {Y - 1} -2 farmland')
    c.issue(f'setblock -8 {Y - 1} -5 grass_block')
    c.issue(f'fill 5 {Y - 1} 2 12 {Y} 8 stone')
    for station in STATIONS:
        for i, a in enumerate(station.actions):
            if station.basin:
                x, _, z = station.point(i)
                c.issue(f'setblock {x} {Y} {z} water')
            elif a.support not in ('grass_block', 'farmland'):
                x, y, z = station.hit(i)
                c.issue(f'setblock {x} {y} {z} {a.support}')
        x, y, z = station.chest
        c.issue(f'setblock {x} {y} {z} chest')
    first = STATIONS[0]
    c.warp(first.x, first.level, first.z)


def fresh(endpoint, trace, console):
    c = Builder(endpoint, trace, console)
    try:
        c.login()
        c.phase('placement login')
        return c
    except BaseException:
        c.close()
        raise


def capture(endpoint, console, trace, reg):
    result = {}
    with closing(fresh(endpoint, trace, console)) as c:
        setup(c)
    previous = None
    for station in (*STATIONS, None):
        sleep(.6)
        with closing(fresh(endpoint, trace, console)) as c:
            if previous:
                if c.pos != (previous.x + .5, previous.level, previous.z + .5):
                    c.warp(previous.x, previous.level, previous.z)
                after = c.inventory(previous)
                entities = {}
                for slot, a in enumerate(previous.actions):
                    row = result[previous.name][slot]
                    row['reloaded'] = [c.state_at(pos, fresh=True) for pos in previous.cells(slot)]
                    row['saved_stack'] = after[slot]
                    if a.item in CONTAINERS:
                        pos = previous.point(slot)
                        key = pos[0] // 16, pos[2] // 16
                        if key not in entities:
                            entities[key] = wire_records(c.loaded[key])
                        entry = entities[key].get(pos)
                        row['block_entity'] = list(entry) if entry is not None else None
                print('Reloaded', previous.name, after, flush=True)
            if station is None:
                break
            c.switch(True)
            c.warp(station.x, station.level, station.z)
            for slot, a in enumerate(station.actions):
                item, count = reg.stack(a.item)
                c.send(57, struct.pack('>h', 36 + slot) + var(count) + var(item) + bytes(2))
            c.send(13)
            c.switch(station.creative)
            start = c.inventory(station)
            rows = []
            for slot, a in enumerate(station.actions):
                if not a.deposit:
                    hit = station.hit(slot)
                    name, props = reg.state(c.state_at(hit))
                    require(name == a.support.split('[')[0], ('Invalid support', hit, a.support, name))
                    if a.ray:
                        require(props['level'] == '0', ('Expected a source', hit, props))
                cells = station.cells(slot)
                rows.append(dict(before=[c.state_at(pos) for pos in cells], start_stack=start[slot]))
                c.act(station, slot)
            c.phase('settle ' + station.name)
            finish = c.inventory(station)
            for slot, row in enumerate(rows):
                row['live'] = [c.state_at(pos) for pos in station.cells(slot)]
                row['end_stack'] = finish[slot]
            require(c.seq == 11 + int(previous is not None), 'Missing sequence acknowledgements')
            print('Placed', station.name, finish, flush=True)
            result[station.name] = rows
            previous = station
    return result


def targets(group, slot, reg):
    a = group.actions[slot]
    name = a.result or a.item
    start = reg.stack(a.item)
    end = start.copy()
    if not group.creative and name != 'air':
        end[1] -= 1
        if not end[1]:
            end = [reg.items['bucket']['id'], 1] if a.item == 'powder_snow_bucket' else [0, 0]
    before = 'decorated_pot' if a.deposit else 'water' if a.wet else 'air'
    if a.pair:
        props = [{'part': 'foot'}, {'part': 'head'}] if a.pair == 'bed' else [{'half': 'lower'}, {'half': 'upper'}]
    else:
        props = [dict([a.props.split('=')]) if a.props else {}]
    return dict(before=before, result=name, props=props, start=start, end=end)


def container_target(reg, a):
    # Compare the initial chunk's public update tag, not private save data.
    tag = {}
    if a.item == 'decorated_pot':
        tag['sherds'] = {side: {'id': 'minecraft:brick'} for side in ('back', 'left', 'right', 'front')}
        if not a.wet:
            tag['item'] = {'id': 'minecraft:apple', 'count': 1}
    return [reg.kinds[a.item], tag]


def inspect(rows, reg):
    """Check actual states against broad expectations, independent of Java parity."""
    require(type(rows) is dict and set(rows) == {s.name for s in STATIONS}, 'Missing or extra station')
    checked, errors = {}, {}
    for group in STATIONS:
        batch = rows[group.name]
        require(type(batch) is list and len(batch) == len(group.actions) == 9, ('Wrong batch', group.name))
        for slot, row in enumerate(batch):
            a = group.actions[slot]
            label = f'{group.name}/{slot}/{a.item}'
            expected = targets(group, slot, reg)
            fields = {'start_stack', 'end_stack', 'saved_stack', 'before', 'live', 'reloaded'}
            if a.item in CONTAINERS:
                fields.add('block_entity')
            require(type(row) is dict and set(row) == fields, label)
            if a.item in CONTAINERS:
                entity = row['block_entity']
                require(entity is None or (type(entity) is list and len(entity) == 2 and type(entity[0]) is int
                        and entity[0] in reg.kinds.values() and type(entity[1]) is dict), (label, 'block entity'))
                key = label + '/block_entity'
                checked[key] = entity
                goal = container_target(reg, a)
                if json.dumps(entity, sort_keys=True) != json.dumps(goal, sort_keys=True):
                    errors[key] = dict(observed=entity, expected=goal)
            for field, goal in [('start_stack', 'start'), ('end_stack', 'end'), ('saved_stack', 'end')]:
                stack = row[field]
                require(type(stack) is list and len(stack) == 2 and all(type(v) is int for v in stack), (label, field))
                require(stack == [0, 0] or (stack[0] in reg.item_ids and stack[0] > 0 and 1 <= stack[1] <= 99),
                        ('Invalid stack', label, field, stack))
                key = f'{label}/{field}'
                checked[key] = stack
                if stack != expected[goal]:
                    errors[key] = dict(observed=stack, expected=expected[goal])
            for phase in ('before', 'live', 'reloaded'):
                require(type(row[phase]) is list and len(row[phase]) == len(group.cells(slot)), (label, phase))
                for i, value in enumerate(row[phase]):
                    key = f'{label}/{phase}/{i}'
                    checked[key] = value
                    name, props = reg.state(value)
                    target = expected['before'] if phase == 'before' else expected['result']
                    subset = ({'level': '0'} if a.wet else {}) if phase == 'before' else expected['props'][i]
                    if name != target or not subset.items() <= props.items():
                        errors[key] = dict(observed=[value, name, props], expected=[target, subset])
            if row['live'] != row['reloaded']:
                errors[label + '/reload'] = dict(live=row['live'], reloaded=row['reloaded'])
    return checked, errors


def record(kind, reg, host=None, workers=None, trace=False):
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'placements-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Placement run incomplete\n')
    binary = digest(REPORT.parent / 'bam-arm64') if host else None
    with (REPORT / f'placements-{kind}.txt').open('w') if trace else nullcontext() as log:
        if host:
            require(not host.startswith('-'), 'Invalid SSH host')
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(host, 'flat', 4, 2, full=True, reuse=work, workers=workers) as endpoint:
                    rows = capture(endpoint, None, log, reg)
            require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM build changed during recording')
        else:
            require(kind == 'java', 'Missing ARM host')
            with vanilla() as (endpoint, console):
                rows = capture(endpoint, console, log, reg)
    checked, errors = inspect(rows, reg)
    document = dict(endpoint=kind, source=BUNDLE_DIGEST, registry_and_plan=reg.version, binary=binary, rows=rows)
    pending.write_text(json.dumps(document, indent=2) + '\n')
    pending.replace(path)
    print(f'Recorded {kind}, {len(checked)} observations, {len(errors)} expectation failures')
    if errors:
        print(json.dumps(errors, indent=2))


def distinct_fields(items):
    require(len(items) == len(dict(items)), 'Duplicate field in recording')
    return dict(items)


def compare(reg, check):
    captures, failures = {}, {}
    binary = digest(REPORT.parent / 'bam-arm64')
    for kind in TARGETS:
        path = REPORT / f'placements-{kind}.json'
        require(path.is_file() and not path.with_suffix('.pending').exists(), ('Missing or unfinished capture', kind))
        data = json.loads(path.read_text(), object_pairs_hook=distinct_fields)
        require(type(data) is dict and set(data) == {'endpoint', 'source', 'registry_and_plan', 'binary', 'rows'},
                ('Invalid report', kind))
        require(data['endpoint'] == kind and data['source'] == BUNDLE_DIGEST and data['registry_and_plan'] == reg.version,
                ('Incompatible recording', kind))
        require(data['binary'] == (None if kind == 'java' else binary), ('Stale binary', kind))
        captures[kind], failures[kind] = inspect(data['rows'], reg)
    java, arm = (captures[k] for k in TARGETS)
    require(java.keys() == arm.keys(), 'Different observation sets')
    discrepancies = {k: dict(java=j, arm64=arm[k]) for k, j in java.items() if j != arm[k]}
    counts = {}
    for name, match in [('states', lambda key: not key.endswith(('_stack', '/block_entity'))),
                        ('inventory', lambda key: key.endswith('_stack')),
                        ('block_entities', lambda key: key.endswith('/block_entity'))]:
        keys = [k for k in java if match(k)]
        require(bool(keys), ('No checks', name))
        counts[name] = dict(matched=sum(k not in discrepancies for k in keys), total=len(keys))
    summary = dict(source=BUNDLE_DIGEST, binary=binary, registry_and_plan=reg.version,
                   actions=sum(len(s.actions) for s in STATIONS),
                   observations=counts, expectation_errors=failures, differences=discrepancies)
    (REPORT / 'placements-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if check:
        require(not discrepancies and not any(failures.values()), 'Placement parity failed')
        print('PASS complete Java and ARM placement observations and expectations')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--reference', action='store_true', help='Start the local disposable stock Java server')
    parser.add_argument('--host', help='Use an isolated scratch server via SSH on this ARM64 host')
    parser.add_argument('--workers', type=int, choices=range(1, 5), help='Override the ARM chunk worker count')
    parser.add_argument('--trace', action='store_true', help='Record clientbound packets for TraceCheck')
    parser.add_argument('--compare', action='store_true', help='Report observed differences from saved runs')
    parser.add_argument('--check', action='store_true', help='Require complete matching data and successful expectations')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run without -O, protocol decoders require assertions')
    if not (args.reference or args.host or args.compare or args.check):
        parser.error('Choose --reference, --host, --compare or --check')
    if args.host is not None and (not args.host.strip() or args.host.startswith('-')):
        parser.error('Invalid host')
    if args.workers and not args.host:
        parser.error('--workers requires --host')
    reg = Registry()
    if args.reference:
        record('java', reg, trace=args.trace)
    if args.host:
        record('arm64', reg, args.host, args.workers, args.trace)
    if args.compare or args.check:
        compare(reg, args.check)


if __name__ == '__main__':
    main()
