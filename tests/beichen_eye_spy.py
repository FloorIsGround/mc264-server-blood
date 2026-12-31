#!/usr/bin/env python3
"""Trigger Eye Spy by position on a synthetic account in a disposable world."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import json

import beichen_data
from beichen import REPORT, candidate, fixture
from beichen_dimension_route import Reader
from beichen_dimensions import HOME
from beichen_reference import write_test_operator
from protocol import string
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla


class Tracker(Reader):
    def __init__(self, endpoint):
        super().__init__(endpoint)
        self.progress_count = 0
        self.announcements = 0
        self.pulses = 0

    def recv(self):
        kind, body = super().recv()
        if self.state == 'play':
            if kind == 116:
                self.pulses += 1
            if kind == 134:
                # The advancement definition also contains the identifier.
                # Match only the progress section with a granted criterion.
                granted = (string('minecraft:story/follow_ender_eye') + b'\x01'
                           + string('in_stronghold') + b'\x01')
                self.progress_count += body.count(granted)
            if kind == 125 and b'advancements.story.follow_ender_eye.title' in body:
                self.announcements += 1
        return kind, body

    def at(self, name, xyz, console):
        x,y,z = xyz
        old = len(self.teleports)
        goal = x+.5, float(y), z+.5
        cmd = f'tp {PROBE} {goal[0]} {y} {goal[2]}'
        if console is None:
            self.issue(cmd)
        else:
            console(cmd)
        self.await_result(lambda: len(self.teleports)>old and self.pos==goal and
                          self.center==(x>>4,z>>4) and self.center in self.loaded, name, 75)
        # Allow two complete location checks after the owning column arrives.
        before = self.pulses
        self.await_result(lambda: self.pulses>=before+3, 'location events', 12)
        result = dict(name=name, point=xyz, progress=self.progress_count, announcements=self.announcements)
        print(result, flush=True)
        return result


def play(address, console):
    with closing(Tracker(address)) as c:
        c.travel('join', HOME)
        # Seed 34. The old 32-chunk approximation selected (6,17).
        # The accepted plan spans the portal room in (-9,-118).
        return [c.at(label, pos, console) for label, pos in [
            ('discarded grid', (104, 88, 280)),
            ('above portal', (-141, 100, -1875)),
            ('portal chamber', (-141, -15, -1875)),
            ('library', (-186, -13, -1855)),
        ]]


def check(args):
    if args.arm:
        host = args.arm
        if host.startswith('-'):
            raise ValueError('Invalid host')
        ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',host]
        stamp = digest(args.exe)
        beichen_data.FULL = args.runtime.resolve(strict=True)
        with fixture(ssh,full=True) as work:
            write_test_operator(ssh,work[0])
            with candidate(host,'vanilla',4,3,workers=4,full=True,reuse=work,simulation=3,
                           share_terrain=3,worker_sky=True,stage_regions=True,save_batch_frames=16,
                           terrain_lanes=8,batch_light=True,flight_lead=2,smooth_unload=True,
                           guard=True,arenas=8,workshop=True,executable=args.exe) as address:
                rows = play(address,None)
        assert digest(args.exe)==stamp
    else:
        stamp = BUNDLE_DIGEST
        with vanilla(seed=34,distance=3) as (address,console):
            rows = play(address,console)
    with args.output.open('x') as out:
        json.dump(dict(binary=stamp,states=rows),out,indent=2)
        out.write('\n')
    assert [r['progress'] for r in rows] == [0,0,1,1], rows


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--arm',help='Run against an isolated installed ARM64 release')
    parser.add_argument('--exe',type=Path,default=REPORT.parent/'bam-arm64')
    parser.add_argument('--runtime',type=Path,default=beichen_data.FULL)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    if not __debug__ or args.output.exists():
        parser.error('Enable assertions and choose a new output file')
    check(args)
