#!/usr/bin/env python3
"""Two-viewer container regression for a disposable protocol 779 world."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
import struct
import time

from protocol import Client, block, read_var, string, unvar, var


def read_stack(data):
    count = read_var(data.read)
    if not count:
        return 0, 0
    assert 1 <= count <= 64
    item = read_var(data.read)
    assert item and data.read(2) == bytes(2)
    return item, count


def prediction(item):
    return b"\1" + var(item) + b"\1\0\0" if item else b"\0"


class Menu:
    def __init__(self, client, position, title, seq, large=False):
        self.client = client
        self.size = 90 if large else 63
        hit = struct.pack(">fff??", .5, 1., .5, False, False)
        client.send(66, var(0) + position + var(1) + hit + var(seq))
        self.window, rest = unvar(client.until(61))
        kind, rest = unvar(rest)
        assert 1 <= self.window <= 100 and kind == (5 if large else 21 if title == "Shulker Box" else 2)
        assert rest == b"\x08" + struct.pack(">H", len(title)) + title.encode()
        self.update()
        assert client.until(5) == var(seq)

    def update(self):
        data = BytesIO(self.client.until(19))
        assert read_var(data.read) == self.window
        self.state = read_var(data.read)
        assert read_var(data.read) == self.size
        self.stacks = [read_stack(data) for _ in range(self.size)]
        self.slots = [item for item, _ in self.stacks]
        self.cursor, self.quantity = read_stack(data)
        assert not data.read()

    def click(self, slot, mode=0, button=0, changes=(), held=0, state=None, raw=None):
        body = var(self.window) + var(self.state if state is None else state)
        body += struct.pack(">hBB", slot, button, mode)
        if raw is None:
            raw = var(len(changes))
            for index, item in changes:
                raw += struct.pack(">h", index) + prediction(item)
            raw += prediction(held)
        self.client.send(18, body + raw)
        self.update()

    def close(self, forced=False):
        if forced:
            assert self.client.until(18) == var(self.window)
        else:
            self.client.send(19, var(self.window))
        assert self.client.until(99) == var(0)
        corrected = []
        for expected in range(36):
            packet = BytesIO(self.client.until(111))
            assert read_var(packet.read) == expected
            corrected.append(read_stack(packet))
            assert not packet.read()
        self.corrected = corrected
        return [item for item, _ in corrected]


def exercise(address, trace=None):
    with closing(Client(address, trace)) as owner, closing(Client(address)) as friend:
        owner.join("Keeper")
        friend.join("Visitor")
        friend.send(57, b"\0\x24\0")  # Clear hotbar slot zero.
        y = int(owner.pos[1])
        pos = block(1, y, 2)

        def place(name):
            owner.send(7, string(f"setblock 1 {y} 2 {name}"))
            value = owner.until(9, lambda p: p.startswith(pos))
            assert unvar(value[8:])[0]
            assert b"Set " in owner.until(125)
            return value

        place("chest")
        a = Menu(owner, pos, "Chest", 1)
        assert friend.until(8) == pos + b"\1\1" + var(245)
        b = Menu(friend, pos, "Chest", 2)
        assert a.stacks[54] == (1, 1) and not any(a.slots[:54]) and not b.slots[54]
        # Predicted components, forbidden clones and out-of-range slot
        # actions must all return the original inventory.
        initial = a.slots.copy()
        a.click(54, raw=b"\0\1\1\1\1\0")
        a.click(54, mode=3, button=2, held=1)
        a.click(-999, changes=[(54, 0)], held=1)
        assert a.slots == initial and not a.cursor

        a.click(54, changes=[(54, 0)], held=1)
        assert not a.slots[54] and a.cursor == 1
        a.click(0, button=1, changes=[(0, 1)])
        b.update()
        assert a.slots[0] == b.slots[0] == 1 and not a.cursor
        # Both viewers can see a source until somebody commits the move.
        a.click(0, changes=[(0, 0)], held=1)
        assert a.cursor == 1
        old_state = a.state
        b.click(0, mode=1, changes=[(0, 0), (54, 1)])
        assert b.slots[54] == 1 and not b.slots[0]
        a.update()
        assert not a.cursor and not a.slots[0]
        a.click(54, state=old_state, changes=[(54, 1)])
        assert not a.slots[54] and not a.cursor
        a.click(2, mode=2, button=1)
        b.update()
        assert a.slots[2] == b.slots[2] == initial[55] and not a.slots[55]
        a.click(2)
        assert a.cursor == initial[55]
        corrected = a.close()
        assert not corrected[0] and not corrected[1]

        a = Menu(owner, pos, "Chest", 3)
        assert a.slots[2] == initial[55] and not a.cursor
        friend.move(10.5, y, .5)
        assert b.close(forced=True)[0] == 1
        owner.send(41, var(0) + pos + var(1) + var(4))
        assert not a.close(forced=True)[0]
        assert owner.until(5) == var(4)

        for seq, (name, title) in enumerate([("barrel", "Barrel"),
                                             ("red_shulker_box", "Shulker Box")], 5):
            time.sleep(.45)  # Command cooldown.
            block_update = place(name)
            menu = Menu(owner, pos, title, seq)
            assert not any(menu.slots[:27])
            menu.click(56, mode=1)
            assert menu.slots[0] == initial[56] and not menu.slots[56]
            menu.click(0, mode=2, button=2)
            assert not menu.slots[0] and menu.close()[2] == initial[56]
            if name == "barrel":
                assert owner.until(9) == block_update
            else:
                assert owner.until(8).startswith(pos + b"\1\0")
        print("PASS container GUI, shared storage, stale clicks, hotbar moves, reach and removal")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("port", type=int)
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args()
    if args.port == 25565:
        parser.error("Select a disposable test port.")
    if args.trace:
        with args.trace.open("w") as out:
            exercise((args.host, args.port), out)
    else:
        exercise((args.host, args.port))
