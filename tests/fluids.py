#!/usr/bin/env python3
"""Exercise a small cross-column channel on disposable loopback servers."""
from contextlib import closing
from pathlib import Path
from time import monotonic
from tempfile import TemporaryDirectory

from local import ROOT, server
from protocol import Client, block, unvar, var
from travel import block_state, command, edit
from verify_migration import read_edits


TOP = (-1, 67, 2)
MIDDLE = (-1, 66, 2)
FALL = (-1, 65, 2)
NEXT = (0, 65, 2)
END = (1, 65, 2)
WALLS = [(-2, 65, 2), (2, 65, 2)] + [(x, 65, z) for x in (-1, 0, 1) for z in (1, 3)]
# Cap the four source sides. The separate reference test exercises an
# exposed source and its additional falling streams.
RIM = [(-1, 67, 1), (-1, 67, 3), (-2, 67, 2), (0, 67, 2)]
WATER, LAVA, OBSIDIAN = 89, 105, 4925


def updates(client, pairs):
    for point, state in pairs:
        packet = client.until(9)
        assert packet == block(*point) + var(state), (point, state, packet.hex())


def drain(client, points, base):
    pending = {block(*point) for point in points}
    end = monotonic() + 20
    while pending:
        assert monotonic() < end, pending
        packet = client.until(9)
        state, tail = unvar(packet[8:])
        assert not tail and packet[:8] in pending, (packet[:8], state, pending)
        if state == 0:
            pending.remove(packet[:8])
        else:
            assert base < state < base + 16


def pour(client, point, name):
    x, y, z = point
    command(client, f'setblock {x} {y} {z} {name}')


def run():
    channel = [(TOP, WATER), (MIDDLE, WATER + 8), (FALL, WATER + 8),
               (NEXT, WATER + 1), (END, WATER + 2)]
    with TemporaryDirectory(dir=ROOT / 'build') as folder:
        with server(folder, 1, 'fluids.bcw') as address, closing(Client(address)) as writer:
            original = writer.join('Pour')
            for seq, wall in enumerate(WALLS, 1):
                assert edit(writer, True, seq, wall) == var(1)
            for point in RIM:
                pour(writer, point, 'stone')
                updates(writer, [(point, 1)])
            with closing(Client(address)) as observer:
                observer.join('Watch')
                pour(writer, TOP, 'water')
                updates(writer, channel)
                updates(observer, channel)

        with server(folder, 1, 'fluids.bcw') as address, closing(Client(address)) as reader:
            columns = reader.join('Drain')
            for (x, y, z), state in channel:
                key = x // 16, z // 16
                assert block_state(original[key], x, y, z) == 0
                assert block_state(columns[key], x, y, z) == state
            # Water touches an edited lava source. Only that cell changes.
            pour(reader, END, 'lava')
            updates(reader, [(END, LAVA), (END, OBSIDIAN)])
            assert edit(reader, False, 10, TOP) == var(0)
            drain(reader, [MIDDLE, FALL, NEXT], WATER)
            assert edit(reader, False, 11, END) == var(0)
            pour(reader, TOP, 'lava')
            updates(reader, [(TOP, LAVA), (MIDDLE, LAVA + 8), (FALL, LAVA + 8),
                             (NEXT, LAVA + 2), (END, LAVA + 4)])
            assert edit(reader, False, 12, TOP) == var(0)
            drain(reader, [point for point, _ in channel[1:]], LAVA)
            for point in RIM:
                pour(reader, point, 'air')
                updates(reader, [(point, 0)])
            for seq, wall in enumerate(WALLS, 13):
                assert edit(reader, False, seq, wall) == var(0)

        saved = Path(folder) / 'fluids.bcw.d'
        assert not read_edits(saved, -1, 0) and not read_edits(saved, 0, 0)
        print('PASS two viewers, falling and spreading water and lava, reaction, restart and complete drainage')


if __name__ == '__main__':
    run()
