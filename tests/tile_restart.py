#!/usr/bin/env python3
"""Round-trip a two-sided-sign record and chest contents through a real process restart."""
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import struct
import subprocess

from local import ROOT, server
from protocol import Client, block, read_var, string, unvar, var
from travel import block_state, edit
from verify_migration import read_edits

SIGN = (3, 65, 1)
CHEST = (2, 65, 2)


class Recorder(Client):
    def __init__(self, address, log):
        super().__init__(address, log)
        self.sign_frames = []

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play' and kind == 7 and data.startswith(block(*SIGN)):
            self.sign_frames.append(data)
        return kind, data


def click(c, seq, at):
    c.send(66, b'\0' + block(*at) + b'\1' + struct.pack('>fffBB', .5, 1, .5, 0, 0) + var(seq))


def place(c, at, slot, item, seq):
    c.send(57, struct.pack('>h', 36 + slot) + var(1) + var(item) + bytes(2))
    c.send(54, struct.pack('>h', slot))
    x, y, z = at
    click(c, seq, (x, y - 1, z))
    data = c.until(9, lambda d: d[:8] == block(*at))
    assert unvar(data[8:])[0] > 0


def inventory(c, window):
    data = BytesIO(c.until(19))
    assert read_var(data.read) == window
    revision = read_var(data.read)
    assert read_var(data.read) == 63
    slots = []
    for _ in range(64):
        count = read_var(data.read)
        assert count in (0, 1)
        slots.append(read_var(data.read) if count else 0)
        if count:
            assert data.read(2) == bytes(2)
    assert not data.read()
    return revision, slots


def open_box(c, seq):
    click(c, seq, CHEST)
    window, fields = unvar(c.until(61))
    assert unvar(fields)[0] == 2
    revision, slots = inventory(c, window)
    assert c.until(5) == var(seq)
    return window, revision, slots


def run():
    with TemporaryDirectory(dir=ROOT / 'build') as folder, (ROOT / 'build/tiles-trace.txt').open('w') as log:
        path = Path(folder) / 'tiles.bcw.d/c.0.0.bce'
        with server(folder, 2, 'tiles.bcw') as address, closing(Recorder(address, log)) as c:
            c.join('Writer')
            place(c, SIGN, 1, 1125, 11)
            assert c.until(62) == block(*SIGN) + b'\1'
            assert c.until(5) == var(11)
            c.send(62, block(*SIGN) + string('North wing') + string('Café') + string('Line 3') + string('') + b'\1')
            message = c.until(7)
            assert b'North wing' in message and 'Café'.encode() in message
            place(c, CHEST, 2, 416, 12)
            assert c.until(5) == var(12)
            window, revision, slots = open_box(c, 13)
            assert slots[0] == 0 and slots[54] == 1
            c.send(18, var(window) + var(revision) + struct.pack('>hBBBB', 54, 0, 1, 0, 0))
            _, slots = inventory(c, window)
            assert slots[0] == 1 and slots[54] == 0
            c.send(19, var(window))
            c.until(99)
        saved = path.read_bytes()
        assert saved.startswith(b'BCE3')
        assert len(read_edits(path.parent, 0, 0)) == 2
        bad = saved[:-1] + bytes([saved[-1] ^ 1])
        path.write_bytes(bad)
        failed = subprocess.run([ROOT / 'build/workshop-amd64', '127.0.0.1:0', 'tiles.bcw'], cwd=folder,
                                env=dict(os.environ, BLOOD_ANVIL_REGION=''), capture_output=True, timeout=5)
        assert failed.returncode != 0 and b'cannot read spawn' in failed.stderr.lower()
        assert path.read_bytes() == bad
        path.write_bytes(saved)
        with server(folder, 4, 'tiles.bcw') as address, closing(Recorder(address, log)) as c:
            received = c.join('Reader')
            assert block_state(received[0, 0], *SIGN) > 0 and block_state(received[0, 0], *CHEST) > 0
            if not c.sign_frames:
                c.until(7)
            assert c.sign_frames[-1] == message
            window, _, slots = open_box(c, 24)
            assert slots[:27] == [1] + [0] * 26
            c.send(19, var(window))
            c.until(99)
            assert edit(c, False, 25, SIGN) == var(0)
            assert edit(c, False, 26, CHEST) == var(0)
        assert not path.exists()
        print('PASS sign and chest commit, corrupt record refused intact, new client after restart, full removal')


if __name__ == '__main__':
    run()
