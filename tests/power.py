#!/usr/bin/env python3
"""Check a small creative circuit on a fresh, disposable loopback server."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import struct
import time

from blocks import place
from protocol import Client, block, unvar, var
from travel import block_state, command, edit

# The two dust cells straddle x = 0. Raw state numbers below use protocol 779.
CONTROL = (-2, 65, 2)
NEAR = (-1, 65, 2)
FAR = (0, 65, 2)
LAMP = (1, 65, 2)
BULB = (-2, 65, 3)
TRAP = (-2, 65, 1)


def updates(client, expected):
    pending = {block(*pos): state for pos, state in expected.items()}
    end = time.monotonic() + 4
    while pending:
        assert time.monotonic() < end, ('missing changes', pending)
        kind, payload = client.pump()
        if kind != 9:
            continue
        state, tail = unvar(payload[8:])
        assert not tail and pending.pop(payload[:8], None) == state, (payload.hex(), state, pending)


def assert_chunk(chunks, pos, state):
    x, _, z = pos
    value = block_state(chunks[x // 16, z // 16], *pos)
    assert value == state, (pos, value, state)


def check_power(address, trace=None):
    with closing(Client(address)) as status:
        assert status.status() == 0, 'Use a fresh disposable server.'
    with closing(Client(address, trace)) as player, closing(Client(address)) as spectator:
        original = player.join('TestPower')
        spectator.join('TestObserver')
        player.move(.5, 65, .5)
        for pos in (CONTROL, NEAR, FAR, BULB, TRAP, LAMP):
            assert_chunk(original, pos, 0)

        def both(expected):
            updates(player, expected)
            updates(spectator, expected)

        def creative(seq, item, pos, state):
            player.send(57, struct.pack('>h', 36) + var(1) + var(item) + bytes(2))
            x, y, z = pos
            place(player, seq, (x, y - 1, z), 1, pos, state)
            updates(spectator, {pos: state})

        creative(1, 862, CONTROL, 8442)
        creative(2, 847, NEAR, 6727)
        both({NEAR: 6294})
        creative(3, 847, FAR, 6727)
        both({FAR: 6294})
        creative(4, 877, LAMP, 11627)
        creative(5, 1657, BULB, 34973)
        command(player, 'setblock -2 65 1 iron_trapdoor')
        both({TRAP: 14842})

        place(player, 6, CONTROL, 1, CONTROL, 8441)
        updates(spectator, {CONTROL: 8441})
        high = {NEAR: 6429, FAR: 6420, TRAP: 14836, LAMP: 11626, BULB: 34970}
        both(high)
        with closing(Client(address)) as late:
            chunks = late.join('TestLate')
            for pos, value in high.items():
                assert_chunk(chunks, pos, value)
            assert_chunk(chunks, CONTROL, 8441)

        place(player, 7, CONTROL, 1, CONTROL, 8442)
        updates(spectator, {CONTROL: 8442})
        low = {NEAR: 6294, FAR: 6294, TRAP: 14842, LAMP: 11627, BULB: 34971}
        both(low)

        assert edit(player, False, 8, CONTROL) == var(0)
        updates(spectator, {CONTROL: 0})
        creative(9, 879, CONTROL, 8568)
        place(player, 10, CONTROL, 1, CONTROL, 8567)
        updates(spectator, {CONTROL: 8567})
        both({**high, BULB: 34972})
        both({**low, BULB: 34973, CONTROL: 8568})
        for seq, pos in enumerate((LAMP, FAR, NEAR, CONTROL, BULB, TRAP), 11):
            assert edit(player, False, seq, pos) == var(0)
            updates(spectator, {pos: 0})
        print('PASS two observers, cross-chunk dust levels, lamp, bulb edges, trapdoor, '
              'late join, button release and cleanup')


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
            check_power((args.host, args.port), output)
    else:
        check_power((args.host, args.port))
