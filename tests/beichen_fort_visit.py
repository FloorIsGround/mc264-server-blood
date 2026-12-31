#!/usr/bin/env python3
"""Use the preview fortress shortcut without an operator profile and check the landing."""
from argparse import ArgumentParser
from contextlib import closing
from math import floor
import json
import struct

from anvil import _state
from beichen import REPORT, candidate
from beichen_dimensions import HOME, NETHER, decode
from beichen_fort_loot import CONTROL, Guest
from beichen_reference import read_capture
from protocol import string, unvar, window
from reference import digest


class Tourist(Guest):
    angles = None

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play' and kind == 74:
            _, body = unvar(data)
            self.angles = struct.unpack('>ff', body[48:56])
        return kind, data


def run(host):
    binary = digest(REPORT.parent/'bam-arm64')
    stats = {}
    fixture = read_capture(CONTROL)
    root, branch = fixture['roots'][-5, -9][:2]
    # Facing is derived independently from the next bridge in the
    # closed Java world. This crossing runs north into solid terrain.
    assert branch['box'][5] + 1 == root['box'][2]
    x, y, z, right, _, back = root['box']
    dest = ((x + right) / 2 + .5, y + 5., (z + back) / 2 + .5)
    center = (floor(dest[0])//16, floor(dest[2])//16)
    with (candidate(host, 'vanilla', 4, 4, full=True, metrics=stats, workshop=True, simulation=3) as endpoint,
          (REPORT / 'fortress-visit.txt').open('w') as out, closing(Tourist(endpoint, out)) as c):
        c.login()
        c.phase('ordinary player')
        assert c.world == HOME and string('fortress') in c.initial[17]
        c.settings(4)
        c.phase('expand')
        c.issue('fortress')
        c.await_result(lambda: c.world == NETHER and not c.waiting_loaded and c.pos and c.center == center
                       and c.batch is None and c.loaded.keys() == window(center, 4), 'fortress landing', 30)
        assert c.pos == dest, (c.pos, dest)
        yaw, pitch = c.angles
        assert yaw % 360 == 180 and pitch == 0, ('facing away from the outgoing bridge', c.angles)
        c.entities()
        blocks = decode(c.loaded[center], c.tables['minecraft:worldgen/biome'], 16)[0]
        below = (int(dest[1])-1) * 256 + 16*(floor(dest[2])%16) + (floor(dest[0])%16)
        assert blocks[below] == _state('minecraft:nether_bricks')
        assert blocks[below+256] == blocks[below+512] == _state('minecraft:air')
        print('Bridge landing', c.pos, len(c.loaded), 'columns')
        c.issue('fortress')
        c.await_result(lambda: any(b'creative Overworld' in m for m in c.feedback), 'dimension guard', 8)
        c.preview_home()
        assert c.respawns == [NETHER, HOME] and len(c.loaded) == len(window(c.center, 4))
    assert binary == digest(REPORT.parent/'bam-arm64')
    (REPORT / 'fortress-visit.json').write_text(json.dumps(
        dict(binary=binary, landing=dest, center=center, yaw=yaw, pitch=pitch, metrics=stats), indent=2)+'\n')
    print('PASS non-operator fortress visit, Nether brick floor, spawner, chests and return')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    args = parser.parse_args()
    if not __debug__ or not args.host or args.host.startswith('-'):
        parser.error('Use assertions and the ARM host')
    run(args.host)
