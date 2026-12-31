#!/usr/bin/env python3
"""Exercise summoned animals across real eviction, restart and death on loopback."""
from contextlib import closing
from io import BytesIO
from pathlib import Path
import re
import struct
import tempfile
import time

from entities import wait_for
from entities_animals import animal_snapshot
from entities_interact import event, health
from local import ROOT, server
from protocol import Client, read_var, unvar, var
from travel import command, settled, shift, travel


class Observer(Client):
    """Capture spawn/metadata pairs even during the initial chunk batches."""

    def __init__(self, address):
        super().__init__(address)
        self.active = {}
        self.snapshots = {}
        self.removals = []

    def pump(self, feedback=20.):
        kind, data = super().pump(feedback)
        if kind == 1:
            src = BytesIO(data)
            ident = read_var(src.read)
            uid = src.read(16)
            if read_var(src.read) == 26:  # chicken
                x, y, z = struct.unpack(">ddd", src.read(24))
                assert (int(x // 16), int(z // 16)) in self.loaded
                assert ident not in self.active, ("duplicate spawn", ident)
                self.active[ident] = uid, (x, y, z)
        elif kind == 102:
            ident, fields = unvar(data)
            if ident in self.active and fields.startswith(bytes([5, 8, 1, 9, 3])):
                hp, = struct.unpack_from(">f", fields, 5)
                assert fields[9:11] == bytes([18, 30]) and fields[12:] == bytes([19, 31, 0, 255])
                uid, position = self.active[ident]
                self.snapshots.setdefault(ident, []).append((uid, hp, fields[11], position))
        elif kind == 79:
            src = BytesIO(data)
            for _ in range(read_var(src.read)):
                ident = read_var(src.read)
                self.removals.append(ident)
                self.active.pop(ident, None)
        return kind, data

    def restored(self, target, count, uid, variant):
        deadline = time.monotonic() + 6
        while len(self.snapshots.get(target, ())) < count:
            assert time.monotonic() < deadline, ("missing restored chicken", target)
            self.pump()
        assert len(self.snapshots[target]) == count
        match = self.snapshots[target][-1]
        assert match[:3] == (uid, 2., variant), match
        return match[3]

    def locate(self):
        command(self, "entities")
        wait_for(self, 125, lambda _: self.chat[-1].startswith("Chicken at "))
        return tuple(map(int, re.findall(r"-?\d+", self.chat[-1])))


def run():
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as folder:
        sidecar = Path(folder) / "workshop.bcw.d" / "animals.bca"
        with server(folder, 1) as address, closing(Observer(address)) as a:
            a.join("Keeper")
            # The origin is pinned. Summon west of it to exercise true eviction.
            a.move(-2.5, 65, .5)
            a.await_window((-1, 0), 2)
            command(a, "summon chicken")
            target, uid, start = animal_snapshot(a, "chicken")
            assert start[0] < 0
            variant = a.snapshots[target][0][2]
            a.send(1, var(target))
            health(a, target, 2)
            shift(a, 968.5, -283.5, 2)
            assert settled(a, 50)["evicted"] >= 48
            assert target not in a.active and a.removals.count(target) == 1
            sleeping = a.locate()
            assert sleeping[0] < 0
            travel(a, "spawn", (0, 0), 2)
            returned = a.restored(target, 2, uid, variant)
            assert all(abs(now - prev) < 2 for now, prev in zip(returned, sleeping))
            # Shut down with the animal asleep in an evicted column.
            shift(a, 968.5, -283.5, 2)
            settled(a, 50)
            sleeping = a.locate()
            assert a.removals.count(target) == 2 and target not in a.active
        assert sidecar.read_bytes()[:4] == b"BCA1"

        with server(folder, 1) as address:
            # Shift the connection ID. Ownership must follow the login profile.
            with closing(Client(address)) as probe:
                assert probe.status() == 0
            with closing(Observer(address)) as b:
                b.join("Keeper", center=(60, -18))
                travel(b, "spawn", (0, 0), 2)
                restarted = b.restored(target, 1, uid, variant)
                assert all(abs(now - prev) < 2 for now, prev in zip(restarted, sleeping))
                time.sleep(.6)
                x, y, z = b.locate()
                b.move(x + .5, y, z + .5)
                b.send(1, var(target))
                event(b, target, 3)
                health(b, target, 0)
                assert len(b.snapshots[target]) == 1
                # Stop during the death animation. No restart may revive this animal.

        with server(folder, 1) as address, closing(Observer(address)) as c:
            c.join("Keeper", center=(x // 16, z // 16))
            travel(c, "spawn", (0, 0), 2)
            settled(c, 49)
            command(c, "entities")
            wait_for(c, 125, lambda _: c.chat[-1].startswith("Items "))
            settled(c, 49)
            assert target not in c.snapshots
            assert not any(line.startswith("Chicken at ") for line in c.chat)
        print("PASS summoned chicken, real eviction and return, restart, health, profile and final death")


if __name__ == "__main__":
    run()
