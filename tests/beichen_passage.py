#!/usr/bin/env python3
"""Check player cooldown, portal reuse after unloading, and a fall into an End portal."""
from argparse import ArgumentParser
from contextlib import closing
import json
from math import floor
from time import monotonic, sleep

from beichen import REPORT, candidate, fixture
from beichen_arrival import compare_respawns
from beichen_dimensions import Visitor, HOME, NETHER, END
from beichen_portals import portal_frame, surroundings
from beichen_reference import write_test_operator
from protocol import window
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from travel import command


def check_trip(endpoint, console, trace, delay):
    with closing(Visitor(endpoint, trace)) as c:
        c.login()
        c.phase('initial Overworld')
        c.sock.settimeout(30)

        def execute(line):
            if console is None:
                command(c, line)
                c.send(13)
            else:
                # The Java console's command source is always in the Overworld.
                console(f'execute in {c.world} run {line}')

        def arrive(world, goal, fall=False):
            previous = len(c.respawns)
            start = monotonic()
            execute(f'tp {PROBE} ' + ' '.join(map(str, goal)))
            dropped = False
            while monotonic() - start < 24:
                kind = c.observe()
                if fall and kind == 74 and c.pos == goal and not dropped and c.world == HOME:
                    # Simulate the first frames of gravity while the server prepares the platform.
                    for offset in (.0784, .2336, .4641, .7685, 1.1451):
                        sleep(.05)
                        c.move(goal[0], goal[1] - offset, goal[2])
                    dropped = True
                if c.world != world:
                    if monotonic() - start > 6:
                        raise AssertionError(('No transfer', world, c.world, c.pos, c.feedback[-2:]))
                    continue
                assert c.respawns[previous:] == [world]
                if c.waiting_loaded or c.batch is not None or c.center is None or c.pos is None:
                    continue
                if c.loaded.keys() != window(c.center, 2):
                    continue
                assert c.center == (floor(c.pos[0]/16), floor(c.pos[2]/16))
                assert not fall or dropped
                result = dict(world=world, position=c.pos, center=c.center, chunks=len(c.loaded),
                              elapsed_ms=round((monotonic()-start)*1000, 2), **surroundings(c))
                print('Arrived', result, flush=True)
                return result
            raise AssertionError(('Unfinished view', world, c.center, len(c.loaded)))

        def leave_frame(target):
            here = c.world
            execute(f'tp {PROBE} ' + ' '.join(map(str, target)))
            c.phase('leave frame', (floor(target[0]/16), floor(target[2]/16)), target)
            assert c.world == here
            # The time packet is sent every 20 ticks. Skip the first one so we
            # observe at least one full interval after acknowledging the move.
            clocks = 0
            while clocks < delay + 1:
                if c.observe() == 116:
                    clocks += 1

        for line in portal_frame('nether-z'):
            execute(line)
        outward = arrive(NETHER, (9.5, 152.0, 9.5))
        leave_frame((-3.5, 54.0, 4.5))
        back = arrive(HOME, outward['position'])
        leave_frame((5.5, 155.0, 5.5))
        execute('setblock 12 145 12 minecraft:end_portal')
        end = arrive(END, (12.5, 145.0, 12.5), True)
        assert c.respawns == [NETHER, HOME, END] and c.readiness.changes == 4
        return dict(outward=outward, back=back, end=end, delay=delay)


def record(host, delay):
    mode = 'arm' if host else 'java'
    file = REPORT / f'passage-{delay}-{mode}'
    fingerprint = digest(REPORT.parent / 'bam-arm64') if host else BUNDLE_DIGEST
    pending = file.with_suffix('.pending')
    pending.write_text('In progress\n')
    with file.with_suffix('.txt').open('w') as trace:
        if host:
            if host.startswith('-'):
                raise ValueError('Invalid host')
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
            with fixture(ssh, full=True) as space:
                write_test_operator(ssh, space[0])
                with candidate(host, 'vanilla', 4, 3, full=True, reuse=space) as endpoint:
                    result = check_trip(endpoint, None, trace, delay)
            assert fingerprint == digest(REPORT.parent / 'bam-arm64')
        else:
            with vanilla(distance=3) as (endpoint, console):
                result = check_trip(endpoint, console, trace, delay)
    result['binary'] = fingerprint
    file.with_suffix('.json').write_text(json.dumps(result, indent=2) + '\n')
    pending.unlink()


def compare(delay):
    def read(mode):
        stem = REPORT / f'passage-{delay}-{mode}'
        if stem.with_suffix('.pending').exists():
            raise ValueError('Incomplete run')
        return json.loads(stem.with_suffix('.json').read_text())
    java, arm = read('java'), read('arm')
    assert java['binary'] == BUNDLE_DIGEST and arm['binary'] == digest(REPORT.parent / 'bam-arm64')
    for phase in ('outward', 'back', 'end'):
        print(phase, 'Java', java[phase]['position'], 'ARM', arm[phase]['position'])
        for key in ('position', 'center', 'chunks', 'clear', 'world', 'axes', 'frame_blocks', 'floor_obsidian'):
            assert java[phase][key] == arm[phase][key], (phase, key, java[phase][key], arm[phase][key])
    compare_respawns(REPORT / f'passage-{delay}-java.txt', REPORT / f'passage-{delay}-arm.txt', 3)
    assert arm['back']['standing'] == [9, 152, 9] and arm['end']['floor_obsidian'] == 25
    print('PASS return to source after unloading, End collision while falling and three complete views')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--host')
    parser.add_argument('--reference', action='store_true')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--delay', type=int, choices=(1, 17), default=1)
    opts = parser.parse_args()
    if not (opts.host or opts.reference or opts.check) or not __debug__:
        parser.error('Use --reference, --host or --check with assertions enabled')
    if opts.reference:
        record(None, opts.delay)
    if opts.host:
        record(opts.host, opts.delay)
    if opts.check:
        compare(opts.delay)
