#!/usr/bin/env python3
"""Test block placement over TCP on a disposable, unoccupied Blood & Metal world."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import struct

from protocol import Client, block, var
from travel import block_state, edit, settled, shift, travel


def place(client, seq, support, face, target, expected):
    local = (1 if face == 5 else 0 if face == 4 else .5,
             1 if face == 1 else .5, .5)
    client.send(66, b'\0' + block(*support) + bytes([face]) +
                struct.pack('>fffBB', *local, 0, 0) + var(seq))
    result = client.until(9)
    assert result == block(*target) + var(expected), (target, expected, result.hex())
    assert client.until(5) == var(seq)


def check_blocks(address, trace=None):
    with closing(Client(address)) as status:
        assert status.status() == 0, 'Use an empty disposable server.'
    with closing(Client(address, trace)) as client:
        original = client.join('TestBlockStates')
        client.move(.5, 65, .5)  # deterministic zero yaw
        client.send(54, struct.pack('>h', 1))
        # Protocol 779 item IDs and wire states checked against the Java registry.
        # A wall torch is picked and then placed upright, without a new item.
        examples = [
            ((2, 65, 2), 1657, 1, 34973),   # copper bulb, unsigned 16-bit state
            ((3, 65, 2), 407, 5, 4930),      # east-facing wall torch
            ((3, 65, 3), None, 1, 4926),     # standing torch from the picked stack
            ((1, 65, 2), 576, 4, 13505),     # quartz pillar, X axis
            ((-1, 65, 2), 353, 1, 16005),    # dry bottom oak slab
            ((-2, 65, 3), 862, 1, 8442),     # south-facing lever on the floor
        ]
        for pos, _, _, _ in examples:
            x, y, z = pos
            assert block_state(original[x // 16, z // 16], x, y, z) == 0, pos
            assert block_state(original[x // 16, z // 16], x, y - 1, z) != 0, pos
        placed = {}
        for seq, (target, item, face, expected) in enumerate(examples, 1):
            x, y, z = target
            if item is not None:
                client.send(57, struct.pack('>h', 37) + var(1) + var(item) + bytes(2))
            support = (x, y - 1, z) if face == 1 else (2, 65, 2)
            place(client, seq, support, face, target, expected)
            client.send(36, block(*target) + b'\0')
            assert client.until(111) == b'\1\1' + var(item or 407) + bytes(2)
            placed[target] = expected
        lever = (-2, 65, 3)
        place(client, 7, lever, 1, lever, 8441)
        placed[lever] = 8441
        shift(client, 968.5, -283.5, 2)
        settled(client, 50)
        restored = travel(client, 'spawn', (0, 0), 2)
        for pos, expected in placed.items():
            x, _, z = pos
            value = block_state(restored[x // 16, z // 16], *pos)
            assert value == expected, (pos, value, expected)
        for seq, pos in enumerate(reversed(placed), 10):
            assert edit(client, False, seq, pos) == var(0)
        shift(client, 968.5, -283.5, 2)
        settled(client, 50)
        assert travel(client, 'spawn', (0, 0), 2) == original
        print('PASS creative slots, placed state IDs, wall and standing picks, orientation, '
              'lever interaction, chunk reload and restoration')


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
            check_blocks((args.host, args.port), output)
    else:
        check_blocks((args.host, args.port))
