#!/usr/bin/env python3
"""Two-player packet checks for a disposable protocol 779 instance."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
import struct
import time

from protocol import Client, read_var, string, unvar, var


def wait_for(client, wanted, matches=lambda data: True):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        kind, data = client.pump()
        if kind == wanted and matches(data):
            return data
    raise AssertionError(f"Missing entity packet {wanted}")


def spawn(client, entity_type, metadata):
    while True:
        data = BytesIO(wait_for(client, 1))
        eid = read_var(data.read)
        uid = data.read(16)
        if read_var(data.read) == entity_type:
            break
    assert eid >= 0x40000000 and len(uid) == 16
    xyz = struct.unpack(">ddd", data.read(24))
    column = int(xyz[0] // 16), int(xyz[2] // 16)
    assert column in client.loaded
    assert data.read() == bytes(5)
    kind, payload = client.pump()
    assert kind == 102
    assert payload == var(eid) + bytes([5, 8, 1, 8]) + metadata + b"\xff", payload.hex()
    return eid, uid


def removed(client, eid):
    wait_for(client, 79, lambda data: data == var(1) + var(eid))


def exercise(address, trace=None):
    with closing(Client(address, trace)) as owner, closing(Client(address)) as other:
        owner.join("Thrower")
        other.join("Receiver")
        owner.send(41, var(5) + bytes(9) + var(123))
        assert wait_for(owner, 111) == b"\0\0"
        assert wait_for(owner, 5) == var(123)
        stone = bytes([7, 1, 1, 0, 0])
        eid, uid = spawn(owner, 74, stone)
        assert spawn(other, 74, stone) == (eid, uid)

        # A receding observer sees a removal and a fresh snapshot on return.
        other.move(160.5, 105, .5)
        removed(other, eid)
        other.await_window((10, 0), 2)
        other.move(.5, 75, .5)
        assert spawn(other, 74, stone) == (eid, uid)
        other.await_window((0, 0), 2)

        def landed(payload):
            ident, rest = unvar(payload)
            return ident == eid and rest[-1] == 1

        _, body = unvar(wait_for(owner, 129, landed))
        x, y, z = struct.unpack_from(">ddd", body)
        assert abs(x - .5) < .01 and y == 65 and 2 < z < 6, (x, y, z)
        other.move(x, y, z)
        assert wait_for(other, 111) == bytes([0, 2, 1, 0, 0])
        taken, tail = unvar(wait_for(other, 128))
        collector, count = unvar(tail)
        assert taken == eid and collector > 0 and count == var(1)
        removed(other, eid)
        assert wait_for(owner, 128) == var(eid) + var(collector) + var(1)
        removed(owner, eid)

        # The orb seeks the remaining player, granting exactly three points.
        other.close()
        wait_for(owner, 71)
        owner.send(7, string("orb"))
        orb, orb_uid = spawn(owner, 50, bytes([1, 3]))
        assert eid != orb and uid != orb_uid
        bars = wait_for(owner, 106)
        assert bars == struct.pack(">f", 3 / 7) + bytes([0, 3])
        assert unvar(wait_for(owner, 128))[0] == orb
        removed(owner, orb)

        # Creative drops supply their stack via signed slot -1.
        owner.send(57, b"\xff\xff\x01" + var(725) + b"\0\0")
        red, _ = spawn(owner, 74, b"\x07\x01" + var(725) + b"\0\0")
        assert red != eid
        print("PASS entity delivery, motion, view changes, pickup, orb XP and creative drops")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("port", type=int)
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args()
    if args.port == 25565:
        parser.error("Select a disposable test port.")
    if args.trace:
        with args.trace.open("w") as dest:
            exercise((args.host, args.port), dest)
    else:
        exercise((args.host, args.port))
