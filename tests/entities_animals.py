#!/usr/bin/env python3
"""Summon and observe all supported passive types on a fresh disposable server."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
import struct
import time

from entities import wait_for
from protocol import Client, read_var, string, unvar, var

# Type ID, metadata accessor, serializer, optional sound variant fields.
KINDS = {
    'sheep': (116, 18, 0, b''),
    'cow': (30, 18, 23, bytes([19, 24, 0])),
    'pig': (103, 19, 28, bytes([20, 29, 1])),
    'chicken': (26, 18, 30, bytes([19, 31, 0])),
}


def animal_snapshot(client, kind):
    type_id, accessor, serializer, sound = KINDS[kind]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        src = BytesIO(wait_for(client, 1))
        eid = read_var(src.read)
        uid = src.read(16)
        if read_var(src.read) != type_id:
            continue
        x, y, z = struct.unpack('>ddd', src.read(24))
        if abs(x - .5) > 4 or abs(z - .5) > 4:
            continue  # ambient animal
        assert eid >= 0x40000000 and y == 65 and (int(x // 16), int(z // 16)) in client.loaded
        assert src.read(1) == b'\0' and len(src.read(3)) == 3 and src.read() == b'\0'
        packet, data = client.pump()
        hp = {'sheep': 8, 'pig': 10, 'cow': 10, 'chicken': 4}[kind]
        prefix = var(eid) + bytes([5, 8, 1, 9, 3]) + struct.pack('>f', hp) + bytes([accessor, serializer])
        assert packet == 102 and data.startswith(prefix)
        value = data[len(prefix)]
        assert value < (16 if kind == 'sheep' else 3)
        assert data[len(prefix) + 1:] == sound + b'\xff'
        return eid, uid, (x, y, z)
    raise AssertionError(f'Missing {kind} near spawn')


def exercise(address, trace=None):
    with closing(Client(address, trace)) as a, closing(Client(address)) as b:
        a.join('Shepherd')
        b.join('Observer')
        ids = set()
        for name in KINDS:
            a.send(7, string('summon ' + name))
            first = animal_snapshot(a, name)
            assert animal_snapshot(b, name) == first
            eid, _, start = first
            assert eid not in ids
            ids.add(eid)
            moved = wait_for(a, 129, lambda payload: unvar(payload)[0] == eid)
            _, fields = unvar(moved)
            x, y, z = struct.unpack_from('>ddd', fields)
            assert (x, y, z) != start and y == 65 and fields[-1] == 1
            assert unvar(wait_for(a, 86, lambda data: unvar(data)[0] == eid))[0] == eid
            time.sleep(.45)
        # Leaving the delivery window removes the animal for just this peer.
        b.move(160.5, 110, .5)
        outstanding = ids.copy()
        while outstanding:
            payload = wait_for(b, 79)
            n, rest = unvar(payload)
            if n == 1:
                outstanding.discard(unvar(rest)[0])
        b.await_window((10, 0), 2)
        # The remaining observer still sees movement after the other moved.
        wait_for(a, 129, lambda payload: unvar(payload)[0] in ids)
        print('PASS four passive types, metadata, movement, two observers and view exits')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('port', type=int)
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args()
    if args.port == 25565:
        parser.error('Select a disposable test port.')
    if args.trace:
        with args.trace.open('w') as dest:
            exercise((args.host, args.port), dest)
    else:
        exercise((args.host, args.port))
