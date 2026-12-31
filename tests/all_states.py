#!/usr/bin/env python3
"""Exercise direct and indirect section palettes with a disposable dense column."""
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import zlib

from local import ROOT, server
from protocol import Client, read_var
from terrain_report import palette
from travel import shift


def read_column(body):
    src = BytesIO(body[8:])
    for _ in range(read_var(src.read)):
        read_var(src.read)
        src.read(8 * read_var(src.read))
    sections = BytesIO(src.read(read_var(src.read)))
    states = []
    for _ in range(24):
        assert len(sections.read(4)) == 4
        states.extend(palette(sections, False))
        palette(sections, True)
    assert not sections.read()
    return states


def run():
    count = 37840
    values = list(range(count))
    values.extend([0] * (10 * 4096 - len(values)))
    for size in (1, 2, 15, 16, 17, 32, 33, 64, 65, 128, 129, 255, 256, 257):
        values.extend(32000 + i % size for i in range(4096))
    assert len(values) == 98304
    with TemporaryDirectory(dir=ROOT / 'build') as work:
        with server(work, 1, 'states.bcw'):
            pass
        path = Path(work) / 'states.bcw.d/c.-1.-1.bce'
        data = bytearray(struct.pack('>ii', -1, -1))
        for i, state in enumerate(values):
            data.extend(i.to_bytes(3, 'big') + state.to_bytes(2, 'big'))
        path.write_bytes(b'BCE2' + zlib.compress(data, 1))
        with (server(work, 4, 'states.bcw') as address, closing(Client(address)) as c,
              (ROOT / 'build/all-states-trace.txt').open('w') as log):
            c.trace = log
            first = c.join('States')[-1, -1]
            assert read_column(first) == values
            shift(c, 127.5, -200.5, 2)
            back = shift(c, .5, .5, 2)[-1, -1]
            assert back == first and read_column(back) == values
    print(f'PASS all {count} wire states, 14 section palette sizes and 98,304 cells after reload')


if __name__ == '__main__':
    run()
