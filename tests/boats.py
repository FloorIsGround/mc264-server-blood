#!/usr/bin/env python3
"""Exercise a single-seat boat with two loopback peers and a disposable world."""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from io import BytesIO
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory
import time

from commands import Observer, tree
from entities import wait_for
from local import ROOT, server
from locate import reply
from protocol import read_var, unvar, var
from travel import block_state, command, travel


class Sailor(Observer):
    def __init__(self, address, trace=None):
        super().__init__(address, trace)
        self.available = {}
        self.seats = {}
        self.seen = set()
        self.boarded = []

    def recv(self):
        packet, data = super().recv()
        if self.state == "play" and packet == 51:
            self.ident, = struct.unpack_from(">I", data)
        return packet, data

    def pump(self, feedback=20.):
        packet, data = super().pump(feedback)
        src = BytesIO(data)
        if packet == 1:
            ident = read_var(src.read)
            uid = src.read(16)
            kind = read_var(src.read)
            self.seen.add(ident)
            if kind == 92:
                assert ident not in self.available, ("duplicate boat", ident)
                xyz = struct.unpack(">ddd", src.read(24))
                assert (int(xyz[0] // 16), int(xyz[2] // 16)) in self.loaded
                self.available[ident] = uid, xyz
        elif packet == 110:
            vessel = read_var(src.read)
            count = read_var(src.read)
            assert vessel in self.available and count in (0, 1)
            if count:
                rider = read_var(src.read)
                assert rider == self.ident or rider in self.seen, ("missing rider", rider)
                self.seats[vessel] = rider
                self.boarded.append((vessel, rider))
            else:
                self.seats.pop(vessel, None)
            assert not src.read()
        elif packet == 79:
            for _ in range(read_var(src.read)):
                ident = read_var(src.read)
                self.available.pop(ident, None)
                self.seats.pop(ident, None)
                self.seen.discard(ident)
        return packet, data

    def expect(self, predicate):
        deadline = time.monotonic() + 8
        while not predicate():
            assert time.monotonic() < deadline, (self.available, self.seats, self.chat[-4:])
            self.pump()

    def use(self, ident):
        self.send(26, var(ident) + bytes.fromhex("00 29335fff9996 00"))

    def steer(self, x, y, z):
        self.send(35, b"\1\1")
        self.send(34, struct.pack(">dddffB", x, y, z, 0., 0., 0))
        self.send(13)


def find_lane(client):
    """Pick open surface water around a real Z boundary in the sent terrain."""
    hint = reply(client, "locate biome deep_ocean", "Found ")
    x, z = map(int, re.search(r"at (-?\d+) (-?\d+)", hint).groups())
    travel(client, f"tp {x} 63 {z}", (x // 16, z // 16), 2)
    for cx, cz in sorted(client.loaded, key=lambda key: abs(key[0]-x//16) + abs(key[1]-z//16)):
        if (cx, cz+1) not in client.loaded:
            continue
        px, boundary = cx * 16 + 8, (cz + 1) * 16
        if all(block_state(client.loaded[i // 16, j // 16], i, 62, j) == 89
               for i in range(px-2, px+3) for j in range(boundary-6, boundary+4)):
            return px, boundary - 4
    raise AssertionError("no open water lane in seed 34")


def exercise(address, trace=None):
    with closing(Sailor(address, trace)) as rider, closing(Sailor(address)) as watch:
        rider.join("Skipper")
        watch.join("Pier")
        assert "summon boat" in tree(rider.initial[17])
        assert reply(rider, "summon boat", "Stand beside open water")
        x, z = find_lane(rider)
        here = x // 16, z // 16
        rider.move(x+.5, 63, z+.5)
        rider.await_window(here, 2)
        travel(watch, f"tp {x} 63 {z}", here, 2)
        command(rider, "summon boat")
        rider.expect(lambda: rider.available)
        ident, (uid, pos) = next(iter(rider.available.items()))
        watch.expect(lambda: ident in watch.available)
        assert watch.available[ident] == (uid, pos)
        assert pos == (x+.5, 62.6, z+3.5), pos
        # A nearby observer cannot take over, delete or move another boat.
        watch.use(ident)
        watch.send(1, var(ident))
        watch.steer(*pos)
        rider.use(ident)
        rider.expect(lambda: rider.seats.get(ident) == rider.ident)
        watch.expect(lambda: watch.seats.get(ident) == rider.ident)
        assert watch.boarded == [(ident, rider.ident)]
        # Ordinary controller motion reaches the watcher and moves the view.
        for i in (1, 2, 3):
            xyz = pos[0], pos[1], pos[2] + .35 * i
            rider.steer(*xyz)
            payload = wait_for(watch, 129, lambda data: unvar(data)[0] == ident)
            assert struct.unpack_from(">ddd", unvar(payload)[1]) == xyz
        rider.await_window((here[0], here[1]+1), 2)
        rider.steer(xyz[0]+150, xyz[1], xyz[2])
        assert wait_for(rider, 59) == struct.pack(">dddff", *xyz, 0., 0.)
        # A returning observer sees both entities before their attachment.
        travel(watch, "spawn", (0, 0), 2)
        watch.expect(lambda: ident not in watch.available)
        travel(watch, f"tp {x} 63 {z}", here, 2)
        watch.expect(lambda: watch.seats.get(ident) == rider.ident)
        assert watch.available[ident] == (uid, xyz)
        assert len(watch.boarded) == 2
        rider.send(43, b"\x20")
        rider.expect(lambda: ident not in rider.seats)
        watch.expect(lambda: ident not in watch.seats)
        wait_for(rider, 74)
        rider.send(43, b"\x00")
        assert ident in rider.available
        time.sleep(.35)
        rider.use(ident)
        rider.expect(lambda: ident in rider.seats)
        watch.expect(lambda: ident in watch.seats)
        travel(rider, "spawn", (0, 0), 2)
        watch.expect(lambda: ident not in watch.available)
        assert not rider.seats
        # Connection loss also releases the transient vehicle.
        travel(rider, f"tp {x} 63 {z}", here, 2)
        command(rider, "summon boat")
        rider.expect(lambda: rider.available)
        replacement = next(iter(rider.available))
        assert replacement != ident
        rider.use(replacement)
        watch.expect(lambda: replacement in watch.seats)
        rider.close()
        watch.expect(lambda: replacement not in watch.available)
        assert not watch.seats
        print("PASS ownership, steering across a boundary, observer re-entry, correction, Shift, travel and disconnect")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(dir=ROOT / "build") as folder, server(folder, 1) as host:
        with (args.trace.open("w") if args.trace else nullcontext()) as output:
            exercise(host, output)
