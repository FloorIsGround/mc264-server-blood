#!/usr/bin/env python3
"""Replay all block-light layers from the Nether view and compare two ARM modes."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
from statistics import median
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_dimensions import Visitor, NETHER, SPOTS
from beichen_reference import write_test_operator
from light_compare import skip_tag
from protocol import read_var, signed, unvar, window
from reference import BUNDLE_DIGEST, digest


DARK = bytes(2048)


def read_light(src, dest, sky=None):
    masks = [int.from_bytes(src.read(read_var(src.read)), 'little') for _ in range(4)]
    for kind in range(2):
        full = masks[kind]
        blank = masks[kind + 2]
        assert not full & blank and max(full, blank) < 1 << len(dest)
        assert read_var(src.read) == full.bit_count()
        for layer in range(len(dest)):
            if full & (1 << layer):
                assert read_var(src.read) == 2048
                data = src.read(2048)
                assert len(data) == 2048
            elif blank & (1 << layer):
                data = DARK
            else:
                continue
            if kind == 1:
                dest[layer] = data
            elif sky is not None:
                sky[layer] = data
    assert not src.read()


def trace(path):
    columns, blocks = {}, {}
    changes = 0
    active = False
    with path.open() as stream:
        for line in stream:
            if not line.startswith('play '):
                continue
            kind, data = unvar(bytes.fromhex(line.split()[1]))
            if kind == 85:
                if active:
                    break
                _, raw = unvar(data)
                length, raw = unvar(raw)
                active = raw[:length].decode() == NETHER
                continue
            if not active:
                continue
            if kind == 47:
                pos = struct.unpack('>ii', data[:8])
                assert pos not in columns
                src = BytesIO(data[8:])
                for _ in range(read_var(src.read)):
                    read_var(src.read)
                    src.read(read_var(src.read) * 8)
                blocks[pos] = src.read(read_var(src.read))
                for _ in range(read_var(src.read)):
                    src.read(3)
                    read_var(src.read)
                    skip_tag(src, src.read(1)[0])
                column = columns[pos] = [DARK] * 18
                read_light(src, column)
            if kind == 50:
                x, rest = signed(data)
                z, rest = signed(rest)
                if (x, z) in columns:
                    read_light(BytesIO(rest), columns[x, z])
                    changes += 1
    assert columns.keys() == window((-1, -1), 2), (path.name, sorted(columns))
    assert any(payload != DARK for layers in columns.values() for payload in layers)
    return columns, blocks, changes


def compare(a, b):
    left, la, ua = trace(a)
    right, lb, ub = trace(b)
    errors = 0
    shown = []
    boundary = 0
    for cp, layers in sorted(left.items()):
        for layer, (src, dst) in enumerate(zip(layers, right[cp], strict=True)):
            if src == dst:
                continue
            for idx, (first, second) in enumerate(zip(src, dst, strict=True)):
                if first == second:
                    continue
                for nibble in (0, 1):
                    av = first >> (4*nibble) & 15
                    bv = second >> (4*nibble) & 15
                    if av != bv:
                        offset = 2 * idx + nibble
                        x, z = (offset & 15), ((offset >> 4) & 15)
                        if x in (0, 15) or z in (0, 15):
                            boundary += 1
                        errors += 1
                        if len(shown) < 8:
                            shown.append(dict(position=[16*cp[0]+x, (layer-1)*16+(offset >> 8), 16*cp[1]+z],
                                              before=av, after=bv))
    return dict(layers=18*len(left), cells=18*4096*len(left), updates=[ua, ub],
                identical_section_bytes=la == lb, differences=errors, edges=boundary, first=shown)


def interior_physics(path):
    """Check direct sources and six final neighbors on the interior 80 by 80 footprint.

    This is a local consistency check for static Nether terrain. It ignores partial
    face occlusion and transient updates that may still be in flight at capture end.
    """
    from array import array
    from beichen_data import FULL
    from beichen_dimensions import decode
    from reference_water import changes

    registry = json.loads((FULL / 'data/blocks.json').read_text())
    props = registry['state_fields']
    emission = bytes(row[props.index('light')] for row in registry['states'])
    damping = bytes(max(1, row[props.index('light_damp')]) for row in registry['states'])
    lights, _, _ = trace(path)
    width = 114
    stride = width * width
    ids = array('H', [0]) * (258*stride)
    seen = bytearray(len(ids))

    def offset(x, y, z):
        return (y+1)*stride + (z+65)*width + x+65

    active = False
    changed = set()
    with path.open() as stream:
        for line in stream:
            if not line.startswith('play '):
                continue
            kind, packet = unvar(bytes.fromhex(line.split()[1]))
            if kind == 85:
                if active:
                    break
                _, raw = unvar(packet)
                n, raw = unvar(raw)
                active = raw[:n].decode() == NETHER
                continue
            if not active:
                continue
            if kind == 47:
                cx, cz = struct.unpack('>ii', packet[:8])
                states = decode(packet, range(65536), 16)[0]
                cells = b''.join(lights[cx, cz][1:17])
                base = offset(cx*16, 0, cz*16)
                for i in range(0, len(states), 16):
                    start = base + (i >> 8) * stride + (i >> 4 & 15) * width
                    ids[start:start+16] = array('H', states[i:i+16])
                    for j in range(0, 16, 2):
                        value = cells[(i+j) >> 1]
                        seen[start+j] = value & 15
                        seen[start+j+1] = value >> 4
            elif kind in (9, 87):
                for x, y, z, state in changes(kind, packet):
                    if (x//16, z//16) in lights and 0 <= y < 256:
                        p = offset(x, y, z)
                        ids[p] = state
                        changed.add(p)

    first = []
    differences = 0
    # Exclude the outer ring. No light source in a missing chunk can
    # travel 16 blocks. Above y=127 this view is empty.
    for y in range(128):
        for z in range(-48, 32):
            start = offset(-48, y, z)
            for p in range(start, start+80):
                state = ids[p]
                neighbor = max(seen[p-1], seen[p+1], seen[p-width], seen[p+width],
                               seen[p-stride], seen[p+stride])
                expected = max(emission[state], neighbor - damping[state])
                if expected != seen[p]:
                    differences += 1
                    if len(first) < 5:
                        first.append(dict(position=[p-start-48, y, z], state=state,
                                          expected=expected, delivered=seen[p]))
    return dict(cells=80*80*128, changes=len(changed), differences=differences, first=first)


def hold_lava(c):
    # Once all terrain packets are present, stop the world before the
    # first delayed fluid tick. Await the actual clock response. Keep
    # receiving packets through an additional command response so any
    # pending light updates for this frame reach the recording too.
    from time import monotonic
    from travel import command
    c.sock.settimeout(10)
    until = monotonic() + 10
    for _ in range(2):
        command(c, 'tick freeze')
        c.send(13)
        while True:
            kind, raw = c.recv()
            if kind == 131:
                assert struct.unpack('>f?', raw) == (20., True)
                break
            if kind == 46:
                c.send(28, raw)
            assert kind not in (33, 47, 85) and monotonic() < until


def record(host, serial, i, before_flow):
    if not host or host.startswith('-'):
        raise ValueError('Expected SSH host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    label = 'serial' if serial else 'workers'
    stats = {}
    path = REPORT / f'nether-{label}-{i}.txt'
    with fixture(ssh, full=True) as space:
        if before_flow:
            from beichen_redstone import tick_operator
            tick_operator(ssh, space[0])
        else:
            write_test_operator(ssh, space[0])
        with candidate(host, 'vanilla', 4, 3, full=True, reuse=space, metrics=stats,
                       serial_light=serial) as addr:
            with path.open('w') as out, closing(Visitor(addr, out)) as c:
                c.login()
                c.phase('initial Overworld')
                arrival = c.visit(SPOTS[0], None)
                if before_flow:
                    hold_lava(c)
                else:
                    c.phase('settle boundaries', (-1, -1))
                stats['arrival_ms'] = arrival['elapsed_ms']
    assert stats['block_light_workers'] is (not serial)
    assert stats['secondary_us']['total'] > 0 and stats['dimensions']['nether'] == 49
    assert stats['dimensions']['nether_saved'] == 0
    return path, stats


def verify(host, repetitions, before_flow):
    binary = digest(REPORT.parent / 'bam-arm64')
    report = dict(binary=binary, stock=BUNDLE_DIGEST, before_flow=before_flow, runs=[])
    for i in range(repetitions):
        runs = {}
        for serial in ((True, False) if i % 2 == 0 else (False, True)):
            runs[serial] = record(host, serial, i, before_flow)
        assert digest(REPORT.parent / 'bam-arm64') == binary
        serial, workers = runs[True], runs[False]
        result = compare(serial[0], workers[0])
        stock = compare(REPORT / 'dimensions-java.txt', workers[0])
        physical = interior_physics(workers[0])
        baseline = interior_physics(serial[0])
        report['runs'].append(dict(serial=serial[1], workers=workers[1], comparison=result, serial_interior=baseline,
                                   java=stock, interior=physical))
        (REPORT / 'nether-light.json').write_text(json.dumps(report, indent=2) + '\n')
        print('Lighting', result, flush=True)
        print('Subsequent block changes', baseline['changes'], physical['changes'])
        if before_flow:
            assert baseline['changes'] == physical['changes'] == 0
        assert not baseline['differences'], baseline
        assert result['identical_section_bytes'] and result['differences'] == 0
        print('Isolated interior', physical, flush=True)
        assert not physical['differences'], physical
    for mode in ('serial', 'workers'):
        runs = [row[mode] for row in report['runs']]
        stats = {key: median(r['secondary_us'][key] for r in runs) for key in runs[0]['secondary_us']}
        print(mode, 'median microseconds', stats, 'arrival ms', median(r['arrival_ms'] for r in runs),
              'peak period us', median(r['period_us']['active_max'] for r in runs))
    print('PASS replay of all 18 block-light sections for 49 signed Nether chunks')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--host')
    parser.add_argument('--before-flow', action='store_true', help='Freeze both fresh views before any block changes')
    parser.add_argument('--repeat', type=int, choices=(1, 2, 3), default=1)
    parser.add_argument('--traces', nargs=2, type=Path)
    args = parser.parse_args()
    if not __debug__ or bool(args.host) == bool(args.traces):
        parser.error('Choose --host or --traces and run with assertions enabled')
    if args.host:
        verify(args.host, args.repeat, args.before_flow)
    else:
        print(json.dumps(dict(comparison=compare(*args.traces),
                              interior=[interior_physics(path) for path in args.traces]), indent=2))
