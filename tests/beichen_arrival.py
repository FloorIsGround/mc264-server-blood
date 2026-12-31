#!/usr/bin/env python3
"""Check initial chunk readiness separately for every client level."""
from argparse import ArgumentParser
from pathlib import Path
import struct
from reference_water import signed_word
from protocol import string, unvar


def default_spawn(path):
    """Decode the level spawn independent of randomized player position."""
    values = set()
    with path.open() as stream:
        for line in stream:
            if not line.startswith('play 64'):
                continue
            kind, raw = unvar(bytes.fromhex(line.split()[1]))
            if kind != 100:
                continue
            n, raw = unvar(raw)
            assert raw[:n] == b'minecraft:overworld'
            p, yaw, pitch = struct.unpack('>Qff', raw[n:])
            values.add((signed_word(p >> 38, 26), signed_word(p, 12),
                        signed_word(p >> 12, 26), yaw, pitch))
    if len(values) != 1:
        raise AssertionError(('Expected one stable global spawn', path.name, values))
    return values.pop()


class Arrival:
    def __init__(self):
        self.pending = None
        self.home = None
        self.changes = 0

    def packet(self, kind, raw):
        if kind in (51, 85):
            if kind == 51:
                self.home = None
            self.pending = set()
            return
        if self.pending is None:
            return
        if kind == 100:
            if not raw.startswith(string('minecraft:overworld')):
                raise AssertionError('Expected a global Overworld spawn')
            if self.home is not None and self.home != raw:
                raise AssertionError('Dimension transfer changed the default world spawn')
            self.home = raw
            self.pending.add(kind)
        elif kind == 40 and raw == bytes((13, 0, 0, 0, 0)):
            if kind in self.pending:
                raise AssertionError('Repeated start-waiting event')
            self.pending.add(kind)
        elif kind in (74, 97):
            self.pending.add(kind)
        elif kind == 47:
            if 40 not in self.pending:
                raise AssertionError('Client is still waiting for the start-of-terrain event')
            missing = {74, 97, 100} - self.pending
            if missing:
                raise AssertionError(('Missing level initialization', sorted(missing)))
            self.pending = None
            self.changes += 1


def compare_respawns(java, arm, expected):
    """Require all dimension, previous-mode, cooldown, sea-level and keep fields."""
    def respawns(path):
        with path.open() as stream:
            return [line.strip() for line in stream if line.startswith('play 55')]
    left, right = respawns(java), respawns(arm)
    if len(left) != expected or right != left:
        raise AssertionError(('Respawn fields differ', java.name, arm.name, left, right))
    print('Identical respawn packets', len(right), arm.name)


def verify(path):
    arrival = Arrival()
    with path.open() as stream:
        for i, line in enumerate(stream, start=1):
            if line.startswith('play '):
                try:
                    arrival.packet(*unvar(bytes.fromhex(line.split()[1])))
                except AssertionError as error:
                    raise AssertionError((path.name, i, str(error))) from error
    if not arrival.changes or arrival.pending is not None:
        raise AssertionError(('Incomplete initialization', path.name))
    print(path.name, arrival.changes, 'complete level arrivals')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('traces', type=Path, nargs='+')
    for path in parser.parse_args().traces:
        verify(path)
