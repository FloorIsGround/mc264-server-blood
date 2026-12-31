#!/usr/bin/env python3
"""Verify timed circuit updates on a fresh disposable loopback server."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path

from blocks import place
from power import assert_chunk, updates
from protocol import Client, var
from travel import command, edit, shift

CONTROL = (-2, 65, 2)
REPEATER = (-1, 65, 2)
LAMP = (0, 65, 2)
MOUNT = (-3, 65, 2)
LEVER = (-3, 65, 1)


def check_pulses(address, trace=None):
    with closing(Client(address)) as status:
        assert status.status() == 0, 'Use a fresh disposable server.'
    with closing(Client(address, trace)) as a, closing(Client(address)) as b:
        original = a.join('PulseBuilder')
        b.join('PulseObserver')
        shift(a, -.5, .5, 2)
        a.move(-.5, 65, .5)
        for pos in (CONTROL, REPEATER, LAMP, MOUNT, LEVER):
            assert_chunk(original, pos, 0)

        def both(expected):
            updates(a, expected)
            updates(b, expected)

        def set_at(pos, name, raw):
            x, y, z = pos
            command(a, f'setblock {x} {y} {z} {name}')
            both({pos: raw})

        def click(seq, pos, raw):
            place(a, seq, pos, 1, pos, raw)
            updates(b, {pos: raw})

        def remove(seq, pos):
            assert edit(a, False, seq, pos) == var(0)
            updates(b, {pos: 0})

        # Delay 1 to 2 via the ordinary interaction packet.
        set_at(REPEATER, 'repeater[facing=west]', 9128)
        click(1, REPEATER, 9144)
        set_at(LAMP, 'redstone_lamp', 11627)
        set_at(CONTROL, 'stone_pressure_plate', 8464)
        a.move(-1.5, 65, 2.5)
        both({CONTROL: 8463})
        both({REPEATER: 9143, LAMP: 11626})
        a.move(-.5, 65, .5)
        both({CONTROL: 8464})
        both({REPEATER: 9144})
        both({LAMP: 11627})
        remove(2, CONTROL)

        # Invert a lever at the mount and check the restored output on
        # both sides of the chunk boundary.
        set_at(MOUNT, 'stone', 1)
        set_at(LEVER, 'lever[face=floor,facing=south]', 8442)
        set_at(CONTROL, 'redstone_wall_torch[facing=east]', 8563)
        both({REPEATER: 9143, LAMP: 11626})
        click(3, LEVER, 8441)
        both({CONTROL: 8564})
        both({REPEATER: 9144})
        both({LAMP: 11627})
        click(4, LEVER, 8442)
        both({CONTROL: 8563})
        both({REPEATER: 9143, LAMP: 11626})
        remove(5, CONTROL)
        both({REPEATER: 9144})
        both({LAMP: 11627})
        for seq, pos in enumerate((MOUNT, LEVER, LAMP, REPEATER), 6):
            remove(seq, pos)
        print('PASS two-player pressure plate, delay interaction, inverted wall torch, '
              'ordered repeater and cross-chunk lamp updates')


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
            check_pulses((args.host, args.port), output)
    else:
        check_pulses((args.host, args.port))
