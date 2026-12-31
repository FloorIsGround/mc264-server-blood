#!/usr/bin/env python3
"""Follow two player identities through disconnects, remote travel and a real stop."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import subprocess
import zlib

from containers import read_stack
from entities import wait_for
from local import ROOT, server
from packs import correction, creative
from protocol import Client, block, read_var, unvar, var
from restart import hardware, software
from travel import command, travel

SPOT = (-740.25, 182.875, 501.125)
CENTER = (-47, 31)


class Profile(Client):
    def __init__(self, address, trace=None):
        super().__init__(address, trace)
        self.items = {}
        self.selected = None
        self.angles = self.xp = self.flags = None

    def recv(self):
        kind, data = super().recv()
        if self.state != 'play':
            return kind, data
        if kind == 111:
            src = BytesIO(data)
            index = read_var(src.read)
            self.items[index] = read_stack(src)
            assert not src.read()
        elif kind == 108:
            self.selected, tail = unvar(data)
            assert not tail
        elif kind == 74:
            self.angles = struct.unpack_from('>ff', unvar(data)[1], 48)
        elif kind == 106:
            self.xp = data
        elif kind == 66:
            self.flags = data[0]
        return kind, data

    def check(self):
        assert self.pos == SPOT and self.angles == (71.25, -28.5)
        assert self.flags == 15 and self.selected == 7
        assert self.xp == struct.pack('>f', 3 / 7) + bytes((0, 3))
        assert len(self.items) == 37 and self.items[40] == (1, 22)
        assert self.items[0] == (0, 0)
        assert self.items[7] == (1125, 16)
        assert self.items[10] == (1, 41)
        assert self.items[35] == (1, 64)


def check_players(start, trace=None):
    with start() as address, closing(Profile(address, trace)) as b:
        b.join('PilotB')
        assert b.flags == 13 and b.selected == 0
        b.move(10.5, 96, 10.5)
        with closing(Profile(address, trace)) as a:
            a.join('PilotA')
            command(a, 'orb')
            wait_for(a, 106)
            # Record one empty slot, a full stack of signs, and two storage slots.
            creative(a, 36)
            creative(a, 43, 1125, 16)
            creative(a, 10, 1, 41)
            creative(a, 35, 1, 64)
            creative(a, 45, 1, 22)
            creative(a, 45, 1, 65)
            correction(a, 40, 1, 22)
            a.send(66, b'\1' + block(2, 64, 2) + b'\1' +
                   struct.pack('>fffBB', .5, 1., .5, 0, 0) + var(17))
            assert a.until(9) == block(2, 65, 2) + var(1)
            assert a.until(5) == var(17)
            a.send(54, struct.pack('>h', 7))
            a.send(40, bytes([2]))
            a.send(31, struct.pack('>dddffB', *SPOT, 71.25, -28.5, 0))
            a.send(13)
            a.await_window(CENTER, 2)
        # Player list removal confirms the owner processed the disconnect.
        wait_for(b, 71)
        with closing(Profile(address, trace)) as again:
            again.join('PilotA', center=CENTER)
            again.check()
        creative(b, 37, 1, 29)
        b.send(54, struct.pack('>h', 1))
        b.send(38, b'laststep')
        assert b.until(64) == b'laststep'
    with start() as address:
        with closing(Profile(address, trace)) as a, closing(Profile(address)) as b:
            a.join('PilotA', center=CENTER)
            a.check()
            b.join('PilotB')
            assert b.selected == 1 and b.items[1] == (1, 29)
            assert b.items[0] == (1, 1) and b.items[35] == (0, 0)
            assert b.flags == 13 and b.xp == bytes(6)
            travel(a, 'spawn', (0, 0), 2)
        print('PASS two saved profiles, remote login, rotation, flight, held slot, XP, stacks, empty slots '
              'and offhand placement, correction and restore')


def damaged_file():
    with TemporaryDirectory(dir=ROOT / 'build') as folder:
        with server(folder, 2) as address, closing(Profile(address)) as c:
            c.join('DataTest')
            creative(c, 36, 1, 9)
            c.send(38, b'accepted')
            assert c.until(64) == b'accepted'
        save = Path(folder) / 'workshop.bcw.d/players.bcp'
        original = save.read_bytes()
        assert original[:4] == b'BCP1' and len(original) == 197
        assert zlib.crc32(original[:-4]) == int.from_bytes(original[-4:], 'big')
        for damaged in (original[:-1], original[:-1] + bytes([original[-1] ^ 1])):
            save.write_bytes(damaged)
            p = subprocess.run([ROOT / 'build/workshop-amd64', '127.0.0.1:0', 'workshop.bcw'],
                               cwd=folder, timeout=10, capture_output=True)
            assert p.returncode == 1 and b'player' in p.stderr and save.read_bytes() == damaged
        print('PASS truncated and corrupt player books refused without overwrite')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--arm-host')
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args()
    with hardware(args.arm_host) if args.arm_host else software() as start:
        if args.trace:
            with args.trace.open('w') as output:
                check_players(start, output)
        else:
            check_players(start)
    if not args.arm_host:
        damaged_file()
