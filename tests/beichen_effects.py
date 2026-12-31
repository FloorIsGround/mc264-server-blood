#!/usr/bin/env python3
"""Protocol 779 sprinting, Speed and Slowness on disposable worlds only."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from io import BytesIO
from pathlib import Path
from time import monotonic, sleep
import json
import struct

from beichen import REPORT, candidate, fixture
import beichen_data
from beichen_reference import write_test_operator
from presentation import Listener
from protocol import read_var, unvar, var
from reference import BUNDLE_DIGEST, PROBE, digest, text_field, vanilla
from travel import command


class Player(Listener):
    def __init__(self, endpoint):
        super().__init__(endpoint, PROBE)
        self.speed = None
        self.effects = {}
        self.mov_events = []
        self.serial = 0

    def recv(self):
        kind, raw = super().recv()
        if self.state != 'play' or kind not in (80, 135, 136):
            return kind, raw
        target, data = unvar(raw)
        if target != self.eid:
            return kind, raw
        src = BytesIO(data)
        if kind == 135:
            for _ in range(read_var(src.read)):
                attr = read_var(src.read)
                base, = struct.unpack('>d', src.read(8))
                modifiers = {}
                for _ in range(read_var(src.read)):
                    name = text_field(src)
                    value, op = struct.unpack('>dB', src.read(9))
                    assert name not in modifiers
                    modifiers[name] = [value, op]
                if attr == 26:
                    self.speed = [base, modifiers]
                    self.mov_events.append(['speed', self.speed])
        else:
            effect = str(read_var(src.read))
            if kind == 80:
                self.effects.pop(effect, None)
                self.mov_events.append(['remove', effect])
            else:
                amp, duration = read_var(src.read), read_var(src.read)
                if duration >= 1 << 31:
                    duration -= 1 << 32
                flags, = src.read(1)
                self.effects[effect] = [amp, duration, flags]
                self.mov_events.append(['add', effect, amp, duration, flags])
        assert not src.read(), (kind, raw.hex())
        return kind, raw

    def checkpoint(self, rows, label, delay=.28):
        self.serial += 1
        sleep(delay)
        self.fence(self.serial)
        rows[label] = dict(movement=self.speed, effects=dict(self.effects), events=self.mov_events)
        print(label, self.speed, self.effects, flush=True)
        self.mov_events = []

    def sprint(self, enabled):
        self.send(42, var(self.eid) + bytes([1 if enabled else 2, 0]))


def drink(p, item, changes, seq, expect_active):
    # 26.4.1 serverbound creative stacks carry length-delimited components.
    stack = var(1) + var(item) + var(len(changes)) + var(0)
    for component, data in changes:
        stack += var(component) + var(len(data)) + data
    p.send(54, struct.pack('>h', 0))
    p.send(57, struct.pack('>h', 36) + stack)
    p.fence(100 + seq)
    p.send(67, var(0) + var(seq) + struct.pack('>ff', 0., 0.))
    deadline = monotonic() + 8
    ping = 1000 * seq
    while ('0' in p.effects) != expect_active:
        sleep(.1)
        # Reusing an acknowledged nonce skips the receive loop.
        ping += 1
        p.fence(ping)
        assert monotonic() < deadline, (item, expect_active, p.mov_events)


def travel(endpoint, console, bottles=False, refresh=False):
    rows = {}
    with closing(Player(endpoint)) as p:
        p.login()
        p.phase('join')
        issue = console if console else lambda text: command(p, text)
        p.checkpoint(rows, 'join')
        if bottles:
            # Use a real bottle with a short duration, then a normal one and milk.
            swiftness = (54, bytes([1, 13, 0, 0, 0]))
            drink(p, 1295, [swiftness, (55, struct.pack('>f', 1/120))], 1, True)
            p.checkpoint(rows, 'drink', .1)
            p.checkpoint(rows, 'drink expiry', 2.)
            assert '0' not in p.effects
            drink(p, 1295, [swiftness], 2, True)
            p.checkpoint(rows, 'ordinary bottle')
            drink(p, 1158, [], 3, False)
            p.checkpoint(rows, 'milk')
            p.send(57, struct.pack('>hB', 36, 0))
        p.send(43, b'\x41')
        p.checkpoint(rows, 'sprint key alone')
        p.sprint(True)
        p.checkpoint(rows, 'sprint')
        p.send(43, b'\x01')
        p.checkpoint(rows, 'key released')
        issue(f'effect give {PROBE} speed 60 0')
        p.checkpoint(rows, 'speed during sprint')
        p.sprint(False)
        p.send(43, b'\x41')
        p.checkpoint(rows, 'stop with key held')
        p.send(43, b'\x00')
        issue(f'effect give {PROBE} speed 1 1')
        p.checkpoint(rows, 'strong')
        p.checkpoint(rows, 'weaker resumed', 1.25)
        issue(f'effect give {PROBE} slowness 1 0')
        p.checkpoint(rows, 'slowness')
        p.checkpoint(rows, 'slowness expiry', 1.25)
    sleep(.65)
    with closing(Player(endpoint)) as p:
        p.login()
        p.phase('reconnect')
        p.checkpoint(rows, 'reconnect')
        issue = console if console else lambda text: command(p, text)
        issue(f'effect clear {PROBE}')
        p.checkpoint(rows, 'clear', .55)
        if refresh:
            # Start one second before Java's next 600-tick countdown refresh.
            issue(f'effect give {PROBE} speed 31 0')
            p.checkpoint(rows, 'timer start')
            p.checkpoint(rows, 'timer refresh', 1.25)
            assert rows['timer refresh']['events'] == [['add', '0', 0, 600, 6]], rows['timer refresh']
            issue(f'effect clear {PROBE} speed')
            p.checkpoint(rows, 'timer clear')
        issue(f'effect give {PROBE} speed 1 0')
        p.checkpoint(rows, 'finite')
        p.checkpoint(rows, 'finite expiry', 1.25)
        issue(f'gamemode survival {PROBE}')
        p.checkpoint(rows, 'survival')
        p.sprint(True)
        issue(f'effect give {PROBE} speed 1 0')
        p.checkpoint(rows, 'survival sprint boost')
        p.checkpoint(rows, 'survival sprint only', 1.25)
        p.sprint(False)
        p.checkpoint(rows, 'survival stop')
    # The previous save contained Speed. The second disconnect must
    # remove that field after the last potion wears off.
    sleep(.65)
    with closing(Player(endpoint)) as p:
        p.login()
        p.phase('empty save')
        p.checkpoint(rows, 'empty save')
    return rows


def compare(got, want):
    # Old captures predate the second reconnect. Always require a clean
    # player save separately, even when both implementations agree.
    assert got['empty save']['effects'] == {}
    assert got['empty save']['movement'] == want['survival stop']['movement']
    assert got.keys() == want.keys() | {'empty save'}
    errors = []
    for label, expected in want.items():
        actual = got[label]
        if expected['movement'] != actual['movement']:
            errors.append((label, 'movement', expected['movement'], actual['movement']))
        for kind in expected['effects'].keys() | actual['effects'].keys():
            a = actual['effects'].get(kind)
            e = expected['effects'].get(kind)
            if not e or not a or a[0] != e[0] or a[2] != e[2]:
                errors.append((label, kind, e, a))
            elif kind == '0' and label in ('weaker resumed', 'slowness', 'slowness expiry', 'reconnect'):
                if not 0 < a[1] < 1200:
                    errors.append((label, 'remaining duration', e, a))
            elif a[1] != e[1]:
                errors.append((label, 'initial duration', e, a))
    if not 0 < got['reconnect']['effects'].get('0',[0,0])[1] < got['weaker resumed']['effects'].get('0',[0,0])[1]:
        errors.append('Speed lost its remaining duration on reconnect')
    assert not errors, errors
    print('PASS', len(want), 'Java 26.4.1 movement/effect states and clean reconnect')


@contextmanager
def launch(args):
    if args.java:
        with vanilla(distance=3) as pair:
            yield pair
        return
    if not args.host or args.host.startswith('-'):
        raise ValueError('Select an isolated candidate host')
    beichen_data.FULL = args.runtime.resolve(strict=True)
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
    with fixture(ssh, full=True) as work:
        write_test_operator(ssh, work[0])
        with candidate(args.host, 'vanilla', 4, 3, full=True, reuse=work, simulation=3,
                       workers=4, workshop=True, worker_sky=True, share_terrain=3, stage_regions=True,
                       save_batch_frames=16, terrain_lanes=8, flight_lead=2, batch_light=True,
                       smooth_unload=True, executable=args.exe, arenas=8, guard=True) as endpoint:
            yield endpoint, None


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--java', action='store_true')
    target.add_argument('--host')
    parser.add_argument('--drink', action='store_true', help='Exercise creative bottles and milk with ordinary item-use packets')
    parser.add_argument('--refresh', action='store_true', help='Check a 600-tick HUD refresh without a second attribute change')
    parser.add_argument('--exe', type=Path, default=REPORT.parent/'bam-arm64')
    parser.add_argument('--runtime', type=Path, default=beichen_data.FULL)
    parser.add_argument('--reference', type=Path, default=REPORT/'effects-java.json')
    parser.add_argument('--output', type=Path, default=REPORT/'effects-arm64.json')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Enable assertions')
    with launch(args) as args_pair:
        result = travel(*args_pair, bottles=args.drink, refresh=args.refresh)
    out = args.reference if args.java else args.output
    record = dict(binary=BUNDLE_DIGEST if args.java else digest(args.exe), steps=result)
    out.write_text(json.dumps(record, indent=2)+'\n')
    if not args.java:
        reference = json.loads(args.reference.read_text())
        assert reference['binary'] == BUNDLE_DIGEST
        compare(result, reference['steps'])
