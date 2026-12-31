#!/usr/bin/env python3
"""Two viewers and two restarts across the signed X boundary on loopback."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import struct

from containers import Menu
from local import ROOT, server
from packs import creative
from protocol import Client, block, var
from restart import hardware
from travel import block_state, command

LEFT = (-1, 65, 2)
RIGHT = (0, 65, 2)
SINGLE, WEST_HALF, EAST_HALF = 5544, 5546, 5548
STONE, SIGN, CHEST = 1, 1125, 416


def changed(client, pos, state):
    raw = client.until(9)
    assert raw == block(*pos) + var(state), (pos, state, raw.hex())


def place(client, pos, seq):
    hit = struct.pack('>fffBB', .5, 1., .5, 0, 0)
    client.send(66, var(0) + block(pos[0], 64, pos[2]) + var(1) + hit + var(seq))


def large(client, pos, seq):
    return Menu(client, block(*pos), "Large Chest", seq, large=True)


def build(address, trace):
    with closing(Client(address, trace)) as a, closing(Client(address)) as b:
        a.join('ChestBuilder')
        b.join('ChestViewer')
        a.move(.5, 65, .5)
        creative(a, 44, CHEST, 1)
        creative(a, 9, STONE, 40)
        creative(a, 10, STONE, 21)
        creative(b, 18, SIGN, 16)
        a.send(54, struct.pack('>h', 8))
        place(a, LEFT, 1)
        changed(a, LEFT, SINGLE)
        assert a.until(5) == var(1)
        single = Menu(a, block(*LEFT), 'Chest', 2)
        single.click(27, mode=1)
        assert single.stacks[0] == (STONE, 40)
        single.close()
        old = Menu(b, block(*LEFT), 'Chest', 3)
        place(a, RIGHT, 4)
        changed(a, RIGHT, EAST_HALF)
        changed(a, LEFT, WEST_HALF)
        assert a.until(5) == var(4)
        old.close(forced=True)

        x = large(a, LEFT, 5)
        y = large(b, RIGHT, 6)
        assert x.stacks[:54] == y.stacks[:54]
        assert x.stacks[27] == (STONE, 40) and x.stacks[0] == (0, 0)
        x.click(55, button=1)
        x.click(26)
        y.update()
        assert x.stacks[26] == y.stacks[26] == (STONE, 11)
        y.click(27, button=1)
        stale = y.state
        assert y.quantity == 20
        x.click(27, button=1)
        x.click(26, button=1)
        y.update()
        assert not y.quantity and y.stacks[27] == (STONE, 39)
        y.click(81, state=stale)
        assert not y.quantity and y.stacks[81] == (STONE, 1)
        x.click(27)
        x.click(89, changes=[(89, 0)], held=CHEST)
        x.click(53, changes=[(53, CHEST)])
        y.update()
        assert y.stacks[53] == (CHEST, 1)
        y.click(63, mode=2, button=7)
        y.click(0, mode=2, button=7)
        x.update()
        assert x.stacks[0] == (SIGN, 16) and x.stacks[26] == (STONE, 12)
        x.close()
        y.close()
        assert b.until(8) == block(*RIGHT) + b'\1\0' + var(245)
        assert b.until(8) == block(*LEFT) + b'\1\0' + var(245)


def split(address):
    with closing(Client(address)) as a, closing(Client(address)) as b:
        loaded = a.join('ChestReader')
        b.join('ChestBreaker')
        assert block_state(loaded[-1, 0], *LEFT) == WEST_HALF
        assert block_state(loaded[0, 0], *RIGHT) == EAST_HALF
        x = large(a, RIGHT, 7)
        y = large(b, LEFT, 8)
        assert x.stacks[:54] == y.stacks[:54]
        assert x.stacks[0] == (SIGN, 16) and x.stacks[26] == (STONE, 12)
        assert x.stacks[27] == (STONE, 39) and x.stacks[53] == (CHEST, 1)
        x.click(27)
        b.send(41, var(0) + block(*RIGHT) + var(1) + var(9))
        y.close(forced=True)
        x.close(forced=True)
        for c in (a, b):
            changed(c, RIGHT, 0)
            changed(c, LEFT, SINGLE)
        assert b.until(5) == var(9)
        survivor = Menu(a, block(*LEFT), 'Chest', 10)
        assert survivor.stacks[0] == (STONE, 39) and survivor.stacks[26] == (CHEST, 1)
        survivor.close()

        # Re-pair with a fresh side. Breaking the old side must now
        # preserve the positive column and only its newly inserted items.
        command(a, 'setblock 0 65 2 chest')
        changed(a, RIGHT, EAST_HALF)
        changed(a, LEFT, WEST_HALF)
        fresh = large(a, RIGHT, 11)
        assert not any(fresh.slots[:27]) and fresh.stacks[27] == (STONE, 39)
        fresh.click(7, mode=2, button=0)
        assert fresh.stacks[7] == (STONE, 1)
        command(a, 'setblock -1 65 2 air')
        fresh.close(forced=True)
        changed(a, LEFT, 0)
        changed(a, RIGHT, SINGLE)


def run(trace=None, host=None):
    with hardware(host) if host else TemporaryDirectory(dir=ROOT / 'build') as work:
        start = work if host else lambda: server(work, 1, 'chests.bcw')
        with start() as address:
            build(address, trace)
        if not host:
            root = Path(work) / 'chests.bcw.d'
            for x in (-1, 0):
                assert (root / f'c.{x}.0.bce').read_bytes().startswith(b'BCE3')
        with start() as address:
            split(address)
        if not host:
            assert not (root / 'c.-1.0.bce').exists()
        with start() as address, closing(Client(address)) as c:
            loaded = c.join('FinalReader')
            assert block_state(loaded[-1, 0], *LEFT) == 0
            assert block_state(loaded[0, 0], *RIGHT) == SINGLE
            one = Menu(c, block(*RIGHT), 'Chest', 12)
            assert one.stacks[7] == (STONE, 1) and sum(one.slots[:27]) == STONE
            one.close()
    print('PASS 54-slot chests, two viewers, stale clicks, signed boundary, two restarts and both splits')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--trace', type=Path)
    parser.add_argument('--arm-host')
    args = parser.parse_args()
    if args.trace:
        with args.trace.open('w') as output:
            run(output, args.arm_host)
    else:
        run(host=args.arm_host)
