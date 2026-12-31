#!/usr/bin/env python3
"""Test edit-triggered block support over TCP on an empty disposable world."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import struct

from blocks import place
from protocol import Client, block, var
from travel import block_state, command, edit, settled, shift, travel


def change(client, pos, state):
    packet = client.until(9)
    assert packet == block(*pos) + var(state), (pos, state, packet.hex())


def setblock(client, pos, name, state):
    x, y, z = pos
    command(client, f'setblock {x} {y} {z} {name}')
    change(client, pos, state)


def check_support(address, trace=None):
    with closing(Client(address)) as status:
        assert status.status() == 0, 'Use a disposable world without other players.'
    with closing(Client(address, trace)) as client:
        original = client.join('TestSupport')
        client.move(.5, 65, .5)
        for y in range(65, 70):
            assert block_state(original[0, 0], 2, y, 2) == 0
        assert block_state(original[0, 0], 3, 65, 2) == 0
        assert block_state(original[0, 0], 2, 64, 2) != 0
        base = (2, 65, 2)
        wall = (3, 65, 2)
        setblock(client, base, 'stone', 1)
        client.send(57, struct.pack('>h', 36) + var(1) + var(407) + bytes(2))
        place(client, 1, base, 5, wall, 4930)  # Wall torch facing east.
        assert edit(client, False, 2, base) == var(0)
        change(client, wall, 0)

        # The top of a bottom slab cannot hold a floor torch. An invalid
        # placement receives the authoritative empty state and an ack.
        setblock(client, base, 'oak_slab[type=bottom]', 16005)
        place(client, 3, base, 1, (2, 66, 2), 0)
        assert edit(client, False, 4, base) == var(0)

        setblock(client, (2, 68, 2), 'stone', 1)
        setblock(client, (2, 69, 2), 'sand', 121)
        assert edit(client, False, 5, (2, 68, 2)) == var(0)
        for y in range(69, 65, -1):
            change(client, (2, y, 2), 0)
            change(client, (2, y - 1, 2), 121)
        shift(client, 968.5, -283.5, 2)
        settled(client, 50)
        restored = travel(client, 'spawn', (0, 0), 2)
        assert block_state(restored[0, 0], *base) == 121
        for y in range(66, 70):
            assert block_state(restored[0, 0], 2, y, 2) == 0
        assert block_state(restored[0, 0], *wall) == 0
        assert edit(client, False, 6, base) == var(0)
        print('PASS attachment removal, rejected placement, four sand steps and reloaded landing')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('port', type=int)
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args()
    if args.port == 25565:
        parser.error('Select a disposable test port.')
    if args.trace:
        with args.trace.open('w') as output:
            check_support((args.host, args.port), output)
    else:
        check_support((args.host, args.port))
