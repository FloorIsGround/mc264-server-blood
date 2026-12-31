#!/usr/bin/env python3
"""Compare actual skeleton shots across visibility changes in disposable protocol 779 worlds."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
from time import monotonic
import json
import struct

from beichen import candidate, fixture
from beichen_data import FULL
from beichen_placements import Builder
from beichen_reference import write_test_operator
from protocol import read_var, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla


class Range(Builder):
    def __init__(self, endpoint, console):
        super().__init__(endpoint, None, console)
        entries = json.loads((FULL / 'data/registries.json').read_bytes())['minecraft:entity_type']['entries']
        self.types = {entries['minecraft:'+k]['protocol_id']: k for k in ['skeleton', 'arrow']}
        self.items = {row['name'].split(':')[-1]: row['id'] for row in
                      json.loads((FULL / 'data/items.json').read_bytes())['items']}
        self.shooters = set()
        self.arrows = []
        self.clocks = 0

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play':
            if kind == 116:
                self.clocks += 1
            elif kind == 1:
                src = BytesIO(data)
                eid = read_var(src.read)
                src.read(16)
                name = self.types.get(read_var(src.read))
                x,y,z = struct.unpack('>ddd',src.read(24))
                if name == 'skeleton' and y == 160. and z == .5:
                    self.shooters.add(eid)
                if name == 'arrow' and 159 < y < 164 and abs(z-.5) < 2:
                    self.arrows.append((round(x,2), round(y,2), round(z,2)))
            elif kind == 79:
                src = BytesIO(data)
                for _ in range(read_var(src.read)):
                    self.shooters.discard(read_var(src.read))
        return kind, data

    def wait(self, until, label):
        end = monotonic()+15
        while not until():
            self.observe()
            if monotonic()>end:
                raise RuntimeError((label, self.clocks, self.mode, len(self.shooters), len(self.arrows)))

    def equip(self, armor):
        for i in range(4):
            body = var(1) + var(self.items[armor[i]]) + bytes(2) if i<len(armor) else var(0)
            self.send(57,struct.pack('>h',5+i)+body)
        self.send(13)


CASES = [
    ('visible', 12, [], False, True),
    ('skeleton_skull', 12, ['skeleton_skull'], False, False),
    ('wrong_head', 12, ['zombie_head'], False, True),
    ('invisible', 8, [], True, False),
    ('two_pieces', 8, ['iron_helmet','iron_chestplate'], True, False),
    ('armored', 8, ['iron_helmet','iron_chestplate','iron_leggings','iron_boots'], True, True),
    ('near_skull', 6, ['skeleton_skull'], False, True),
]


def capture(address, console):
    rows = {}
    with closing(Range(address,console)) as c:
        c.login()
        c.phase('range')
        c.warp(0,160,0)
        for cmd in ['fill -2 159 -2 16 159 2 stone','gamerule minecraft:spawn_mobs false',
                    'time set midnight','weather clear','effect give '+PROBE+' resistance 300 4']:
            c.issue(cmd)
        c.phase('floor')
        for label,distance,armor,hidden,expected in CASES:
            c.switch(True)
            c.issue('difficulty peaceful')
            c.wait(lambda: not c.shooters,'remove old skeleton')
            c.issue('effect clear '+PROBE+' invisibility')
            if hidden:
                c.issue('effect give '+PROBE+' invisibility 60 0')
            c.equip(armor)
            # Both the player and the shooter stand in a shallow pen with an open eye line.
            for x0 in [0,distance]:
                for x,z in [(x0-1,0),(x0+1,0),(x0,-1),(x0,1)]:
                    c.issue(f'setblock {x} 160 {z} stone')
                c.issue(f'fill {x0-1} 162 -1 {x0+1} 162 1 stone')
            c.issue('difficulty normal')
            c.phase('ready '+label)
            c.switch(False)
            c.arrows.clear()
            c.issue(f'summon minecraft:skeleton {distance}.5 160 0.5 '
                    '{PersistenceRequired:1b,equipment:{mainhand:{id:"minecraft:bow",count:1}}}')
            c.wait(lambda: bool(c.shooters),'skeleton in range')
            assert len(c.shooters)==1
            start = c.clocks
            c.wait(lambda: c.arrows or c.clocks>=start+7,'arrow or time limit')
            rows[label] = dict(distance=distance,armor=armor,invisible=hidden,
                               fired=bool(c.arrows),elapsed_clocks=c.clocks-start,shots=c.arrows[:3])
            print(label,rows[label],flush=True)
    return rows


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--reference',action='store_true')
    mode.add_argument('--host')
    parser.add_argument('--exe',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    if not __debug__ or args.output.exists() or bool(args.exe)!=bool(args.host):
        parser.error('Use assertions, a new report and a candidate executable with --host')
    if args.reference:
        with vanilla(distance=2) as (address,console):
            rows = capture(address,console)
        binary = BUNDLE_DIGEST
    else:
        binary = digest(args.exe)
        ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=7',args.host]
        with fixture(ssh,full=True) as work:
            write_test_operator(ssh,work[0])
            with candidate(args.host,'flat',4,2,full=True,reuse=work,workers=4,guard=True,
                           executable=args.exe) as address:
                rows = capture(address,None)
        assert binary==digest(args.exe)
    with args.output.open('x') as out:
        json.dump(dict(binary=binary,reference=args.reference,rows=rows),out,indent=2)
        out.write('\n')
    if args.check:
        for key,_,_,_,expected in CASES:
            assert rows[key]['fired']==expected,(key,rows[key])


if __name__=='__main__':
    main()
