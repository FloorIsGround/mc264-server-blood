#!/usr/bin/env python3
"""Exercise a portal across a negative chunk edge and a native ARM server restart."""
from argparse import ArgumentParser
from contextlib import closing
from math import floor
import gzip
import json
import struct
import subprocess

from anvil import _Nbt
from beichen import REPORT, candidate, fixture
from beichen_dimension_route import Reader, NETHER, HOME
from beichen_portals import surroundings
from beichen_reference import write_test_operator
from protocol import block, window
from reference import PROBE, digest


ENTRY = (1039.5, 152., -128.5)


def local_jump(c, pos):
    assert c.center is not None
    dim = c.world
    c.issue(f'tp {PROBE} ' + ' '.join(map(str, pos)))
    c.phase('same world', (floor(pos[0]/16), floor(pos[2]/16)), pos)
    assert c.world == dim


def cross(c, pos, dest):
    c.issue(f'tp {PROBE} ' + ' '.join(map(str, pos)))
    c.await_result(lambda: c.world == dest and c.pos is not None and c.center is not None
                   and not c.waiting_loaded and c.batch is None and c.loaded.keys() == window(c.center, 2),
                   'cross portal', 45)
    result = surroundings(c)
    print('Destination', c.world, c.pos, result, flush=True)
    assert result['frame_blocks'] == 6 and result['axes'] == ['z']
    assert result['clear']
    return c.pos


def read_index(ssh, root):
    path = root + '/world/data/bam/nether_frames.dat'
    raw = subprocess.check_output([*ssh, f'test -f {path} && test ! -L {path} && '
                                   f'test "$(stat -c%s {path})" -le 32768 && cat {path}'])
    data = _Nbt(gzip.decompress(raw)).root()['data']

    def positions(key):
        packed = data[key]
        assert len(packed) % 8 == 0
        points = set(struct.iter_unpack('>Q', packed))
        assert len(points)*8 == len(packed)
        return points

    expected = {struct.unpack('>Q', block(1039, y, z)) for y in range(152, 155) for z in (-129, -128)}
    assert positions('overworld') == expected
    assert len(positions('nether')) == 6
    print('Saved 6 + 6 portal positions, including both sides of Z=-128', flush=True)
    return data


def run(host):
    if not host or host.startswith('-'):
        raise ValueError('Invalid SSH host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    binary = digest(REPORT.parent/'bam-arm64')
    sessions = []
    with fixture(ssh, full=True) as state:
        write_test_operator(ssh, state[0])

        def launch():
            sessions.append({})
            return candidate(host, 'vanilla', 4, 3, full=True, reuse=state, metrics=sessions[-1])

        with launch() as addr, (REPORT/'gate-before.txt').open('w') as trace, closing(Reader(addr, trace)) as c:
            c.travel('join', HOME)
            local_jump(c, (1037.5, 156., -128.5))
            c.issue('fill 1039 151 -130 1039 155 -127 minecraft:obsidian')
            c.issue('fill 1039 152 -129 1039 154 -128 minecraft:nether_portal[axis=z]')
            exit_pos = cross(c, ENTRY, NETHER)
            away = (exit_pos[0]+3, 150., exit_pos[2])
            local_jump(c, away)
            assert len(c.respawns) == 1
        saved = read_index(ssh, state[0])
        with launch() as addr, (REPORT/'gate-after.txt').open('w') as trace, closing(Reader(addr, trace)) as c:
            c.travel('join', NETHER)
            assert c.pos == away
            back = cross(c, exit_pos, HOME)
            assert floor(back[0]) == 1039 and floor(back[1]) == 152 and floor(back[2]) in (-129, -128)
            assert len(c.respawns) == 1
        assert read_index(ssh, state[0]) == saved
    assert binary == digest(REPORT.parent/'bam-arm64')
    report = dict(binary=binary, entry=ENTRY, exit=exit_pos, back=back, sessions=sessions)
    (REPORT/'gate-restart.json').write_text(json.dumps(report, indent=2) + '\n')
    print('PASS return to signed, cross-chunk frame after restart with no duplicate portal')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    if not __debug__:
        parser.error('Run with assertions enabled')
    run(parser.parse_args().host)
