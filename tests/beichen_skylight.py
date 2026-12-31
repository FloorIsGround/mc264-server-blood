#!/usr/bin/env python3
"""Replay protocol 779 skylight through the supplied Java light engine.

The binary fixture contains occupancy masks, surface heights and light
layers only. It carries no profiles, terrain palette or player actions.
"""
from argparse import ArgumentParser
from array import array
from collections import Counter
from contextlib import closing
from io import BytesIO
from pathlib import Path
import struct
import subprocess

import beichen_data
from anvil import _registries
from beichen import candidate, fixture, REPORT
from beichen_generation_trace import read_view
from beichen_nether_light import read_light, DARK
from beichen_route import Traveler
from light_compare import skip_tag
from protocol import read_var, signed
from reference import digest
from reference_water import changes
from terrain_report import palette, unpack

CENTER = (-90, 48)
BRIGHT = b'\xff'*2048


class Capture:
    def __init__(self, output, drop_bright=False):
        self.stream = output
        self.drop_bright = drop_bright
        self.counts = Counter()
        self.loaded = {}
        blocks, _ = _registries()
        self.air = {blocks['minecraft:'+k][1] for k in ('air', 'void_air', 'cave_air')}

    def frame(self, kind, raw):
        if kind in (9, 87):
            # Fluid and plant updates can raise or lower the top of a column
            # after its initial packet. Check the first air block above the
            # current surface, without excluding the edited columns.
            for x, y, z, state in changes(kind, raw):
                p = (x >> 4, z >> 4)
                if p not in self.loaded or not -64 <= y < 320:
                    continue
                heights, data = self.loaded[p]
                cell = (z & 15)*16 + (x & 15)
                rel = y + 64
                data[rel*256+cell] = state
                old = high = heights[cell]
                if state not in self.air:
                    high = max(high, rel+1)
                elif high == rel+1:
                    while high and data[(high-1)*256+cell] in self.air:
                        high -= 1
                if high != old:
                    heights[cell] = high
                    self.counts['surface changes'] += 1
                    self.stream.write(struct.pack('>BiiBH', 9, *p, cell, high))
            return
        if kind in (39, 47):
            x, z = struct.unpack('>ii', raw[:8])
            if kind == 39:
                self.loaded.pop((z, x), None)
                self.stream.write(struct.pack('>Bii', kind, z, x))
                return
            s = BytesIO(raw[8:])
            heights = {}
            for _ in range(read_var(s.read)):
                key = read_var(s.read)
                assert read_var(s.read) == 37
                heights[key] = unpack(s, 256, 9)
            section = BytesIO(s.read(read_var(s.read)))
            occupancy = 0
            data = array('H')
            for sy in range(24):
                blocks, fluid = struct.unpack('>HH', section.read(4))
                assert 0 <= fluid <= blocks <= 4096
                if blocks:
                    occupancy |= 1 << sy
                data.extend(palette(section, False))
                palette(section, True)
            assert not section.read()
            self.loaded[x, z] = heights[1], data
            for _ in range(read_var(s.read)):
                s.read(3)
                read_var(s.read)
                skip_tag(s, s.read(1)[0])
            self.stream.write(struct.pack('>BiiI256H', kind, x, z, occupancy, *heights[1]))
        elif kind == 50:
            x, tail = signed(raw)
            z, rest = signed(tail)
            self.stream.write(struct.pack('>Bii', kind, x, z))
            s = BytesIO(rest)
        else:
            return
        sky = [None]*26
        read_light(s, [None]*26, sky)
        explicit = zero = 0
        for i, data in enumerate(sky):
            if data is None:
                continue
            if data == DARK:
                zero |= 1 << i
            elif data != BRIGHT or not self.drop_bright:
                explicit |= 1 << i
                self.counts['bright' if data == BRIGHT else 'partial'] += 1
        self.counts['chunks' if kind == 47 else 'updates'] += 1
        self.stream.write(struct.pack('>II', explicit, zero))
        for i, data in enumerate(sky):
            if explicit >> i & 1:
                self.stream.write(data)

    def checkpoint(self, label):
        self.stream.write(b'\x01'+label.encode('ascii')+b'\n')
        print(label, dict(self.counts), flush=True)


class LightTraveler(Traveler):
    def recv(self):
        kind, data = super().recv()
        if self.state == 'play':
            self.capture.frame(kind, data)
        return kind, data


def check_arm(args, cap):
    host = args.host
    if not host or host.startswith('-'):
        raise ValueError('Choose a candidate host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    beichen_data.FULL = args.runtime.resolve(strict=True)
    print('ARM', digest(args.exe))
    with fixture(ssh, full=True) as folder:
        if args.region:
            base = f'{folder[0]}/world/dimensions/minecraft/overworld/region'
            if args.region.name != 'r.-3.1.mca' or args.region.is_symlink() or args.region.stat().st_size > 32*1024*1024:
                raise ValueError('Expected one terrain region at the lighting site')
            cmd = f'mkdir -p {base} && cd {base} && cat > r.-3.1.mca'
            with args.region.open('rb') as src:
                subprocess.run(ssh+[cmd], stdin=src, check=True)
            subprocess.run(ssh+[f'cd {base} && sha256sum -c --quiet -'],
                           input=digest(args.region)+'  r.-3.1.mca\n', text=True, check=True)
        with candidate(host, 'vanilla', 4, args.distance, full=True, reuse=folder, simulation=3,
                       workers=4, workshop=True, worker_sky=True, share_terrain=3, stage_regions=True,
                       save_batch_frames=16, terrain_lanes=8, flight_lead=2, batch_light=True,
                       smooth_unload=True, executable=args.exe, arenas=8, guard=True) as addr:
            with closing(LightTraveler(addr)) as c:
                c.capture = cap
                c.travel_to('login')
                cap.checkpoint('spawn')
                c.travel_to('screenshot', CENTER, y=119.)
                cap.checkpoint('site')
                c.travel_to('expand', distance=args.distance)
                c.phase('settle', c.center)
                cap.checkpoint('expanded')
                for name, p in [('south', (-90, 52)), ('hills', (-94, 56)), ('return', CENTER)]:
                    c.travel_to(name, p, y=124.)
                    cap.checkpoint(name)
                c.travel_to('shrink', distance=2)
                c.travel_to('evict', (0, 0), y=124.)
                cap.checkpoint('home')
                c.travel_to('reload', CENTER, y=119.)
                c.phase('restored', c.center)
                cap.checkpoint('restored')


def main():
    parser = ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--host', help='Isolated candidate host')
    target.add_argument('--java', type=Path, help='GenerationTrace directory containing a captured --views site')
    parser.add_argument('--region', type=Path, help='Optional saved terrain copied into a disposable fixture')
    parser.add_argument('--distance', type=int, choices=range(3, 9), default=8)
    parser.add_argument('--exe', type=Path, default=REPORT.parent/'bam-arm64')
    parser.add_argument('--runtime', type=Path, default=beichen_data.FULL)
    parser.add_argument('--drop-bright', action='store_true', help='Negative control, omit every all-15 layer')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Enable assertions')
    with args.output.open('xb') as out:
        cap = Capture(out, args.drop_bright)
        if args.host:
            check_arm(args, cap)
        else:
            seed, _, site = read_view(args.java, 'minecraft:overworld', *CENTER)
            assert seed == 34
            for raw in site['packets'].values():
                cap.frame(47, raw)
            cap.checkpoint('java-site')
        out.write(b'\0')


if __name__ == '__main__':
    main()
