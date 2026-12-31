#!/usr/bin/env python3
"""Black-box streaming and edit tests. Use only on a disposable server."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
import re
import struct
import time

from protocol import Client, block, read_var, string, var, window


def block_state(chunk, x, y, z, *, min_y=-64):
    """Read one cell from a decoded protocol 779 column, independently of Blood."""
    src = BytesIO(chunk[8:])
    for _ in range(read_var(src.read)):
        read_var(src.read)
        src.read(8 * read_var(src.read))
    section_bytes = read_var(src.read)
    sections = BytesIO(src.read(section_bytes))
    index = (y & 15) * 256 + (z & 15) * 16 + (x & 15)
    for level in range(24):
        assert len(sections.read(4)) == 4
        for biome in (False, True):
            bits, = sections.read(1)
            match = level == (y - min_y) // 16 and not biome
            if not bits:
                value = read_var(sections.read)
                if match:
                    return value
                continue
            direct = bits > 8
            palette = [] if direct else [read_var(sections.read) for _ in range(read_var(sections.read))]
            per = 64 // bits
            longs = sections.read(8 * ((4096 + per - 1) // per))
            if match:
                word, = struct.unpack_from('>Q', longs, 8 * (index // per))
                value = (word >> (bits * (index % per))) & ((1 << bits) - 1)
                return value if direct else palette[value]
    raise ValueError((x, y, z))


def command(client, text):
    pause = getattr(client, 'last_command', 0) + .48 - time.monotonic()
    if pause > 0:
        time.sleep(pause)
    client.send(7, string(text))
    client.last_command = time.monotonic()


def counts(client):
    command(client, 'chunks')
    lines = []
    for _ in range(1500):
        kind, _ = client.pump()
        if kind == 125:
            msg = client.chat[-1]
            if msg.startswith('Center '):
                lines = [msg]
            if msg.startswith('Server resident ') and lines:
                lines.append(msg)
                return {k: int(v) for k, v in re.findall(r'(\w+) (\d+)', ' '.join(lines))}
    raise AssertionError('missing chunk accounting response')


def settled(client, size):
    end = time.monotonic() + 12
    while True:
        info = counts(client)
        if info['resident'] == size and info['dirty'] == info['jobs'] == info['waiting'] == 0:
            return info
        assert time.monotonic() < end, info


def shift(client, x, z, radius):
    old = set(client.loaded)
    before = len(client.received), len(client.forgotten)
    client.move(x, 160, z)
    center = int(x // 16), int(z // 16)
    target = window(center, radius)
    result = client.await_window(center, radius)
    loaded = client.received[before[0]:]
    forgotten = client.forgotten[before[1]:]
    assert len(loaded) == len(target - old) and set(loaded) == target - old
    assert len(forgotten) == len(old - target) and set(forgotten) == old - target
    if center not in old:
        assert loaded[0] == center
    return result


def travel(client, text, center, radius):
    tn = len(client.teleports)
    command(client, text)
    for _ in range(1500):
        client.pump()
        if len(client.teleports) > tn:
            break
    assert len(client.teleports) == tn + 1
    return client.await_window(center, radius)


def edit(client, place, seq, coords=(-1, 65, 3)):
    x, y, z = coords
    if place:
        client.send(66, b'\0' + block(x, y-1, z) + b'\1' +
                    struct.pack('>fffBB', .5, 1, .5, 0, 0) + var(seq))
    else:
        client.send(41, b'\0' + block(*coords) + b'\1' + var(seq))
    value = client.until(9)
    assert value[:8] == block(*coords)
    assert client.until(5) == var(seq)
    return value[8:]


def check_travel(address, trace=None):
    with closing(Client(address, trace)) as a:
        original = a.join('TestRover')
        for x, z in ((16, 0), (15.999, 0), (-.01, -16.0), (-16, -16.01), (-16.01, -32.5)):
            shift(a, x, z, 2)
        a.settings(4)
        a.await_window((-2, -3), 4)
        assert len(a.loaded) == 117
        a.settings(2)
        a.await_window((-2, -3), 2)
        assert a.limit >= 4 and 98 not in a.packets
        shift(a, 968.5, -283.5, 2)
        # Each client owns a distinct view. The second one keeps the
        # original area loaded while the first one is hundreds of blocks away.
        with closing(Client(address)) as b:
            assert b.join('TestBuilder') == original
            assert settled(a, 98)['visible'] == 49
            assert edit(b, True, 21) == var(1)
            b.close()
        after = settled(a, 50)
        assert after['evicted'] >= 49
        assert after['unloaded'] == len(a.forgotten)
        restored = travel(a, 'spawn', (0, 0), 2)
        assert block_state(restored[(-1, 0)], -1, 65, 3) == 1
        assert sum(original[k] != restored[k] for k in original) == 1
        assert edit(a, False, 22) == var(0)
        away = travel(a, 'tp -321 288', (-21, 18), 2)
        assert a.pos[0] == -320.5 and a.pos[2] == 288.5 and -63 <= a.pos[1] <= 320
        assert len(away) == 49
        settled(a, 50)
        assert travel(a, 'spawn', (0, 0), 2) == original
        # Seed 34 has solid stone above Y=79 and rock at negative Y here.
        high = travel(a, 'tp 5 120 135', (0, 8), 2)
        for y in (119, -42):
            point = (7, y, 135)
            state = block_state(high[0, 8], *point)
            assert state and block_state(high[0, 8], 7, y-1, 135)
            a.move(5.5, y, 135.5)
            a.send(36, block(*point) + bytes(1))
            assert a.until(111)[0] == 0
            assert edit(a, False, 100 + y, point) == var(0)
            travel(a, 'spawn', (0, 0), 2)
            settled(a, 49)
            back = travel(a, f'tp 5 {y} 135', (0, 8), 2)
            assert block_state(back[0, 8], *point) == 0
            assert edit(a, True, 400 + y, point) == var(state)
        travel(a, 'spawn', (0, 0), 2)
        settled(a, 49)
        assert travel(a, 'tp 5 120 135', (0, 8), 2) == high
        print('PASS signed boundaries, radius changes, remote edits, eviction, '
              'revisit, high/negative Y, restoration, surface teleports and two independent views')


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
            check_travel((args.host, args.port), output)
    else:
        check_travel((args.host, args.port))
