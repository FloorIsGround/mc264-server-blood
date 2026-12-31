#!/usr/bin/env python3
"""Exercise both sign faces on an empty, disposable Blood & Metal server."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import struct

from anvil import _Nbt
from protocol import Client, block, string, unvar, var
from travel import block_state, command, edit, settled, shift, travel


class SignNBT(_Nbt):
    """Modified UTF-8 stores astral characters as UTF-16 surrogate pairs."""
    def text(self):
        n = int.from_bytes(self.take(2), 'big')
        text = self.take(n).decode('utf-8', 'surrogatepass')
        return text.encode('utf-16-be', 'surrogatepass').decode('utf-16-be')


def decode_sign(payload):
    entity, data = unvar(payload[8:])
    reader = SignNBT(data)
    assert reader.number(1) == 10
    root = reader.value(10)
    assert reader.pos == len(data) and root['is_waxed'] == 0
    for side in ('front_text', 'back_text'):
        tag = root[side]
        assert tag['color'] == 'black' and tag['has_glowing_text'] == 0
        assert len(tag['messages']) == 4 and all(isinstance(line, str) for line in tag['messages'])
    return entity, root['front_text']['messages'], root['back_text']['messages']


class SignClient(Client):
    def __init__(self, address, trace=None):
        super().__init__(address, trace)
        self.signs = {}
        self.editors = []
        self.states = {}

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play':
            if kind == 7 and unvar(data[8:])[0] in (7, 8):
                self.signs[data[:8]] = decode_sign(data)
            elif kind == 9:
                self.states[data[:8]] = unvar(data[8:])[0]
            elif kind == 62:
                assert len(data) == 9 and data[8] in (0, 1)
                self.editors.append((data[:8], data[8]))
        return kind, data

    def click(self, pos, face, seq, expected):
        n = len(self.editors)
        self.send(66, b'\0' + block(*pos) + bytes([face]) +
                  struct.pack('>fffBB', .5, float(face == 1), .5, 0, 0) + var(seq))
        assert self.until(5) == var(seq)
        assert self.editors[n:] == ([] if expected is None else [(block(*expected[0]), expected[1])])

    def submit(self, pos, lines, front=True):
        assert len(lines) == 4
        self.send(62, block(*pos) + b''.join(map(string, lines)) + bytes([front]))

    def expect(self, pos, entity, front, back):
        key = block(*pos)
        if self.signs.get(key) != (entity, front, back):
            self.until(7, lambda data: data[:8] == key)
        assert self.signs[key] == (entity, front, back), self.signs[key]

    def select(self, item):
        self.send(57, struct.pack('>h', 37) + var(1) + var(item) + bytes(2))
        self.send(54, struct.pack('>h', 1))


def check_signs(address, trace=None):
    with closing(Client(address)) as status:
        assert status.status() == 0, 'Use an empty disposable server.'
    pos = (-2, 65, 2)  # A non-origin column can actually be evicted.
    front = ['Hello', '文字 🥕', '{"text":"literal"}', '']
    back = ['', 'Side two', 'B', '']
    empty = [''] * 4
    with closing(SignClient(address, trace)) as a:
        original = a.join('TestSign')
        assert block_state(original[-1, 0], *pos) == 0
        a.move(.5, 65, .5)
        with closing(SignClient(address)) as b:
            b.join('TestReader')
            a.select(1125)  # oak sign
            a.click((-2, 64, 2), 1, 1, (pos, 1))
            a.expect(pos, 7, empty, empty)
            assert b.until(9)[:8] == block(*pos)
            b.click(pos, 2, 2, None)
            b.submit(pos, ['unsolicited', '', '', ''])
            b.send(38, struct.pack('>Q', 101))
            assert b.until(64) == struct.pack('>Q', 101)
            assert block(*pos) not in b.signs
            a.submit(pos, front)
            a.expect(pos, 7, front, empty)
            b.expect(pos, 7, front, empty)
            a.move(.5, 65, 4.5)
            a.click(pos, 3, 3, (pos, 0))
            a.submit(pos, back, False)
            a.expect(pos, 7, front, back)
            b.expect(pos, 7, front, back)
            a.click(pos, 3, 4, (pos, 0))
            a.submit(pos, ['x' * 241, '', '', ''], False)
            a.until(7, lambda data: data[:8] == block(*pos))
            a.expect(pos, 7, front, back)
        shift(a, 968.5, -283.5, 2)
        assert settled(a, 50)['dirty'] == 0
        assert (-1, 0) in a.forgotten
        a.signs.clear()
        restored = travel(a, 'spawn', (0, 0), 2)
        assert block_state(restored[-1, 0], *pos) == 6908
        a.expect(pos, 7, front, back)
        assert edit(a, False, 5, pos) == var(0)
        # Exercise both hanging variants, then ordinary wall placement.
        for i, (item, support, face, expected, state) in enumerate([
                (1138, (-2, 67, 2), 0, 8, 7552),
                (1138, (-2, 66, 3), 2, 8, 8336),
                (1125, (-2, 66, 3), 2, 7, 7416)], 1):
            command(a, 'setblock %d %d %d stone' % support)
            assert a.until(9) == block(*support) + var(1)
            target = (-2, 66, 2)
            a.select(item)
            a.click(support, face, 10 * i, (target, 1))
            assert a.states[block(*target)] == state
            # A supplementary character occupies six bytes in modified UTF-8.
            # These lines exercise compression in both directions.
            text = ['🥕' * 60] * 4 if i == 1 else front
            a.submit(target, text)
            a.expect(target, expected, text, empty)
            assert edit(a, False, 10 * i + 1, target) == var(0)
            assert edit(a, False, 10 * i + 2, support) == var(0)
        print('PASS sign placement, both sides, exclusive editor, Unicode, bounds, '
              'observer updates, chunk eviction, re-entry, hanging and wall signs')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('port', type=int)
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args()
    if args.port == 25565:
        parser.error('Use a disposable test port.')
    if args.trace:
        with args.trace.open('w') as trace:
            check_signs((args.host, args.port), trace)
    else:
        check_signs((args.host, args.port))
