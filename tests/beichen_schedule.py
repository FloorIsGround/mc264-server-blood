#!/usr/bin/env python3
"""Compare saved 779 timer records and their effects across a real process restart.

Each recording uses the same private world for two sequential launches. The
first process stops while the station has live fluid, redstone and gravity
timers. The second shows the saved states before advancing one tick at a time.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
import struct
import subprocess

from anvil import read_record
from beichen import REPORT, candidate, fixture
from beichen_placements import distinct_fields, require
from beichen_redstone import Circuit, Data, tick_operator
from protocol import var, window
from reference import BUNDLE_DIGEST, digest, vanilla_restarts


X, Y, Z = -248, 208, -248
COLUMN = X // 16, Z // 16
SEAT = X + .5, float(Y), Z + .5
CELLS = {
    'lever': (-2, 0, -2), 'relay': (-1, 0, -2), 'lamp': (0, 0, -2),
    'stone': (-2, 0, 2), 'oak': (2, 0, 2),
    'sand': (-4, 4, 0), 'gravel': (4, 4, 0),
    'land_sand': (-4, 0, 0), 'land_gravel': (4, 0, 0),
    'fall_source': (6, -1, -5), 'fall_first': (6, -2, -5), 'fall_second': (6, -3, -5),
    'lava': (-4, -1, -5), 'warm': (-3, -1, -5), 'future': (-2, -1, -5),
    'water': (-4, -1, 5), 'new_water': (-3, -1, 5), 'end_water': (-2, -1, 5),
}
SUPPORT = {
    'lever': 'lever[face=floor,facing=north]', 'relay': 'repeater[delay=4,facing=west]',
    'lamp': 'redstone_lamp', 'stone': 'stone_button[face=floor,facing=north]',
    'oak': 'oak_button[face=floor,facing=north]',
}
MOMENTS = (1, 2, 3, 4, 5, 6, 7, 8, 12, 14, 15, 16, 18, 19, 20, 25, 28, 29, 30, 35)


def point(name):
    x, y, z = CELLS[name]
    return X + x, Y + y, Z + z


def station(name, spec):
    x, y, z = point(name)
    return f'setblock {x} {y} {z} {spec}'


def prepare():
    yield f'fill {X-6} {Y-5} {Z-6} {X+7} {Y-1} {Z+6} stone'
    yield f'fill {X+6} {Y-4} {Z-5} {X+6} {Y-1} {Z-5} air'
    yield f'fill {X-4} {Y-1} {Z-5} {X-1} {Y-1} {Z-5} air'
    yield f'fill {X-4} {Y-1} {Z+5} {X-2} {Y-1} {Z+5} air'
    for cell, spec in SUPPORT.items():
        yield station(cell, spec)


def pause_before_login(endpoint):
    # The Java reference runs "tick freeze" on the console before login.
    # With remote administration disabled, do the same at the untouched
    # flat-world spawn, outside the simulation distance of the fixture.
    with closing(Circuit(endpoint, None, None)) as timer:
        timer.name = 'WorkshopProbe'
        timer.login()
        timer.phase('clock controller')
        require(COLUMN not in timer.loaded, 'Clock controller must not load the test column')
        timer.freeze(True)


class Station(Circuit):
    def step(self):
        self.issue('tick step 1')
        require(self.await_packet(132, seconds=8) == var(1), 'Step not accepted')
        sleep(.12)
        self.click((X, Y - 1, Z + 1))
        self.click((X, Y - 1, Z + 1))

    def snapshot(self, rows, label, fresh=False):
        require(label not in rows, ('Duplicate observation', label))
        values = {key: self.state_at(point(key), fresh=fresh) for key in CELLS}
        rows[label] = values
        print(label, list(values.values()), flush=True)

    def create(self, rows, reg):
        self.login()
        self.phase('station login')
        self.switch(True)
        self.warp(X, Y + 2, Z)
        for command in prepare():
            self.issue(command)
        self.warp(X, Y, Z)
        self.send(54, bytes(2))
        self.hold(reg)
        self.freeze(True)
        self.issue(station('lava', 'lava'))
        self.issue(station('fall_source', 'lava'))
        for _ in range(30):
            self.step()
        self.snapshot(rows, 'initial')
        for name in ('lever', 'stone', 'oak'):
            self.click(point(name))
        for name in ('sand', 'gravel', 'water', 'end_water'):
            self.issue(station(name, 'water' if 'water' in name else name))
        self.step()
        self.snapshot(rows, 'stop')

    def resume(self, rows):
        self.login()
        require(self.await_packet(131, seconds=18) == struct.pack('>f?', 20, True),
                'The saved fixture was already ticking at login')
        deadline = monotonic() + 65
        while self.batch is not None or self.center != COLUMN or self.loaded.keys() != window(COLUMN, 2) or not self.pos:
            require(monotonic() < deadline, ('Missing saved terrain', self.center, self.pos, len(self.loaded)))
            self.observe()
        require(self.pos == SEAT, ('Wrong saved position', self.pos, SEAT))
        self.snapshot(rows, 'reloaded', fresh=True)
        for n in range(1, max(MOMENTS) + 1):
            self.step()
            if n in MOMENTS:
                self.snapshot(rows, str(n))


def saved(folder):
    root = read_record(folder, *COLUMN)
    require(root and root['status'] == 'minecraft:full', 'Missing saved full station')
    record = {}
    for category in ('block_ticks', 'fluid_ticks'):
        ticks = []
        for row in root.get(category, []):
            if Y - 5 <= row['y'] <= Y + 4:
                ticks.append([row['x']-X, row['y']-Y, row['z']-Z, row['i'], row['t'], row['p']])
        record[category] = sorted(ticks)
    print('saved', record, flush=True)
    return record


def record_java(reg, log):
    rows, records = {}, {}
    with vanilla_restarts(distance=3) as launch:
        def inspect_save(world):
            records.update(saved(world / 'dimensions/minecraft/overworld/region'))

        with launch(on_saved=inspect_save) as (endpoint, console), closing(Station(endpoint, log, console)) as c:
            c.create(rows, reg)
        with launch() as (endpoint, console), closing(Station(endpoint, log, console)) as c:
            console('tick freeze')
            c.resume(rows)
    return dict(wire=rows, saved=records)


def record_arm(reg, log, host, workers):
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    rows = {}
    with fixture(ssh, full=True) as work:
        tick_operator(ssh, work[0], clock=True)

        def launch():
            return candidate(host, 'flat', 4, 2, full=True, reuse=work, workers=workers)

        with launch() as endpoint, closing(Station(endpoint, log, None)) as c:
            c.create(rows, reg)
        # Request only the closed test region from this invocation's disposable fixture.
        with TemporaryDirectory(dir=REPORT) as tmp:
            region = 'r.-1.-1.mca'
            with (Path(tmp) / region).open('wb') as dest:
                subprocess.run([*ssh, f'cd {work[0]}/world/dimensions/minecraft/overworld/region && '
                                f'test -f {region} && test ! -L {region} && '
                                f'test "$(stat -c%s {region})" -le 33554432 && cat {region}'],
                               stdout=dest, check=True)
            records = saved(tmp)
        with launch() as endpoint, closing(Station(endpoint, log, None)) as c:
            pause_before_login(endpoint)
            c.resume(rows)
    return dict(wire=rows, saved=records)


def targets(reg):
    def timer(name, kind, delay, priority=0):
        return [*CELLS[name], 'minecraft:' + kind, delay, priority]

    blocks = [
        timer('sand', 'sand', 1), timer('gravel', 'gravel', 1),
        timer('stone', 'stone_button', 19), timer('oak', 'oak_button', 29),
        timer('relay', 'repeater', 7, -1)]
    fluids = [timer(k, 'lava', 29) for k in ('fall_source', 'fall_first', 'lava', 'warm')]
    fluids += [timer(k, 'water', 4) for k in ('water', 'end_water')]
    values = {}
    raw, air = reg.raw, reg.raw('air')

    def control(block, on):
        return raw(block, face='floor', facing='north', powered=on)

    for label in ('initial', 'stop', 'reloaded', *map(str, MOMENTS)):
        t = int(label) if label.isnumeric() else 0
        armed = label != 'initial'
        values[label] = dict(
            lever=control('lever', armed), relay=raw('repeater', delay=4, facing='west', powered=t >= 7),
            lamp=raw('redstone_lamp', lit=t >= 7),
            stone=control('stone_button', armed and t < 19), oak=control('oak_button', armed and t < 29),
            sand=raw('sand') if armed and not t else air, gravel=raw('gravel') if armed and not t else air,
            land_sand=raw('sand') if t >= 15 else air, land_gravel=raw('gravel') if t >= 15 else air,
            fall_source=raw('lava'), fall_first=raw('lava', level=8),
            fall_second=raw('lava', level=8) if t >= 29 else air,
            lava=raw('lava'), warm=raw('lava', level=2), future=raw('lava', level=4) if t >= 29 else air,
            water=raw('water') if armed else air, new_water=raw('water') if t >= 4 else air,
            end_water=raw('water') if armed else air)
    return dict(wire=values, saved=dict(block_ticks=sorted(blocks), fluid_ticks=sorted(fluids)))


class ScheduleData(Data):
    def __init__(self):
        super().__init__()
        plan = [self.version, COLUMN, SEAT, CELLS, list(prepare()), MOMENTS, targets(self)]
        self.version = sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def inspect(value, reg):
    goal = targets(reg)
    require(type(value) is dict and value.keys() == goal.keys(), 'Incomplete schedule recording')
    observed, failures = {}, {}

    def add(path, actual, expected):
        observed[path] = actual
        if actual != expected:
            failures[path] = dict(actual=actual, expected=expected)

    for section in ('wire', 'saved'):
        rows = value[section]
        require(type(rows) is dict and rows.keys() == goal[section].keys(), ('Wrong stages', section))
    for stage, expected in goal['wire'].items():
        row = value['wire'][stage]
        require(type(row) is dict and row.keys() == expected.keys(), ('Wrong cell set', stage))
        for name, target in expected.items():
            reg.state(row[name])
            add('wire/' + stage + '/' + name, row[name], target)
    for group, expected in goal['saved'].items():
        ticks = value['saved'][group]
        require(type(ticks) is list and len(ticks) <= 65536, ('Wrong timer list', group))
        indexed = {}
        for tick in ticks:
            require(type(tick) is list and len(tick) == 6 and type(tick[3]) is str
                    and all(type(n) is int for n in tick[:3] + tick[4:]), ('Malformed timer', group))
            pos = tuple(tick[:3])
            require(pos not in indexed, ('Duplicate position', group, pos))
            indexed[pos] = tick
        for row in expected:
            pos = tuple(row[:3])
            add('saved/' + group + '/' + str(pos), indexed.pop(pos, None), row)
        add('saved/' + group + '/extra', sorted(indexed.values()), [])
    return observed, failures


def record(reg, host, workers, trace):
    kind = 'arm64' if host else 'java'
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'schedule-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Schedule run incomplete\n')
    binary = digest(REPORT.parent / 'bam-arm64') if host else None
    with (REPORT / f'schedule-{kind}.txt').open('w') if trace else nullcontext() as log:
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
        path = REPORT / f'schedule-{kind}.json'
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
    for name, prefix in [('wire', 'wire/'), ('block_ticks', 'saved/block_ticks/'), ('fluid_ticks', 'saved/fluid_ticks/')]:
        keys = [k for k in java if k.startswith(prefix)]
        require(keys, ('No observations', name))
        counts[name] = dict(matched=sum(k not in diff for k in keys), total=len(keys))
    require(sum(c['total'] for c in counts.values()) == len(java), 'Unclassified observation')
    summary = dict(source=BUNDLE_DIGEST, binary=binary, registry_and_plan=reg.version,
                   observations=counts, expectation_errors=failures, differences=diff)
    (REPORT / 'schedule-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if check:
        require(not diff and not any(failures.values()), 'Schedule parity failed')
        print('PASS complete Java and ARM schedule observations and expectations')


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
    reg = ScheduleData()
    if args.reference:
        record(reg, None, None, args.trace)
    if args.host:
        record(reg, args.host, args.workers, args.trace)
    if args.compare or args.check:
        compare(reg, args.check)


if __name__ == '__main__':
    main()
