#!/usr/bin/env python3
"""Measure fluid motion and survival bucket operations on private 779 worlds.

--reference and --host HOST use separate fresh servers. --check compares raw
states and actual container slots. Only the temporary ARM test profile receives
level 3 to advance a frozen clock.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from hashlib import sha256
from math import atan2, degrees
from time import monotonic
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_dimensions import HOME, NETHER, Visitor
from beichen_placements import Y, distinct_fields, require
from beichen_redstone import Circuit, Data, tick_operator
from protocol import var
from reference import BUNDLE_DIGEST, digest, vanilla
from travel import block_state


# Wells cut into a stone platform above both generated surfaces.
TOP = Y - 1
CHEST = (1, Y, 1)
WELLS = [('slab', 0, -2, 180, 'water_bucket'), ('water', 0, 2, 0, 'water_bucket'),
         ('lava', -2, 0, 90, 'lava_bucket')]
CASES = {
    'run': [(-4+i, TOP, -6) for i in range(9)],
    'fall': [(6, TOP-i, -6) for i in range(4)],
    'water_pool': [(x, TOP, -4) for x in (-4, -3, -2)],
    'lava_pool': [(x, TOP, -4) for x in (0, 1, 2)],
    'onto_water': [(4, TOP-i, -4) for i in range(2)],
    'source_contact': [(x, TOP, 4) for x in (-4, -3)],
    'flow_contact': [(x, TOP, 4) for x in (-1, 0)],
    'basalt': [(2, TOP, 4), (3, TOP, 4), (2, TOP-1, 4)],
}
CHECKPOINTS = {HOME: (0, 4, 5, 29, 30, 59, 60, 89, 90, 119, 120),
               NETHER: (0, 4, 5, 9, 10, 19, 20, 29, 30, 39, 40, 50, 60, 70, 80)}
# Water placed by commands remains a valid fluid even in the Nether.
SETUP = [
    f'fill -6 {TOP-4} -7 7 {TOP} 6 stone',
    f'setblock 1 {Y} 1 chest',
    f'setblock 0 {TOP} -2 oak_slab[type=bottom]',
    f'setblock 0 {TOP} 2 air',
    f'setblock -2 {TOP} 0 air',
    f'fill -4 {TOP} -6 4 {TOP} -6 air',
    f'fill 6 {TOP-3} -6 6 {TOP} -6 air',
    f'setblock -3 {TOP} -4 air',
    f'setblock 1 {TOP} -4 air',
    f'setblock 2 {TOP-1} 4 soul_soil',
    f'setblock 3 {TOP} 4 blue_ice',
]
SOURCES = [
    f'setblock -4 {TOP} -6 lava',
    f'setblock 6 {TOP} -6 lava',
    f'setblock -4 {TOP} -4 water',
    f'setblock -2 {TOP} -4 water',
    f'setblock 0 {TOP} -4 lava',
    f'setblock 2 {TOP} -4 lava',
    f'setblock 4 {TOP-1} -4 water',
    f'setblock 4 {TOP} -4 lava',
    f'setblock -4 {TOP} 4 lava',
    f'setblock -3 {TOP} 4 water',
    f'setblock -1 {TOP} 4 lava[level=3]',
    f'setblock 0 {TOP} 4 water',
    f'setblock 2 {TOP} 4 lava',
]


class LiquidData(Data):
    def __init__(self):
        super().__init__()
        self.version = sha256(json.dumps([self.version, WELLS, CASES, CHECKPOINTS, SETUP, SOURCES, targets(self)],
                                         sort_keys=True).encode()).hexdigest()


class Channels(Circuit, Visitor):
    chest = CHEST

    def state_at(self, pos, fresh=False):
        if not fresh and pos in self.overlay:
            return self.overlay[pos]
        x, y, z = pos
        # block_state expects the Overworld's first section at Y=-64.
        return block_state(self.loaded[x // 16, z // 16], x, y - 64 if self.world == NETHER else y, z)

    def edit(self, cmd):
        self.issue(f'execute in {self.world} run {cmd}' if self.console else cmd)

    def position(self, destination):
        if self.world != destination:
            self.visit((destination, 0, Y + 2, 0), self.console)
            self.phase('entered ' + destination)
        else:
            self.warp(0, Y + 2, 0)
        self.switch(True)
        for cmd in SETUP:
            self.edit(cmd)
        self.edit(f'tp {self.name} 0.5 {Y} 0.5')
        self.phase('station', (0, 0), (.5, float(Y), .5))
        require(self.world == destination, ('Wrong dimension', self.world, destination))

    def select(self, i):
        self.send(54, struct.pack('>h', i))

    def buckets(self, reg, rows):
        for i, (_, _, _, _, item) in enumerate(WELLS):
            self.send(57, struct.pack('>h', 36 + i) + var(1) + var(reg.items[item]['id']) + bytes(2))
        self.send(57, struct.pack('>h', 44) + b'\0')
        self.select(8)
        self.send(13)
        self.switch(False)
        cells = [(x, TOP + dy, z) for _, x, z, _, _ in WELLS for dy in (0, 1)]

        def snapshot(label):
            self.select(8)
            inventory = self.inventory(self)
            states = [self.state_at(p) for p in cells]
            rows[label] = dict(states=states, slots=inventory[:3])
            print(self.world, label, states, inventory[:3], flush=True)

        snapshot('ready')
        for action in ('pour', 'scoop'):
            for i, (name, x, z, yaw, _) in enumerate(WELLS):
                self.select(i)
                # Aim past the exposed lip and at the back wall of each well.
                distance = 2.12 if name == 'slab' else 2.04
                pitch = degrees(atan2(distance if action == 'pour' else 1.76, 2.0))
                self.send(31, struct.pack('>dddffB', .5, Y, .5, yaw, pitch, 1))
                self.click((x, TOP, z), ray=True, yaw=yaw, pitch=pitch)
            snapshot(action)
        self.switch(True)

    def sources(self):
        # A click can be acknowledged before the server publishes its
        # end-of-frame changes. Require fresh observations of every setup
        # edit before taking tick zero, independently of the resulting IDs.
        cells = {tuple(map(int, cmd.split()[1:4])) for cmd in SOURCES}
        require(len(cells) == len(SOURCES) > 0, 'Duplicate or missing fluid sources')
        for pos in cells:
            self.overlay.pop(pos, None)
        for command in SOURCES:
            self.edit(command)
        self.click((0, TOP, 1))
        self.click((0, TOP, 1))
        deadline = monotonic() + 8
        while missing := cells.difference(self.overlay):
            require(monotonic() < deadline, ('Missing source updates', self.world, sorted(missing)))
            self.observe()

    def table(self, reg, results):
        rows = {}
        results[self.world] = rows
        self.freeze(True)
        try:
            self.buckets(reg, rows)
            self.sources()
            last = 0
            for now in CHECKPOINTS[self.world]:
                for _ in range(now-last):
                    self.step()
                last = now
                state = {case: [self.state_at(pos) for pos in cells] for case, cells in CASES.items()}
                rows[str(now)] = state
                print(self.world, now, state, flush=True)
        finally:
            self.freeze(False)
        self.phase('thaw ' + self.world)


def capture(endpoint, console, trace, reg):
    result = {}
    with closing(Channels(endpoint, trace, console)) as c:
        c.login()
        c.phase('fluid login')
        for world in (HOME, NETHER):
            c.position(world)
            c.table(reg, result)
    return result


def targets(reg):
    rows = {}
    empty = reg.raw('air')
    water, lava = reg.raw('water'), reg.raw('lava')
    bucket = reg.stack('bucket')
    bucket[1] = 1
    initial = [reg.stack(item) for _, _, _, _, item in WELLS]
    dry = [reg.raw('oak_slab'), empty, empty, empty, empty, empty]
    for world, times in CHECKPOINTS.items():
        warm = world == NETHER
        delay, drop = (10, 1) if warm else (30, 2)
        states = [reg.raw('oak_slab', waterlogged=not warm), empty, empty if warm else water, empty, lava, empty]
        after = [bucket, bucket, initial[2]] if warm else initial
        board = dict(ready=dict(states=dry, slots=initial), pour=dict(states=states, slots=[bucket] * 3),
                     scoop=dict(states=dry, slots=after))
        for t in times:
            count = t // delay
            board[str(t)] = dict(
                run=[reg.raw('lava', level=i*drop) if i <= count and i*drop < 8 else empty for i in range(9)],
                fall=[lava] + [reg.raw('lava', level=8) if i <= count else empty for i in range(1, 4)],
                water_pool=[water, water if t >= 5 else empty, water],
                lava_pool=[lava, reg.raw('lava', level=drop) if count else empty, lava],
                onto_water=[lava, reg.raw('stone') if count else water],
                source_contact=[reg.raw('obsidian'), water],
                flow_contact=[reg.raw('cobblestone'), water],
                basalt=[reg.raw('basalt'), reg.raw('blue_ice'), reg.raw('soul_soil')])
        rows[world] = board
    return rows


def inspect(rows, reg):
    goals = targets(reg)
    require(type(rows) is dict and set(rows) == set(goals), 'Missing or extra dimension')
    observed, errors = {}, {}
    for world, board in goals.items():
        actual = rows[world]
        require(type(actual) is dict and set(actual) == set(board), ('Wrong checkpoints', world))
        for label, goal in board.items():
            row = actual[label]
            require(type(row) is dict and set(row) == set(goal), ('Wrong channels', world, label))
            for name, expected in goal.items():
                values = row[name]
                path = f'{world}/{label}/{name}'
                require(type(values) is list and len(values) == len(expected), ('Wrong sample size', path))
                for i, (raw, target) in enumerate(zip(values, expected, strict=True)):
                    key = f'{path}/{i}'
                    if name == 'slots':
                        require(type(raw) is list and len(raw) == 2 and all(type(v) is int for v in raw)
                                and ((raw[0] in reg.item_ids and 1 <= raw[1] <= 99) or raw == [0, 0]), key)
                    else:
                        reg.state(raw)
                    observed[key] = raw
                    if raw != target:
                        errors[key] = dict(observed=raw, expected=target)
    return observed, errors


def record(reg, host, workers, trace):
    kind = 'arm64' if host else 'java'
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'fluids-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Fluid run incomplete\n')
    binary = digest(REPORT.parent / 'bam-arm64') if host else None
    with (REPORT / f'fluids-{kind}.txt').open('w') if trace else nullcontext() as log:
        if host:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
            with fixture(ssh, full=True) as work:
                tick_operator(ssh, work[0])
                with candidate(host, 'vanilla', 4, 3, full=True, reuse=work, workers=workers) as endpoint:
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
        path = REPORT / f'fluids-{kind}.json'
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
    for name in [*CASES, 'states', 'slots']:
        keys = [k for k in java if k.split('/')[2] == name]
        require(keys, ('No observations', name))
        counts[name] = dict(matched=sum(k not in diff for k in keys), total=len(keys))
    require(sum(c['total'] for c in counts.values()) == len(java), 'Unclassified observation')
    summary = dict(source=BUNDLE_DIGEST, binary=binary, registry_and_plan=reg.version,
                   observations=counts, expectation_errors=failures, differences=diff)
    (REPORT / 'fluids-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if check:
        require(not diff and not any(failures.values()), 'Fluid parity failed')
        print('PASS complete Java and ARM fluids observations and expectations')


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
    reg = LiquidData()
    if args.reference:
        record(reg, None, None, args.trace)
    if args.host:
        record(reg, args.host, args.workers, args.trace)
    if args.compare or args.check:
        compare(reg, args.check)


if __name__ == '__main__':
    main()
