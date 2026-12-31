#!/usr/bin/env python3
"""Inspect airborne gravity entities across one cold, controlled 779 world restart."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager, nullcontext
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import json
import struct
import subprocess

from anvil import read_entities
from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_placements import distinct_fields, require
from beichen_redstone import Data, tick_operator
from beichen_schedule import COLUMN, SEAT, Station, X, Y, Z, pause_before_login
from protocol import read_var, window
from reference import BUNDLE_DIGEST, digest, vanilla_restarts


COLUMNS = {
    'sand': (-5, 12, -2, 'sand'),
    'red_sand': (-2, 10, -2, 'red_sand'),
    'gravel': (2, 8, -2, 'gravel'),
    'powder': (5, 6, -2, 'blue_concrete_powder'),
    'anvil': (-4, 1, 3, 'anvil[facing=east]'),
    'chipped': (0, 1, 3, 'chipped_anvil[facing=west]'),
    'damaged': (4, 1, 3, 'damaged_anvil[facing=south]'),
}
FLOOR = f'fill {X-6} {Y-1} {Z-4} {X+6} {Y-1} {Z+4} stone'
FALL_TYPE = json.loads((FULL/'data/registries.json').read_text())['minecraft:entity_type']['entries']['minecraft:falling_block']['protocol_id']


def entity_rows(folder):
    return [e for e in read_entities(folder, *COLUMN) if e.get('id') == 'minecraft:falling_block']


class Fall(Station):
    def __init__(self, *args):
        super().__init__(*args)
        self.added = []
        self.active = {}
        self.removed = []
        self.identities = {}
        self.health = None
        self.impact_health = None
        self.hits = []
        self.origins = {}
        self.speeds = set()

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play' and kind == 51:
            self.player_id = struct.unpack('>i', data[:4])[0]
        if self.state == 'play' and kind == 107:
            self.health = struct.unpack('>f', data[:4])[0]
            # Record the damage result itself. On Peaceful, regeneration
            # can send a second health packet in the very same game tick.
            if self.hits and self.impact_health is None:
                self.impact_health = self.health
        if self.state == 'play' and kind == 26:
            source = BytesIO(data)
            eid = read_var(source.read)
            if eid == self.player_id:
                key = read_var(source.read)
                self.hits.append(self.tables['minecraft:damage_type'][key])
        if self.state == 'play' and kind == 1:
            stream = BytesIO(data)
            eid = read_var(stream.read)
            uid = stream.read(16)
            variant = read_var(stream.read)
            if variant == FALL_TYPE:
                x, y, z = struct.unpack('>ddd', stream.read(24))
                vel = stream.read(1)
                if vel != b'\0':
                    vel += stream.read(5)
                    if vel[0] & 4:
                        read_var(stream.read)
                stream.read(3)
                raw = read_var(stream.read)
                require(not stream.read(), 'Trailing bytes in AddEntity')
                if (int(x//16), int(z//16)) == COLUMN and y > Y-2:
                    require(eid not in self.active, 'Duplicate falling entity')
                    entry = [x-X, y-Y, z-Z, raw, vel.hex()]
                    self.active[eid] = uid
                    self.identities[x-X, z-Z] = uid
                    self.added.append(entry)
        elif self.state == 'play' and kind == 102:
            stream = BytesIO(data)
            eid = read_var(stream.read)
            if eid in self.active:
                require(stream.read(2) == bytes((8, 10)), 'Wrong falling-block start position serializer')
                packed, = struct.unpack('>Q', stream.read(8))
                x = ((packed >> 38) + 2**25) % 2**26 - 2**25
                z = (((packed >> 12) & (2**26-1)) + 2**25) % 2**26 - 2**25
                y = ((packed & 4095) + 2048) % 4096 - 2048
                pos = [x-X, y-Y, z-Z]
                require(self.origins.setdefault(eid, pos) == pos and stream.read() == b'\xff',
                        'Conflicting or malformed start positions')
        elif self.state == 'play' and kind == 104:
            stream = BytesIO(data)
            eid = read_var(stream.read)
            if eid in self.active:
                require(len(stream.read()) == 6, 'Wrong falling-block velocity')
                self.speeds.add(eid)
        elif self.state == 'play' and kind == 79:
            stream = BytesIO(data)
            for _ in range(read_var(stream.read)):
                eid = read_var(stream.read)
                if eid in self.active:
                    self.removed.append(self.active.pop(eid))
        return kind, data

    def capture(self, rows, key, fresh=False):
        row = {}
        for name, (x, h, z, _) in COLUMNS.items():
            row[name] = [self.state_at((X+x,Y+dy,Z+z), fresh=fresh) for dy in (h, 0)]
        rows[key] = row
        print(key, 'active', len(self.active), 'states', [v[1] for v in row.values()], flush=True)

    def begin(self, rows, reg):
        self.login()
        self.phase('gravity login')
        self.switch(True)
        self.warp(X, Y+2, Z)
        self.issue(FLOOR)
        self.warp(X, Y, Z)
        self.hold(reg)
        self.freeze(True)
        for x, h, z, spec in COLUMNS.values():
            self.issue(f'setblock {X+x} {Y+h} {Z+z} {spec}')
        for n in range(1, 6):
            self.step()
            self.capture(rows, f'drop_{n}')
        print('first spawn', self.added, flush=True)

    def finish(self, rows):
        self.login()
        require(self.await_packet(131, seconds=18) == struct.pack('>f?', 20, True),
                'The saved fixture was already ticking at login')
        deadline = monotonic() + 65
        while self.batch is not None or self.center != COLUMN or self.loaded.keys() != window(COLUMN, 2) or not self.pos:
            require(monotonic() < deadline, ('Missing terrain', self.center, self.pos, len(self.loaded)))
            self.observe()
        require(self.pos == SEAT, ('Wrong saved position', self.pos, SEAT))
        self.capture(rows, 'restored', fresh=True)
        for n in range(1, 31):
            self.step()
            self.capture(rows, str(n))
        print('second spawn', self.added, flush=True)


    def impact(self):
        self.switch(False)
        self.issue("gamerule minecraft:natural_health_regeneration false")
        checks = []
        for dx in (1, 0):
            self.issue(f'setblock {X+dx} {Y+4} {Z} anvil')
            for _ in range(16):
                self.step()
            checks.append([self.impact_health if self.hits else self.health, self.hits.copy()])
            print('impact', dx, checks[-1], flush=True)
        return checks


def normalize_saved(reg, records):
    rows, identities = [], {}
    for entry in records:
        x, y, z = entry['Pos']
        if y < Y - 2:
            continue
        block = entry.get('BlockState')
        if type(block) is str:
            state = reg.raw(block.removeprefix('minecraft:'))
        else:
            require(type(block) is dict and type(block.get('id')) is str, 'Missing block state')
            state = reg.raw(block['id'].removeprefix('minecraft:'), **block.get('properties', {}))
        require((x-X, z-Z) not in identities, 'Duplicate falling entity in a column')
        uid = entry.get('UUID')
        require(type(uid) is bytes and len(uid) == 16, 'Missing falling UUID')
        identities[x-X, z-Z] = uid
        rows.append([x-X, y-Y, z-Z, state, entry['Motion'], entry['Time'], entry['fall_distance'],
                     entry['HurtEntities'], entry['FallHurtAmount'], entry['FallHurtMax'],
                     entry['DropItem'], entry['CancelDrop'], entry['OnGround']])
    return sorted(rows), identities


def capture(launch, reg, log):
    rows, saved = {}, []

    def closed(world):
        saved.extend(entity_rows(world / 'dimensions/minecraft/overworld/entities'))

    with launch(closed) as (endpoint, console), closing(Fall(endpoint, log, console)) as first:
        first.begin(rows, reg)
    stored, ids = normalize_saved(reg, saved)
    with launch(None) as (endpoint, console), closing(Fall(endpoint, log, console)) as second:
        if console:
            console('tick freeze')
        else:
            pause_before_login(endpoint)
        second.finish(rows)
        same = first.identities == ids == second.identities and len(set(ids.values())) == len(COLUMNS)
        removed = len(second.removed) == len(COLUMNS) and set(second.removed) == set(ids.values())
        result = dict(wire=rows, saved=stored, spawn=sorted(first.added), resume=sorted(second.added),
                      origins=sorted(first.origins.values()), identity=same, removed=removed,
                      motion_updates=[len(first.speeds), len(second.speeds)])
        result['impact'] = second.impact()
    return result


def record_java(reg, log):
    with vanilla_restarts(distance=3) as launch:
        return capture(lambda closed: launch(on_saved=closed), reg, log)


def record_arm(reg, log, host, workers):
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    with fixture(ssh, full=True) as work:
        tick_operator(ssh, work[0], clock=True)

        @contextmanager
        def launch(closed):
            with candidate(host, 'flat', 4, 2, full=True, reuse=work, workers=workers) as endpoint:
                yield endpoint, None
            if closed:
                with TemporaryDirectory(dir=REPORT) as tmp:
                    region = 'r.-1.-1.mca'
                    folder = Path(tmp) / 'dimensions/minecraft/overworld/entities'
                    folder.mkdir(parents=True)
                    with (folder / region).open('wb') as dest:
                        subprocess.run([*ssh, f'cd {work[0]}/world/dimensions/minecraft/overworld/entities && '
                                        f'test -f {region} && test ! -L {region} && '
                                        f'test "$(stat -c%s {region})" -le 33554432 && cat {region}'],
                                       stdout=dest, check=True)
                    closed(Path(tmp))

        return capture(launch, reg, log)


def motion(height):
    y = Y + height
    speed = 0.
    drag = struct.unpack('>f', struct.pack('>f', .98))[0]
    n = 0
    while y > Y:
        speed -= .04
        y += speed
        speed *= drag
        n += 1
        if n == 4:
            stop, velocity = y, speed
    return stop, velocity, n - 4


def packed_velocity(vy):
    # This fixture's only nonzero speed has magnitude below one.
    require(-1 < vy < 0, vy)
    zero, y = 16383, round((vy + 1)*16383)
    value = 1 | (zero << 3) | (y << 18) | (zero << 33)
    return (struct.pack('<H', value & 65535) + struct.pack('>I', value >> 16)).hex()


def targets(reg):
    frames = [*(f'drop_{n}' for n in range(1, 6)), 'restored', *map(str, range(1, 31))]
    wire = {label: {} for label in frames}
    spawn, resume, saved = [], [], []
    air = reg.raw('air')
    for label, (x, height, z, spec) in COLUMNS.items():
        block = spec.split('[')[0]
        props = {'facing': spec.split('=')[1][:-1]} if '[' in spec else {}
        raw = reg.raw(block, **props)
        mid, vy, landed = motion(height)
        hurt = int(block.endswith('anvil'))
        spawn.append([x+.5, float(height), z+.5, raw, '00'])
        resume.append([x+.5, mid-Y, z+.5, raw, packed_velocity(vy)])
        saved.append([x+.5, mid-Y, z+.5, raw, [0., vy, 0.], 4, Y+height-mid, hurt, 2.*hurt, 40, 1, 0, 0])
        for frame in frames:
            placed = frame.isnumeric() and int(frame) >= landed
            wire[frame][label] = [raw if frame == 'drop_1' else air, raw if placed else air]
    origins = sorted([x, h, z] for x, h, z, _ in COLUMNS.values())
    return dict(wire=wire, spawn=sorted(spawn), resume=sorted(resume), saved=sorted(saved),
                origins=origins, motion_updates=[len(COLUMNS), len(COLUMNS)],
                identity=True, removed=True, impact=[[20., []], [14., ['minecraft:falling_anvil']]])


class GravityData(Data):
    def __init__(self):
        super().__init__()
        plan = [self.version, COLUMN, SEAT, COLUMNS, FLOOR, FALL_TYPE, "impact-health", targets(self)]
        self.version = sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def inspect(value, reg):
    goal = targets(reg)
    require(type(value) is dict and value.keys() == goal.keys(), 'Incomplete gravity recording')
    observed, failures = {}, {}

    def add(path, actual, expected):
        observed[path] = actual
        if type(actual) is not type(expected) or actual != expected:
            failures[path] = dict(actual=actual, expected=expected)

    rows = value['wire']
    require(type(rows) is dict and rows.keys() == goal['wire'].keys(), 'Missing simulation samples')
    for frame, expected in goal['wire'].items():
        row = rows[frame]
        require(type(row) is dict and row.keys() == expected.keys(), ('Wrong column set', frame))
        for name, states in expected.items():
            require(type(row[name]) is list and len(row[name]) == 2, ('Wrong samples', name))
            for i, state in enumerate(row[name]):
                reg.state(state)
                add(f'wire/{frame}/{name}/{i}', state, states[i])
    for group in ('spawn', 'resume', 'saved', 'origins', 'impact'):
        records = value[group]
        require(type(records) is list and len(records) <= 256, ('Wrong entries', group))
        for i, expected in enumerate(goal[group]):
            actual = records[i] if i < len(records) else None
            if actual is not None:
                require(type(actual) is list and len(actual) == len(expected), ('Malformed record', group, i))
                for a, e in zip(actual, expected, strict=True):
                    require(type(a) is type(e), ('Wrong type', group, i))
                    if type(e) is list:
                        require(all(type(v) is (float if group == 'saved' else str) for v in a), ('Wrong vector', group, i))
                if group not in ('impact', 'origins'):
                    reg.state(actual[3])
            add(f'{group}/{i}', actual, expected)
        add(f'{group}/extra', records[len(goal[group]):], [])
    counts = value['motion_updates']
    require(type(counts) is list and len(counts) == 2 and all(type(n) is int for n in counts), 'Motion counts')
    for i, expected in enumerate(goal['motion_updates']):
        add(f'motion_updates/{i}', counts[i], expected)
    for key in ('identity', 'removed'):
        add(key, value[key], True)
    return observed, failures


def record(reg, host, workers, trace):
    kind = 'arm64' if host else 'java'
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'gravity-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Gravity run incomplete\n')
    binary = digest(REPORT.parent / 'bam-arm64') if host else None
    with (REPORT / f'gravity-{kind}.txt').open('w') if trace else nullcontext() as log:
        rows = record_arm(reg, log, host, workers) if host else record_java(reg, log)
    if host:
        require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM binary changed during recording')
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
        path = REPORT / f'gravity-{kind}.json'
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
    for name in ('wire', 'spawn', 'resume', 'saved', 'origins', 'motion_updates', 'impact', 'identity', 'removed'):
        keys = [k for k in java if k.split('/')[0] == name]
        require(keys, ('No observations', name))
        counts[name] = dict(matched=sum(k not in diff for k in keys), total=len(keys))
    require(sum(c['total'] for c in counts.values()) == len(java), 'Unclassified observation')
    summary = dict(source=BUNDLE_DIGEST, binary=binary, registry_and_plan=reg.version,
                   observations=counts, expectation_errors=failures, differences=diff)
    (REPORT / 'gravity-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if check:
        require(not diff and not any(failures.values()), 'Gravity parity failed')
        print('PASS complete Java and ARM gravity observations and expectations')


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
    reg = GravityData()
    if args.reference:
        record(reg, None, None, args.trace)
    if args.host:
        record(reg, args.host, args.workers, args.trace)
    if args.compare or args.check:
        compare(reg, args.check)


if __name__ == '__main__':
    main()
