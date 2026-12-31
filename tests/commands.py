#!/usr/bin/env python3
"""Check command discovery and world clock updates on fresh, disposable servers."""
from contextlib import closing
from io import BytesIO
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

from local import ROOT, server
from protocol import Client, block, read_var, string, var
from travel import command


def decode_clock(data):
    age, = struct.unpack_from('>Q', data)
    assert data[8:10] == b'\x01\x00'
    ticks = 0
    for i, byte in enumerate(data[10:]):
        assert i < 9
        ticks |= (byte & 127) << (i * 7)
        if byte < 128:
            assert data[11 + i:] == struct.pack('>ff', 0., 1.)
            return age, ticks
    raise AssertionError('incomplete clock')


def tree(data):
    reader = BytesIO(data)
    nodes = []
    for _ in range(read_var(reader.read)):
        flag = read_var(reader.read)
        assert flag in (0, 1, 2, 5, 6)
        children = [read_var(reader.read) for _ in range(read_var(reader.read))]
        name = reader.read(read_var(reader.read)).decode() if flag & 3 else ''
        if flag & 2:
            kind = read_var(reader.read)
            assert kind in (1, 3, 24, 28)
            if kind == 24:
                assert reader.read(1) == b'\0'
        nodes.append((name, children, bool(flag & 4)))
    root = read_var(reader.read)
    assert reader.read() == b'' and root == 0
    seen = set()
    paths = set()

    def visit(index, words, ancestors):
        assert index not in ancestors
        seen.add(index)
        name, children, complete = nodes[index]
        path = (*words, name) if name else words
        if complete:
            paths.add(' '.join(path))
        assert complete or children
        assert len(children) == len(set(children))
        for child in children:
            visit(child, path, ancestors | {index})

    visit(root, (), set())
    assert len(seen) == len(nodes)
    assert {'time set midnight', 'time query gametime', 'give @s item', 'give item',
            'summon sheep', 'biome', 'wild forest', 'locate biome river', 'setblock pos block', 'tp x y_or_z', 'tp x y_or_z z'} <= paths
    return paths


class Observer(Client):
    def __init__(self, address, trace=None):
        super().__init__(address, trace)
        self.clocks = []
        self.initial = {}

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play':
            if kind == 116:
                self.clocks.append(decode_clock(data))
            elif kind in (11, 17, 45, 100, 108):
                self.initial[kind] = data
        return kind, data

    def time_reply(self, instruction):
        before = len(self.chat)
        command(self, 'time ' + instruction)
        for _ in range(512):
            self.pump()
            if len(self.chat) > before and self.chat[-1].startswith('Time '):
                return int(self.chat[-1][5:])
        raise AssertionError(self.chat[before:])


def check_commands(address, trace=None):
    with closing(Observer(address, trace)) as a, closing(Observer(address)) as b:
        a.join('ClockOne')
        b.join('ClockTwo')
        assert a.clocks[0] == (0, 6000)
        assert a.initial == b.initial
        assert a.initial[11] == b'\x00\x00' and a.initial[108] == b'\x00'
        assert a.initial[45] == (struct.pack('>ddddB', 0., 0., 59999968., 59999968., 0)
                                 + var(29999984) + var(5) + var(300))
        assert a.initial[100] == string('minecraft:overworld') + block(0, 65, 0) + bytes(8)
        paths = tree(a.initial[17])
        assert a.time_reply('set midnight') == 18000
        stamp = a.clocks[-1]
        assert stamp[1] == 18000
        for _ in range(256):
            if stamp in b.clocks:
                break
            b.pump()
        assert stamp in b.clocks
        assert a.time_reply('add 24000') in range(42000, 42100)
        assert b.time_reply('query day') == 1
        assert b.time_reply('query daytime') in range(18000, 18100)
        assert b.time_reply('query gametime') in range(1, 500)
        print(f'PASS {len(paths)} command paths, spawn, border, held slot and two-player time')


def check_restart():
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as folder:
        path = Path(folder) / 'workshop.bcw.d/clock.bct'
        with server(folder, 1):
            pass
        assert not path.exists()
        with server(folder, 2) as address, closing(Observer(address)) as player:
            player.join('TimeBefore')
            assert player.time_reply('set 790000') == 790000
            assert 0 < player.time_reply('query gametime') < 500
        data = path.read_bytes()
        magic, age, ticks, crc = struct.unpack('>4sQQI', data)
        assert magic == b'BCT1' and crc == zlib.crc32(data[:-4]) and ticks in range(790000, 790100)
        with server(folder, 1) as address, closing(Observer(address)) as player:
            player.join('TimeAfter')
            assert player.clocks[0] == (age, ticks)
        damaged = b'X' + data[1:]
        path.write_bytes(damaged)
        result = subprocess.run([ROOT / 'build/workshop-amd64', '127.0.0.1:0', 'workshop.bcw'],
                                cwd=folder, capture_output=True, timeout=5)
        assert result.returncode == 1 and b'clock' in result.stderr and path.read_bytes() == damaged
        print('PASS active clock saved, idle clock paused, restart restored exact ticks and rejected corruption')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as workspace, server(workspace, 2) as listener:
        with (ROOT / 'build/commands-trace.txt').open('w') as output:
            check_commands(listener, output)
    check_restart()
