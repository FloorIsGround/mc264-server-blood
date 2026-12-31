#!/usr/bin/env python3
"""Sample absolute water-level changes on isolated 26.4.1 reference channels."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from time import monotonic
import json
import struct

from protocol import read_var
from reference import Observer, PROBE, ROOT, vanilla


def signed_word(x, bits):
    sign = 1 << (bits - 1)
    return (x & (2 * sign - 1)) - (2 * sign if x & sign else 0)


def changes(kind, raw):
    src = BytesIO(raw)
    position, = struct.unpack('>Q', src.read(8))
    if kind == 9:
        x, y, z = signed_word(position >> 38, 26), signed_word(position, 12), signed_word(position >> 12, 26)
        yield x, y, z, read_var(src.read)
    elif kind == 87:
        x, y, z = (16 * signed_word(position >> 42, 22), 16 * signed_word(position, 20),
                   16 * signed_word(position >> 20, 22))
        for _ in range(read_var(src.read)):
            entry = read_var(src.read)
            yield x + (entry >> 8 & 15), y + (entry & 15), z + (entry >> 4 & 15), entry >> 12
    assert not src.read()


class Watch(Observer):
    started = None

    def recv(self):
        kind, raw = super().recv()
        if self.started and self.state == 'play' and kind in (9, 87):
            at = round(monotonic() - self.started, 3)
            for x, y, z, state in changes(kind, raw):
                if -6 <= x <= 6 and 64 <= y <= 71 and -6 <= z <= 6:
                    self.changes.append([at, x, y, z, state])
        return kind, raw

    def collect(self, seconds):
        self.changes = []
        self.started = monotonic()
        while monotonic() - self.started < seconds:
            self.observe()
        self.started = None
        return self.changes


def measure(liquid):
    with vanilla() as (address, console), closing(Watch(address)) as c:
        c.login()
        c.phase('login')
        console('fill -6 65 -6 6 96 6 air')
        console('fill -6 64 -6 6 64 6 grass_block')
        console(f'tp {PROBE} 0.5 73 0.5')
        for z, extent in ((4, 2), (0, 5), (-4, 2)):
            for edge in (1, -1):
                console(f'fill {-extent} 65 {z + edge} {extent} 65 {z + edge} stone')
                console(f'setblock {edge * extent} 65 {z} stone')
        c.phase('prepared', (0, 0), (.5, 73., .5))
        sites = ['-1 67 4', '-4 67 0', '-1 65 -4']
        for pos in sites:
            console(f'setblock {pos} {liquid}')
        lava = liquid == 'lava'
        events = dict(fill=c.collect(15 if lava else 5))
        console('setblock 1 65 4 ' + ('water' if lava else 'lava'))
        events['contact'] = c.collect(1.5)
        for pos in sites:
            console(f'setblock {pos} air')
        events['drain'] = c.collect(15 if lava else 7)
        output = ROOT / f'build/reference-{liquid}.json'
        output.write_text(json.dumps(events, indent=1) + '\n')
        for key, entries in events.items():
            for z in (4, 0, -4):
                print(key, z, ' '.join(f'{t:.2f}:({x},{y})={s}' for t, x, y, rz, s in entries if z == rz))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('liquid', choices=['water', 'lava'], default='water', nargs='?')
    measure(parser.parse_args().liquid)
