#!/usr/bin/env python3
"""Verify two-player use, injury and removal on a fresh disposable server."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import struct
import time

from entities import removed, spawn, wait_for
from entities_animals import animal_snapshot
from protocol import Client, string, unvar, var


def health(client, target, value):
    data = wait_for(client, 102, lambda packet: unvar(packet)[0] == target)
    assert data == var(target) + bytes([9, 3]) + struct.pack(">f", value) + b"\xff"


def event(client, target, status):
    data = wait_for(client, 35, lambda packet: packet[:4] == struct.pack(">I", target))
    assert data == struct.pack(">IB", target, status)


def exercise(address, trace=None):
    with closing(Client(address, trace)) as a, closing(Client(address)) as b:
        a.join("Keeper")
        b.join("Watcher")
        a.send(7, string("summon chicken"))
        initial = animal_snapshot(a, "chicken")
        assert animal_snapshot(b, "chicken") == initial
        target, _, start = initial
        # Main-hand use at a compact local hit point, followed by the offhand.
        a.send(26, var(target) + bytes.fromhex("00 29335fff9996 00"))
        a.send(26, var(target) + bytes.fromhex("01 29335fff9996 00"))
        for client in (a, b):
            event(client, target, 18)
            health(client, target, 4)
        assert any("Chicken | 4/4" in text for text in a.chat)
        time.sleep(.4)

        # Only one of the duplicate attacks should apply.
        a.send(1, var(target))
        a.send(1, var(target))
        for client in (a, b):
            data = wait_for(client, 26, lambda packet: unvar(packet)[0] == target)
            kind, raw = unvar(unvar(data)[1])
            cause, raw = unvar(raw)
            direct, flags = unvar(raw)
            assert kind == 34 and cause == direct and cause > 1 and flags == b"\0"
            health(client, target, 2)
        _, pose = unvar(wait_for(a, 129, lambda data: unvar(data)[0] == target
                                 and struct.unpack_from(">d", unvar(data)[1], 8)[0] > start[1]))
        x, _, z = struct.unpack_from(">ddd", pose)
        assert z > start[2]
        # Move with the target before the second hit.
        a.move(x, start[1], z)
        time.sleep(.5)
        a.send(1, var(target))
        a.send(1, var(target))
        for client in (a, b):
            event(client, target, 3)
            health(client, target, 0)
            removed(client, target)
            assert client.packets.count(26) == 1
            assert client.packets.count(35) == 2
        reward, _ = spawn(a, 50, bytes([1, 1]))
        assert wait_for(a, 106) == struct.pack(">f", 1 / 7) + bytes([0, 1])
        assert unvar(wait_for(a, 128))[0] == reward
        removed(a, reward)
        print("PASS paired use, knockback, single damage and death events, removal and XP")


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
