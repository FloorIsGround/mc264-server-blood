#!/usr/bin/env python3
"""Check irrigation, planting, stage updates and reload on a fresh loopback world."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import struct
import time

from blocks import place
from protocol import Client, block, var
from travel import block_state, command, edit, settled, shift, travel

SOIL = (-1, 64, 2)
WATER = (0, 64, 2)
WHEAT = (-1, 65, 2)


def expect(client, pos, state):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        kind, payload = client.pump()
        if kind != 9:
            continue
        assert payload == block(*pos) + var(state), (pos, state, payload.hex())
        return
    raise AssertionError(('missing growth update', pos, state))


def check_farming(address, trace=None):
    with closing(Client(address)) as status:
        assert status.status() == 0, 'Use an empty disposable server.'
    with closing(Client(address, trace)) as player:
        original = player.join('TestGardener')
        player.move(.5, 65, .5)
        assert block_state(original[-1, 0], *WHEAT) == 0
        restore = {1: 'stone', 9: 'grass_block', 10: 'dirt'}
        ground = block_state(original[-1, 0], *SOIL)
        channel = block_state(original[0, 0], *WATER)
        assert ground in restore and channel in restore, (ground, channel)
        with closing(Client(address)) as observer:
            observer.join('TestFarmVisitor')

            def both(where, value):
                expect(player, where, value)
                expect(observer, where, value)

            # Use a contained water source, even on a single-layer map.
            command(player, 'setblock 0 64 2 oak_slab[type=bottom,waterlogged=true]')
            both(WATER, 16004)
            command(player, 'setblock -1 64 2 farmland')
            both(SOIL, 6875)
            both(SOIL, 6882)
            player.send(57, struct.pack('>h', 36) + var(1) + var(1088) + bytes(2))
            place(player, 1, SOIL, 1, WHEAT, 6867)
            expect(observer, WHEAT, 6867)
            both(WHEAT, 6868)
            command(player, 'setblock -1 65 2 wheat[age=6]')
            both(WHEAT, 6873)

        shift(player, 968.5, -283.5, 2)
        settled(player, 50)
        returned = travel(player, 'spawn', (0, 0), 2)
        assert block_state(returned[-1, 0], *WHEAT) == 6873
        assert block_state(returned[-1, 0], *SOIL) == 6882
        expect(player, WHEAT, 6874)
        assert edit(player, False, 2, WHEAT) == var(0)
        command(player, f'setblock -1 64 2 {restore[ground]}')
        expect(player, SOIL, ground)
        command(player, f'setblock 0 64 2 {restore[channel]}')
        expect(player, WATER, channel)
        print('PASS cross-column irrigation, creative wheat planting, two observers, '
              'reload, maturation and cleanup')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host', choices=['127.0.0.1', 'localhost'])
    parser.add_argument('port', type=int)
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args()
    if args.port == 25565:
        parser.error('Select a disposable test port.')
    if args.trace:
        with args.trace.open('w') as output:
            check_farming((args.host, args.port), output)
    else:
        check_farming((args.host, args.port))
