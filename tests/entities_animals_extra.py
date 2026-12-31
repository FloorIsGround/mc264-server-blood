#!/usr/bin/env python3
"""Check both new animal types against the live native wire and a clean restart."""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from io import BytesIO
from pathlib import Path
import struct
import tempfile
import time

from commands import Observer, tree
from entities import wait_for
from local import ROOT, server
from protocol import read_var, unvar
from travel import command, settled


class Keeper(Observer):
    def __init__(self, address, trace=None):
        super().__init__(address, trace)
        self.spawn = {}
        self.bodies = {}

    def pump(self, feedback=20.):
        packet, data = super().pump(feedback)
        if packet == 1:
            reader = BytesIO(data)
            target = read_var(reader.read)
            uid = reader.read(16)
            kind = read_var(reader.read)
            if kind in (64, 113):
                x, y, z = struct.unpack(">ddd", reader.read(24))
                assert (int(x // 16), int(z // 16)) in self.loaded
                if abs(x - .5) <= 8 and abs(z - .5) <= 8 and 62 <= y <= 66:
                    assert target not in self.spawn
                    self.spawn[target] = kind, uid
        elif packet == 102:
            target, fields = unvar(data)
            if target in self.spawn and fields.startswith(bytes([5, 8, 1, 9, 3])):
                kind, uid = self.spawn[target]
                hp, = struct.unpack_from(">f", fields, 5)
                assert target not in self.bodies
                if kind == 113:
                    assert hp == 3 and fields[9:11] == bytes([18, 1])
                    assert fields[11] <= 5 and fields[12:] == b"\xff"
                else:
                    assert hp == 10 and fields[9:11] == bytes([18, 8])
                    assert fields[11] <= 1 and fields[12:] == bytes([19, 8, 1, 20, 8, 1, 255])
                self.bodies[target] = kind, uid, fields
        return packet, data

    def expect(self, kind):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            for target, (value, _, _) in self.bodies.items():
                if value == kind:
                    return target
            self.pump()
        raise AssertionError(("missing animal", kind, self.spawn))


def run(trace=None):
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
        with server(folder, 1) as address, closing(Keeper(address, trace)) as first:
            first.join("FieldGuide")
            assert {"summon rabbit", "summon goat"} <= tree(first.initial[17])
            for name, kind in (("rabbit", 113), ("goat", 64)):
                command(first, "summon " + name)
                target = first.expect(kind)
                wait_for(first, 129, lambda data: unvar(data)[0] == target)
            assert len(first.bodies) == 2
        with server(folder, 1) as address, closing(Keeper(address)) as back:
            back.join("FieldGuide")
            back.expect(113)
            back.expect(64)
            settled(back, 49)
            assert back.bodies == first.bodies
            command(back, "entities")
            wait_for(back, 125, lambda _: back.chat[-1].startswith("Goat at "))
            assert sum(msg.startswith("Rabbit at ") for msg in back.chat) == 1
        print("PASS rabbit and goat commands, spawn, movement, metadata, identities and durable restart")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args()
    with (args.trace.open("w") if args.trace else nullcontext()) as output:
        run(output)
