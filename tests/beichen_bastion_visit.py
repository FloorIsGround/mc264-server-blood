#!/usr/bin/env python3
"""Check worker-assisted bastion travel from a non-operator's actual play session."""
from argparse import ArgumentParser
from contextlib import closing
from math import floor
import json

from beichen import REPORT, candidate
from beichen_bastion_loot import Visitor as ChestVisitor
from beichen_dimensions import HOME, NETHER, decode
from beichen_features import key, wire_records
from beichen_fort_visit import Tourist
from beichen_reference import read_capture
from protocol import string, unvar, window
from reference import digest


class Guest(Tourist):
    def __init__(self, addr, trace):
        super().__init__(addr, trace)
        self.closes = []
        self.seconds = 0

    def recv(self):
        kind, body = super().recv()
        if self.state == 'play':
            if kind == 18:
                self.closes.append(unvar(body)[0])
            if kind == 116:
                self.seconds += 1
        return kind, body

    def hold_menu(self, menu):
        # A valid opening packet can still be followed by a premature
        # server-side close on the next game tick.
        end = self.seconds + 2
        self.await_result(lambda: self.seconds >= end, 'keep Nether menu open', 8)
        assert menu not in self.closes, ('Premature container close', menu, self.closes)


def inspect_landing(c):
    java = read_capture('area-housing')
    x, y, z = map(floor, c.pos)
    yaw, pitch = c.angles
    assert c.pos == (x + .5, float(y), z + .5) and pitch == 14
    assert yaw % 90 == 0 and c.center == (x//16, z//16)
    dx, dz = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}[yaw % 360]
    records = wire_records(c.loaded[c.center])
    blocks = decode(c.loaded[c.center], c.tables['minecraft:worldgen/biome'], 16)[0]
    reference = decode(java['packets'][c.center], java['names'], 16)[0]
    assert c.center == key((x, y, z))
    below = ((y-1) << 8) + (z % 16)*16 + x % 16
    assert reference[below] == blocks[below] != 0
    for step in range(6):
        p = x + dx*step, y, z + dz*step
        assert key(p) == c.center
        slot = (y << 8) + p[2] % 16 * 16 + p[0] % 16
        if p in records:
            kind, tag = records[p]
            assert step > 0 and kind == 1
            assert 'Items' not in tag and 'LootTableSeed' not in tag
            assert java['markers'][p][1].startswith('minecraft:chests/bastion_')
            assert reference[slot] == blocks[slot]
            return p
        assert blocks[slot] == blocks[slot+256] == 0, ('obstruction', p)
    raise AssertionError(('No reference chest in line of sight', c.pos, c.angles))


def run(host):
    binary = digest(REPORT.parent/'bam-arm64')
    metrics = {}
    with (candidate(host, 'vanilla', 4, 4, full=True, metrics=metrics, workshop=True, simulation=3,
                    workers=4, share_terrain=3, worker_sky=True) as addr,
          (REPORT/'bastion-visit.txt').open('w') as out, closing(Guest(addr, out)) as c):
        c.login()
        c.phase('ordinary player')
        assert c.world == HOME and string('bastion') in c.initial[17]
        c.settings(4)
        c.phase('expanded')
        c.issue('bastion')
        c.await_result(lambda: any(b'Looking for a safe landing' in msg for msg in c.feedback), 'request acknowledged', 8)
        c.await_result(lambda: c.world == NETHER and not c.waiting_loaded and c.pos and c.center and
                       c.batch is None and c.loaded.keys() == window(c.center, 4), 'bastion view', 35)
        chest = inspect_landing(c)
        menu = ChestVisitor.examine(c, chest, 57, c.hold_menu)
        assert menu['slots'] == 54
        assert ChestVisitor.examine(c, chest, 58) == menu
        print('Double chest remained open through two time updates and reopened', flush=True)
        position, angles = c.pos, c.angles
        print('Bastion landing', position, angles, 'chest', chest, len(c.loaded), 'columns', flush=True)
        c.issue('bastion')
        c.await_result(lambda: any(b'creative Overworld' in m for m in c.feedback), 'dimension check', 8)
        c.preview_home()
        assert c.respawns == [NETHER, HOME] and len(c.loaded) == len(window(c.center, 4))
    assert binary == digest(REPORT.parent/'bam-arm64')
    data = dict(binary=binary, position=position, angles=angles, chest=chest, menu=menu, metrics=metrics)
    (REPORT/'bastion-visit.json').write_text(json.dumps(data, indent=2)+'\n')
    print('PASS non-operator search, actual saved structure, two blocks of headroom and safe return')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    args = parser.parse_args()
    if not __debug__ or not args.host or args.host.startswith('-'):
        parser.error('Enable assertions and specify a valid SSH host')
    run(args.host)
