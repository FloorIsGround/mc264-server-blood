#!/usr/bin/env python3
"""Local protocol 779 stack transfers, restart and partial item collection."""
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import time

from containers import Menu, read_stack
from entities import removed, spawn, wait_for
from local import ROOT, server
from protocol import Client, block, read_var, string, unvar, var

CHEST = block(2, 65, 2)
STONE, SIGN = 1, 1125


def creative(c, slot, item=0, count=0):
    c.send(57, struct.pack('>h', slot) + var(count) + (var(item) + bytes(2) if count else b''))


def correction(c, slot, item, count):
    data = BytesIO(wait_for(c, 111))
    assert read_var(data.read) == slot
    assert read_stack(data) == (item, count) and not data.read()


def save(address):
    with closing(Client(address)) as a, closing(Client(address)) as b:
        a.join('StackWriter')
        b.join('StackViewer')
        a.send(7, string('setblock 2 65 2 chest'))
        assert wait_for(a, 9).startswith(CHEST)
        creative(a, 9, STONE, 35)
        creative(a, 10, STONE, 7)
        creative(a, 35, SIGN, 16)
        creative(a, 9, STONE, 65)
        correction(a, 9, STONE, 35)
        creative(a, 35, SIGN, 17)
        correction(a, 35, SIGN, 16)
        x = Menu(a, CHEST, 'Chest', 1)
        y = Menu(b, CHEST, 'Chest', 2)
        assert x.stacks[27] == (STONE, 35) and x.stacks[53] == (SIGN, 16)
        x.click(27, button=1)
        assert x.stacks[27] == (STONE, 17) and x.quantity == 18
        x.click(0, button=1)
        y.update()
        assert x.quantity == 17 and y.stacks[0] == (STONE, 1)
        x.click(0)
        y.update()
        assert not x.cursor and y.stacks[0] == (STONE, 18)
        x.click(27, mode=1)
        y.update()
        x.click(53, mode=2, button=1)
        x.click(1, mode=2, button=1)
        y.update()
        assert y.stacks[1] == (SIGN, 16)
        for slot in (28, 54):
            x.click(slot, mode=1)
            y.update()
        assert y.stacks[0] == x.stacks[0] == (STONE, 43)
        y.click(0, button=1)
        before = y.state
        assert y.quantity == 22
        x.click(0, button=1)
        x.click(29, button=1)
        y.update()
        assert not y.quantity and y.stacks[0] == (STONE, 42)
        y.click(54, state=before)
        assert y.stacks[54] == (STONE, 1) and y.stacks[0] == (STONE, 42)
        x.close()
        y.close()
        assert x.corrected[11] == (STONE, 1)


def take(c, eid, amount):
    identity, tail = unvar(wait_for(c, 128))
    collector, count = unvar(tail)
    assert identity == eid and collector > 0 and count == var(amount)
    removed(c, eid)


def restore(address):
    with closing(Client(address)) as c:
        c.join('StackReader')
        creative(c, 36)
        creative(c, 44, STONE, 50)
        menu = Menu(c, CHEST, 'Chest', 3)
        assert menu.stacks[:2] == [(STONE, 42), (SIGN, 16)]
        menu.click(0, mode=1)
        assert menu.stacks[62] == (STONE, 64) and menu.stacks[54] == (STONE, 28)
        menu.click(1, mode=1)
        assert menu.stacks[53] == (SIGN, 16)
        assert not any(menu.slots[:27])
        menu.close()
        assert menu.corrected[35] == (SIGN, 16)

        c.send(41, var(5) + bytes(9) + var(4))
        correction(c, 0, STONE, 27)
        assert wait_for(c, 5) == var(4)
        first, _ = spawn(c, 74, bytes([7, 1, 1, 0, 0]))
        time.sleep(.35)
        c.send(41, var(4) + bytes(9) + var(5))
        correction(c, 0, 0, 0)
        assert wait_for(c, 5) == var(5)
        second, _ = spawn(c, 74, bytes([7, 27, 1, 0, 0]))
        assert first != second

        # A single free unit after the first drop can take only one
        # from the second entity. Its metadata must retain all 26 others.
        creative(c, 36, STONE, 62)
        for slot in range(9, 36):
            creative(c, slot, 2, 64)
        event = wait_for(c, 129, lambda d: unvar(d)[0] == second and d[-1] == 1)
        c.move(*struct.unpack_from('>ddd', unvar(event)[1]))
        correction(c, 0, STONE, 63)
        take(c, first, 1)
        correction(c, 0, STONE, 64)
        metadata = wait_for(c, 102, lambda d: unvar(d)[0] == second)
        assert unvar(metadata)[1] == bytes([8, 7, 26, 1, 0, 0, 255])
        creative(c, 9)
        correction(c, 9, STONE, 26)
        take(c, second, 26)


def run():
    with TemporaryDirectory(dir=ROOT / 'build') as folder:
        with server(folder, 1, 'packs.bcw') as address:
            save(address)
        record = Path(folder) / 'packs.bcw.d/c.0.0.bce'
        assert record.read_bytes().startswith(b'BCE3')
        with server(folder, 1, 'packs.bcw') as address:
            restore(address)
        assert record.read_bytes()[:4] in (b'BCE1', b'BCE2')
    print('PASS count caps, shared stacks, stale clicks, restart, split, merge, drops and partial pickup')


if __name__ == '__main__':
    run()
