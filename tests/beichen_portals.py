#!/usr/bin/env python3
"""Check actual portal collisions, respawn and destination blocks in disposable worlds."""
from argparse import ArgumentParser
from contextlib import closing
from math import floor
from time import monotonic
import json

from anvil import _state
from beichen import REPORT, candidate, fixture
from beichen_arrival import compare_respawns
from beichen_dimensions import Visitor, NETHER, END, decode
from beichen_reference import write_test_operator
from protocol import window
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from travel import command


CASES = ('nether-x', 'nether-z', 'end')


def portal_frame(case):
    if case == 'end':
        return ['setblock 9 152 9 minecraft:end_portal']
    if case == 'nether-z':
        return ['fill 9 151 8 9 155 11 minecraft:obsidian',
                'fill 9 152 9 9 154 10 minecraft:nether_portal[axis=z]']
    return ['fill 8 151 9 11 155 9 minecraft:obsidian',
            'fill 9 152 9 10 154 9 minecraft:nether_portal[axis=x]']


def surroundings(c):
    x, y, z = [floor(k) for k in c.pos]
    names = c.tables['minecraft:worldgen/biome']
    columns = {}
    low, layers = (-64, 24) if c.world == 'minecraft:overworld' else (0, 16)
    high = low + layers * 16

    def at(x, y, z):
        key = x//16, z//16
        if key not in columns:
            columns[key] = decode(c.loaded[key], names, layers)[0]
        assert low <= y < high
        return columns[key][256*(y-low) + 16*(z % 16) + x % 16]

    obsidian = _state('minecraft:obsidian')
    portals = {_state({'id': 'minecraft:nether_portal', 'properties': {'axis': k}}): k for k in ('x', 'z')}
    air = {_state('minecraft:' + k) for k in ('air', 'cave_air', 'void_air')}
    cells = [(i, j, k, at(i, j, k)) for i in range(x-4, x+5)
             for j in range(max(y-3, low), min(y+5, high)) for k in range(z-4, z+5)]
    axes = [portals[s] for i, j, k, s in cells if s in portals]
    base = sum(at(i, y-1, k) == obsidian for i in range(x-2, x+3) for k in range(z-2, z+3))
    return dict(standing=[x, y, z], obsidian=sum(s == obsidian for i, j, k, s in cells),
                frame_blocks=len(axes), axes=sorted(set(axes)), floor_obsidian=base,
                clear=all(at(x, j, z) in air | portals.keys() for j in (y, y + 1)))


def enter(address, console, case, trace):
    dest = END if case == 'end' else NETHER
    with closing(Visitor(address, trace)) as c:
        c.login()
        c.phase('initial Overworld')
        c.sock.settimeout(70)

        def execute(text):
            if console is None:
                command(c, text)
                c.send(13)
            else:
                console(text)

        # Stay inside the existing view. Teleport only to the Overworld
        # frame. The server must discover the portal and change worlds.
        for line in portal_frame(case):
            execute(line)
        execute(f'tp {PROBE} 9.5 152 9.5')
        t0 = monotonic()
        arrival = None
        start = None
        while True:
            kind = c.observe()
            elapsed = monotonic() - t0
            if kind == 85:
                assert c.world == dest and c.respawns == [dest], (case, c.respawns)
                arrival = round(1000*elapsed, 2)
                # The old view can change while the player stands in the frame.
                start = len(c.received)
            if c.world == dest and c.center is not None and c.pos and c.batch is None:
                if window(c.center, 2) == c.loaded.keys() and not c.waiting_loaded:
                    break
            if elapsed > (100 if arrival is not None else 55):
                raise AssertionError((case, c.world, c.center, c.pos, c.feedback[-3:]))
        elapsed_ms = round(1000*elapsed, 2)
        assert c.center == (floor(c.pos[0]/16), floor(c.pos[2]/16))
        assert start is not None and len(c.loaded) == 49 and len(c.received)-start == 49
        row = dict(case=case, world=c.world, center=c.center, position=c.pos, chunks=len(c.loaded),
                   first=c.received[start], respawn_ms=arrival, complete_ms=elapsed_ms, **surroundings(c))
        print('Portal', row, flush=True)
        return row


def collect(case, host=None):
    if case not in CASES:
        raise ValueError('Unsupported portal')
    label = 'arm' if host else 'java'
    name = f'portal-{case}-{label}'
    metrics = {}
    binary = digest(REPORT.parent / 'bam-arm64') if host else BUNDLE_DIGEST
    with (REPORT / (name+'.txt')).open('w') as trace:
        if host:
            if host.startswith('-'):
                raise ValueError('Invalid host')
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
            with fixture(ssh, full=True) as space:
                write_test_operator(ssh, space[0])
                with candidate(host, 'vanilla', 4, 3, full=True, reuse=space, metrics=metrics) as endpoint:
                    result = enter(endpoint, None, case, trace)
            assert digest(REPORT.parent / 'bam-arm64') == binary
        else:
            with vanilla() as (endpoint, console):
                result = enter(endpoint, console, case, trace)
    result.update(binary=binary, metrics=metrics)
    (REPORT / (name+'.json')).write_text(json.dumps(result, indent=2) + '\n')


def compare(case):
    src = REPORT / f'portal-{case}-java.json'
    ref = json.loads(src.read_text())
    observed = json.loads((REPORT / f'portal-{case}-arm.json').read_text())
    assert ref['binary'] == BUNDLE_DIGEST
    assert [ref['case'], observed['case']] == [case, case]
    print('Java and ARM positions', ref['position'], observed['position'])
    assert observed['binary'] == digest(REPORT.parent / 'bam-arm64')
    for key in ['world', 'chunks', 'clear', 'position', 'center']:
        assert observed[key] == ref[key], (key, observed[key], ref[key])
    compare_respawns(REPORT / f'portal-{case}-java.txt', REPORT / f'portal-{case}-arm.txt', 1)
    assert observed['first'] == observed['center'], observed
    if case == 'end':
        assert observed['floor_obsidian'] == ref['floor_obsidian'] == 25
    else:
        assert observed['frame_blocks'] == ref['frame_blocks'] == 6
        assert observed['axes'] == ref['axes'] == [case[-1]]
        assert observed['obsidian'] >= 10
    print('PASS dimension, view, clearance and arrival structure', case)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--reference', action='store_true')
    parser.add_argument('--host')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--case', choices=CASES, action='append', dest='cases')
    opts = parser.parse_args()
    if not (opts.host or opts.reference or opts.check):
        parser.error('Use --reference, --host or --check')
    for case in opts.cases or CASES:
        if opts.reference:
            collect(case)
        if opts.host:
            collect(case, opts.host)
        if opts.check:
            compare(case)
