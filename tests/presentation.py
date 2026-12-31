#!/usr/bin/env python3
"""Record one player's appearance at a second client on a private server."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from time import sleep
import json
import struct

from protocol import string, unvar, var
from reference import Observer, ROOT, arm64, digest, native, vanilla


class Listener(Observer):
    def __init__(self, address, name, trace=None):
        super().__init__(address, trace)
        self.name = name
        self.watched = []
        self.last = None

    def hello(self, unused):
        return super().hello(self.name)

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play':
            if kind == 51:
                self.eid = int.from_bytes(data[:4], 'big')
            elif kind == 64:
                self.last = data
            elif kind == 35:
                self.watched.append((kind, int.from_bytes(data[:4], 'big'), data[4:]))
            elif kind in (3, 55, 56, 58, 86, 102, 105, 124, 129):
                self.watched.append((kind, *unvar(data)))
        return kind, data

    def fence(self, n):
        ping = struct.pack('>Q', n)
        self.send(13)
        self.send(38, ping)
        while self.last != ping:
            self.observe()


def examine(address, console=None, trace=None):
    with closing(Listener(address, 'OnePilot', trace)) as a, closing(Listener(address, 'SecondPilot')) as b:
        a.login()
        a.phase('watcher')
        if console:
            console('fill -4 65 -4 4 89 4 air')
            console('fill -4 64 -4 4 64 4 stone')
            console('tp OnePilot 0.5 65 0.5 0 0')
            a.phase('origin', (0, 0))
        b.login()
        b.phase('visitor')
        if console:
            console('tp SecondPilot 2.5 65 0.5 0 0')
        else:
            b.move(2.5, 65, .5)
        b.phase('origin', (0, 0))
        rows = []

        def step(label, *commands):
            for kind, body in commands:
                b.send(kind, body)
            index = len(rows) + 1
            b.fence(index)
            sleep(.42 if console else .19)
            a.fence(index)
            observed = [[kind, raw.hex()] for kind, owner, raw in a.watched if owner == b.eid]
            a.watched.clear()
            rows.append([label, observed])

        def slot(at, amount):
            return 57, struct.pack('>hB', at, amount) + (b'\1\0\0' if amount else b'')

        step('spawn')
        step('hold 32 stone', slot(36, 32))
        step('punch', (46, b''))
        step('hold 1 stone', slot(36, 1))
        step('crouch', (43, b'\x20'))
        step('stand', (43, b'\x00'))
        step('sprint', (42, var(b.eid) + bytes([1, 0])), (43, b'\x41'))
        step('walk', (42, var(b.eid) + bytes([2, 0])), (43, b'\x01'))
        step('hand and skin', (14, string('en_us') + bytes([2, 0, 1, 7, 0, 0, 1, 0])))
        step('move', (31, struct.pack('>dddffB', 3.5, 65., 2.5, 90., 10., 1)))
        step('rotate', (32, struct.pack('>ffB', -15., 4., 1)))
        step('deselect', slot(36, 0))
        step('offhand', slot(45, 7))
        step('swap', (41, bytes([8]) + bytes(9) + var(7)))
        step('swingoff', (46, b''))
        step('deselect both', slot(36, 0), slot(45, 0))
        step('idle', (46, b''))
    return rows


def normalize(rows):
    # Compare endpoints. The dedicated server may include a step interval
    # and zero-displacement refreshes. Blood & Metal sends single-step moves.
    out = {}
    for label, packets in rows:
        if label == 'spawn':
            continue  # Blood & Metal starts with a populated hotbar.
        result = []
        for kind, raw in packets:
            data = bytes.fromhex(raw)
            if kind in (55, 56, 58):
                flags, data = data[0], data[1:]
                if flags & 2:
                    start, data = unvar(data)
                    end, data = unvar(data)
                    assert start <= end
                assert flags & ~3 == 0
                if kind == 55 and data == bytes(6):
                    continue
                raw = (bytes([flags & 1]) + data).hex()
            result.append([kind, raw])
        out[label] = result
    return out


def compare(rows, expected):
    a, b = normalize(rows), normalize(expected)
    assert a.keys() == b.keys() and len(a) == 16
    for label in b:
        assert b[label] and a[label] == b[label], (label, a[label], b[label])
    print(f'PASS {len(a)} Java player appearance, motion, held stack and swing actions')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--arm-host')
    parser.add_argument('--reference', action='store_true', help='Collect fresh Java results first')
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args()
    baseline = ROOT / 'build/appearance-java.json'
    if args.reference:
        with vanilla() as server:
            observed = examine(*server)
        baseline.write_text(json.dumps(observed, indent=1) + '\n')
    if not baseline.exists():
        parser.error('Collect a baseline using --reference first')
    arch = 'arm64' if args.arm_host else 'amd64'
    target = arm64(args.arm_host, digest(ROOT / 'build/workshop-arm64')) if args.arm_host else native()
    with target as endpoint:
        if args.trace:
            with args.trace.open('w') as trace:
                results = examine(*endpoint, trace)
        else:
            results = examine(*endpoint)
    (ROOT / f'build/appearance-{arch}.json').write_text(json.dumps(results, indent=1) + '\n')
    compare(results, json.loads(baseline.read_text()))
