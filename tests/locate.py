#!/usr/bin/env python3
"""Surface search and travel must agree with the sent biome palettes."""
from contextlib import closing
from math import floor
import re
from tempfile import TemporaryDirectory

from local import ROOT, server
from protocol import Client
from terrain_report import column
from travel import command, travel


def reply(c, text, start):
    command(c, text)
    for _ in range(200):
        kind, _ = c.pump()
        if kind == 125 and c.chat[-1].startswith(start):
            return c.chat[-1]
    raise AssertionError(c.chat[-5:])


def check_location(c, target):
    x, y, z = map(floor, c.pos)
    assert reply(c, 'biome', 'Biome ') == f'Biome {target} at {x} {y} {z}.'
    names = re.findall('"([a-z_]+)"', (ROOT / 'server/registry.blood').read_text().split('] = [', 1)[1].split(']', 1)[0])
    assert len(names) == 68
    wire = column(c.loaded[x // 16, z // 16], names)
    i = (y + 64) * 256 + (z & 15) * 16 + (x & 15)
    assert wire['biomes'][i] == target, (target, wire['biomes'][i], c.pos)
    return x, z


def check_locate(address, trace=None):
    with closing(Client(address, trace)) as c:
        c.join('Traveler')
        assert check_location(c, 'plains') == (0, 0)
        old = c.loaded.copy()
        msg = reply(c, 'locate biome minecraft:river', 'Found ')
        m = re.fullmatch(r'Found river at (-?\d+) (-?\d+)\. Use /tp \1 \2\.', msg)
        assert m, msg
        x, z = map(int, m.groups())
        assert c.loaded == old and c.pos == (.5, 65., .5)
        travel(c, f'tp {x} {z}', (x // 16, z // 16), 2)
        assert check_location(c, 'river') == (x, z)
        n = len(c.teleports)
        command(c, 'wild frozen_peaks')
        for _ in range(400):
            c.pump()
            if len(c.teleports) > n:
                break
        assert len(c.teleports) == n + 1, c.chat[-3:]
        c.await_window((floor(c.pos[0] / 16), floor(c.pos[2] / 16)), 2)
        peaks = check_location(c, 'frozen_peaks')
        assert reply(c, 'locate biome unknown', 'Use /locate')
        travel(c, 'spawn', (0, 0), 2)
        assert check_location(c, 'plains') == (0, 0)
        print(f'PASS seed 34 biome search, river {(x, z)}, peak {peaks}, actual wire palettes and return')


if __name__ == '__main__':
    with TemporaryDirectory(dir=ROOT / 'build') as workspace, server(workspace, 2) as addr:
        with (ROOT / 'build/biomes-trace.txt').open('w') as trace:
            check_locate(addr, trace)
