#!/usr/bin/env python3
"""Compare 779 redstone transitions one world tick at a time in disposable worlds.

Run --reference and --host HOST separately, then --check. The private ARM
fixture grants its synthetic player level 3 for /tick only during this run.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from hashlib import md5, sha256
from time import sleep
from uuid import UUID
import json
import struct
import subprocess

from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_placements import Builder, Registry, Y, distinct_fields, require
from protocol import block, unvar, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla

# Every circuit lies within creative reach. Both axes cross chunk boundaries.
CELLS = {
    'switch': (-3, -2), 'near': (-2, -2), 'relay': (-1, -2), 'far': (0, -2), 'lamp': (1, -2),
    'bulb': (-3, -3), 'observed': (4, -2), 'observer': (3, -2), 'pulse': (2, -2),
    'stone_button': (-3, 2), 'stone_wire': (-2, 2), 'stone_lamp': (-1, 2),
    'oak_button': (3, 2), 'oak_wire': (2, 2), 'oak_lamp': (1, 2), 'dot': (0, 4),
    'motor': (0, 0), 'piston': (-1, 0), 'front': (-2, 0), 'pushed': (-3, 0),
    'sticky': (1, 0), 'grip': (2, 0), 'pulled': (3, 0),
}
CONTROLS = ('switch', 'motor', 'stone_button', 'oak_button')
OBSERVE = ['observed', 'observer', 'pulse']
LINE = ['switch', 'near', 'relay', 'far', 'lamp', 'bulb']
PISTONS = ['motor', 'piston', 'front', 'pushed', 'sticky', 'grip', 'pulled']
BUTTONS = [f'{name}_{part}' for name in ('stone', 'oak') for part in ('button', 'wire', 'lamp')]
FIXED = {'piston': 'piston[facing=west]', 'sticky': 'sticky_piston[facing=east]',
         'observer': 'observer[facing=east]'}
HELD = {'lamp': 'redstone_lamp', 'bulb': 'copper_bulb', 'switch': 'lever', 'near': 'redstone',
        'relay': 'repeater', 'far': 'redstone', 'observed': 'note_block', 'pulse': 'redstone_lamp',
        'stone_button': 'stone_button', 'stone_wire': 'redstone', 'stone_lamp': 'redstone_lamp',
        'oak_button': 'oak_button', 'oak_wire': 'redstone', 'oak_lamp': 'redstone_lamp', 'dot': 'redstone',
        'front': 'stone', 'grip': 'stone', 'motor': 'lever'}
RISE = {1: OBSERVE + LINE, 2: OBSERVE + LINE, 4: OBSERVE + PISTONS,
        7: OBSERVE + LINE, 8: OBSERVE + LINE + PISTONS}
FALL = {1: BUTTONS + LINE, 4: PISTONS, 7: LINE, 8: LINE + ['pulse'], 11: LINE + ['pulse'],
        12: LINE + ['pulse'], 19: BUTTONS,
        20: BUTTONS, 23: BUTTONS, 24: BUTTONS, 29: BUTTONS, 30: BUTTONS, 33: BUTTONS, 34: BUTTONS}
SHORT = {t: LINE + ['pulse'] for t in (7, 8, 15, 16, 19, 20)}
BREAK = {1: LINE, 7: LINE, 8: LINE, 11: LINE, 12: LINE}


def point(name):
    x, z = CELLS[name]
    return x, Y, z


class Data(Registry):
    def __init__(self):
        super().__init__()
        self.by_state = {}
        sounds = json.loads((FULL / 'data/registries.json').read_text())['minecraft:sound_event']['entries']
        self.sounds = {info['protocol_id'] + 1: name for name, info in sounds.items()}
        # Resolve canonical state numbers only for this board's blocks.
        plan = [self.version, CELLS, FIXED, list(HELD.items()), RISE, FALL, SHORT, BREAK, targets(self)]
        self.version = sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()

    def raw(self, name, **props):
        data = self.blocks[name]
        if name not in self.by_state:
            self.by_state[name] = {tuple(sorted(self.state(i)[1].items())): i
                                   for i in range(data['state_min'], data['state_max'] + 1)}
        values = self.state(data['default_state'])[1]
        values.update({k: str(v).lower() for k, v in props.items()})
        return self.by_state[name][tuple(sorted(values.items()))]


class Circuit(Builder):
    def recv(self):
        kind, data = super().recv()
        if self.state == 'play' and kind in (131, 132):
            self.events_seen.append((kind, data))
        if self.state == 'play' and kind == 120 and hasattr(self, 'controls'):
            self.feedback(data)
        return kind, data

    def feedback(self, data):
        # The wire holder may be a registry reference or an inline sound.
        holder, data = unvar(data)
        if holder:
            name = self.sound_names[holder]
        else:
            n, data = unvar(data)
            name = data[:n].decode()
            data = data[n + 1 + 4 * data[n]:]
        source, data = unvar(data)
        x, y, z, volume, pitch, _ = struct.unpack('>iiiffq', data)
        if name != 'minecraft:block.lever.click' and '_button.click_' not in name:
            return
        for cell, events in self.controls.items():
            if (x, y, z) == tuple(8 * p + 4 for p in point(cell)):
                events.append([name, source, round(volume, 4), round(pitch, 4)])

    def hold(self, reg, name=None):
        body = var(1) + var(reg.items[name]['id']) + bytes(2) if name else b'\0'
        self.send(57, struct.pack('>h', 36) + body)

    def setup(self, reg):
        self.switch(True)
        self.warp(0, Y + 2, 0)
        self.issue(f'fill -5 {Y-1} -5 5 {Y-1} 5 stone')
        for name, spec in FIXED.items():
            x, y, z = point(name)
            self.issue(f'setblock {x} {y} {z} {spec}')
        self.warp(0, Y, 0)
        self.send(54, struct.pack('>h', 0))
        for name, item in HELD.items():
            self.hold(reg, item)
            yaw = -90 if name == 'relay' else 180
            self.send(31, struct.pack('>dddffB', .5, Y, .5, yaw, 45., 1))
            x, _, z = point(name)
            self.click((x, Y - 1, z))
        self.hold(reg)
        self.phase('settled circuits')
        self.controls = {name: [] for name in CONTROLS}
        self.sound_names = reg.sounds

    def freeze(self, on):
        self.issue('tick freeze' if on else 'tick unfreeze')
        rate, frozen = struct.unpack('>f?', self.await_packet(131, seconds=8))
        require(frozen == on and rate == 20, ('Unexpected tick controller', frozen, rate))

    def step(self):
        # Request exactly one game tick, wait for the controller's response,
        # then fence block updates with a separate acknowledged empty-hand hit.
        self.issue('tick step 1')
        require(self.await_packet(132, seconds=8) == var(1), 'Step not accepted')
        sleep(.12)
        self.click((0, Y - 1, 1))
        self.click((0, Y - 1, 1))

    def destroy(self, pos):
        self.seq += 1
        self.events_seen.clear()
        self.send(41, b'\0' + block(*pos) + b'\1' + var(self.seq))
        self.send(13)
        require(self.await_packet(5, seconds=8) == var(self.seq), ('Failed acknowledgement', pos))

    def take(self, rows, label, names, fresh=False):
        require(label not in rows, ('Duplicate stage', label))
        values = {k: self.state_at(point(k), fresh=fresh) for k in names}
        rows[label] = values
        print(label, ' '.join(f'{k}={n}' for k, n in values.items()), flush=True)

    def sample(self, rows, edge, moments, already=0):
        for t in range(already + 1, max(moments) + 1):
            self.step()
            if t in moments:
                self.take(rows, f'{edge}_{t}', moments[t])


def capture(endpoint, console, trace, reg):
    rows = {}
    with closing(Circuit(endpoint, trace, console)) as c:
        c.login()
        c.phase('redstone login')
        c.setup(reg)
        c.freeze(True)
        try:
            c.take(rows, 'ready', CELLS)
            for delay in (2, 3, 4):
                c.click(point('relay'))
                c.click((0, Y - 1, 1))
                c.take(rows, f'delay_{delay}', ['relay'])
            for label in ('dot', 'cross'):
                c.click(point('dot'))
                c.click((0, Y - 1, 1))
                c.take(rows, label, ['dot'])
            for name in ('switch', 'motor', 'observed'):
                c.click(point(name))
            c.sample(rows, 'rise', RISE)
            for name in ('switch', 'motor', 'stone_button', 'oak_button'):
                c.click(point(name))
            c.sample(rows, 'fall', FALL)
            c.click(point('switch'))
            c.step()
            c.take(rows, 'second_edge', LINE)
            c.click(point('switch'))
            c.sample(rows, 'short', SHORT, already=1)
            c.hold(reg, 'obsidian')
            c.click((3, Y - 1, 0))
            c.hold(reg)
            c.click(point('motor'))
            c.sample(rows, 'blocked', {4: PISTONS})
            c.click(point('motor'))
            c.sample(rows, 'returned', {4: PISTONS})
            c.destroy(point('pulled'))
            c.click(point('switch'))
            c.sample(rows, 'before_break', {8: LINE})
            c.destroy((-2, Y - 1, -2))
            c.sample(rows, 'broken', BREAK)
            c.take(rows, 'rest', CELLS)
        finally:
            c.freeze(False)
        c.phase('normal ticking')
        rows['sounds'] = c.controls
    sleep(.6)
    with closing(Circuit(endpoint, trace, console)) as c:
        c.login()
        c.phase('fresh redstone chunks')
        c.take(rows, 'reloaded', CELLS, fresh=True)
    return rows


def targets(reg):
    """The expected circuit behavior, independent of either endpoint."""
    raw, rows = reg.raw, {}

    def wire(high=False):
        return raw('redstone_wire', east='side', west='side', power=15 if high else 0)

    def lamp(on):
        return raw('redstone_lamp', lit=on)

    def control(on, name='lever'):
        return raw(name, face='floor', facing='north', powered=on)

    def relay(on=False, delay=4):
        return raw('repeater', delay=delay, facing='west', powered=on)

    def line(source, output, light, latched, broken=False):
        return dict(switch=control(source), near=raw('air') if broken else wire(source), relay=relay(output),
                    far=wire(output), lamp=lamp(light), bulb=raw('copper_bulb', lit=latched, powered=source))

    def motors(on, first=False, blocked=False):
        moving = on and not blocked
        return dict(motor=control(on), piston=raw('piston', facing='west', extended=on),
                    front=raw('piston_head', facing='west') if on else raw('stone' if first else 'air'),
                    pushed=raw('air' if first else 'stone'),
                    sticky=raw('sticky_piston', facing='east', extended=moving),
                    grip=raw('piston_head', facing='east', type='sticky') if moving else raw('stone'),
                    pulled=raw('obsidian' if blocked else 'stone' if on else 'air'))

    def buttons(t):
        result = {}
        for name, duration in [('stone', 20), ('oak', 30)]:
            high = t < duration
            result[name + '_button'] = control(high, name + '_button')
            result[name + '_wire'] = wire(high)
            result[name + '_lamp'] = lamp(t < duration + 4)
        return result

    def save(key, cells, states):
        rows[key] = {name: states[name] for name in cells}

    ready = line(False, False, False, False) | buttons(34) | motors(False, first=True)
    ready.update(relay=relay(delay=1), observed=raw('note_block', instrument='basedrum'),
                 observer=raw('observer', facing='east'), pulse=lamp(False),
                 dot=raw('redstone_wire', north='side', east='side', west='side', south='side'))
    save('ready', CELLS, ready)
    for delay in (2, 3, 4):
        rows[f'delay_{delay}'] = {'relay': relay(delay=delay)}
    rows['dot'] = {'dot': raw('redstone_wire')}
    rows['cross'] = {'dot': ready['dot']}
    # Adjacent lamps conduct the observer's strong output until the relay
    # takes over. Each remains lit for four ticks after losing input.
    note = raw('note_block', instrument='basedrum', note=1)
    for t, names in RISE.items():
        states = line(True, t >= 8, t >= 2, True) | motors(True)
        states.update(observed=note, observer=raw('observer', facing='east', powered=2 <= t < 4), pulse=lamp(t >= 2))
        save(f'rise_{t}', names, states)
    for t, names in FALL.items():
        states = line(False, t < 8, t < 12, True) | motors(False) | buttons(t)
        states['pulse'] = lamp(t < 12)
        save(f'fall_{t}', names, states)
    save('second_edge', LINE, line(True, False, False, False))
    for t, names in SHORT.items():
        states = line(False, 8 <= t < 16, 8 <= t < 20, False)
        states['pulse'] = states['lamp']
        save(f'short_{t}', names, states)
    save('blocked_4', PISTONS, motors(True, blocked=True))
    save('returned_4', PISTONS, motors(False, blocked=True))
    save('before_break_8', LINE, line(True, True, True, True))
    for t, names in BREAK.items():
        save(f'broken_{t}', names, line(True, t < 8, t < 12, True, broken=True))
    end = ready | rows['broken_12'] | motors(False) | {'observed': note}
    for label in ('rest', 'reloaded'):
        save(label, CELLS, end)
    rows['sounds'] = {
        'switch': [['minecraft:block.lever.click', 4, .3, pitch] for pitch in (.6, .5, .6, .5, .6)],
        'motor': [['minecraft:block.lever.click', 4, .3, pitch] for pitch in (.6, .5, .6, .5)],
        'stone_button': [['minecraft:block.stone_button.click_off', 4, 1., 1.]],
        'oak_button': [['minecraft:block.wooden_button.click_off', 4, 1., 1.]],
    }
    return rows


def inspect(rows, reg):
    goals = targets(reg)
    require(type(rows) is dict and set(rows) == set(goals), 'Missing or extra redstone stage')
    observed, errors = {}, {}
    for label, goal in goals.items():
        row = rows[label]
        require(type(row) is dict and set(row) == set(goal), ('Unexpected block set', label))
        for name, expected in goal.items():
            raw = row[name]
            path = label + '/' + name
            observed[path] = raw
            if label == 'sounds':
                require(type(raw) is list and all(type(e) is list and len(e) == 4 and type(e[0]) is str
                        and type(e[1]) is int and all(type(v) is float for v in e[2:]) for e in raw), path)
                if raw != expected:
                    errors[path] = dict(observed=raw, expected=expected)
                continue
            reg.state(raw)
            if raw != expected:
                errors[path] = dict(observed=[raw, *reg.state(raw)], expected=[expected, *reg.state(expected)])
    return observed, errors


def tick_operator(ssh, folder, *, clock=False):
    # Only in the fresh loopback test directory. A second identity can stop
    # the world before the saved player brings the distant fixture into range.
    entries = []
    for name in ((PROBE, 'WorkshopProbe') if clock else (PROBE,)):
        uid = UUID(bytes=md5(('OfflinePlayer:' + name).encode(), usedforsecurity=False).digest(), version=3)
        entries.append(dict(uuid=str(uid), name=name, level=3, bypassesPlayerLimit=False))
    subprocess.run([*ssh, f'umask 077; cd {folder} && test ! -e ops.json && cat >ops.json'],
                   input=json.dumps(entries) + '\n', text=True, check=True)


def record(reg, host, workers, trace):
    kind = 'arm64' if host else 'java'
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'redstone-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Redstone run incomplete\n')
    binary = digest(REPORT.parent / 'bam-arm64') if host else None
    with (REPORT / f'redstone-{kind}.txt').open('w') if trace else nullcontext() as log:
        if host:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
            with fixture(ssh, full=True) as work:
                tick_operator(ssh, work[0])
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
        path = REPORT / f'redstone-{kind}.json'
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
    for name, cells in [('line', LINE), ('wire_shape', ['dot']), ('buttons', BUTTONS), ('observer', OBSERVE),
                        ('pistons', PISTONS)]:
        keys = [k for k in java if not k.startswith('sounds/') and k.rsplit('/', 1)[-1] in cells]
        require(keys, ('No observations', name))
        counts[name] = dict(matched=sum(k not in diff for k in keys), total=len(keys))
    sound_keys = [k for k in java if k.startswith('sounds/')]
    counts['sounds'] = dict(matched=sum(k not in diff for k in sound_keys), total=len(sound_keys))
    require(sum(c['total'] for c in counts.values()) == len(java), 'Unclassified observation')
    summary = dict(source=BUNDLE_DIGEST, binary=binary, registry_and_plan=reg.version,
                   observations=counts, expectation_errors=failures, differences=diff)
    (REPORT / 'redstone-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    if check:
        require(not diff and not any(failures.values()), 'Redstone parity failed')
        print('PASS complete Java and ARM redstone observations and expectations')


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
    reg = Data()
    if args.reference:
        record(reg, None, None, args.trace)
    if args.host:
        record(reg, args.host, args.workers, args.trace)
    if args.compare or args.check:
        compare(reg, args.check)


if __name__ == '__main__':
    main()
