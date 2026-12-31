#!/usr/bin/env python3
"""Compare poison pulses, protection and expiry in isolated protocol 779 worlds."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
import json

from bam_archery import Archer
from beichen import candidate, fixture
from beichen_reference import write_test_operator
from protocol import read_var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla


# Amplifiers are zero-based. The fourth and final cases use intervals
# shorter than ten ticks, so equal pulses can occur inside damage immunity.
CASES = [
    ('ordinary', 4, 0, None),
    ('resistance', 4, 0, 'resistance'),
    ('absorption', 4, 1, 'absorption'),
    ('rapid', 4, 3, None),
    ('threshold', 11, 4, None),
]


class Patient(Archer):
    def __init__(self, address, console):
        super().__init__(address, console)
        self.expired = False
        self.steps = []

    def recv(self):
        old = self.health
        kind, data = super().recv()
        if self.state == 'play':
            if kind == 80:
                body = BytesIO(data)
                if read_var(body.read) == self.entity:
                    effect = self.effects[read_var(body.read)]
                    if effect == 'minecraft:poison':
                        self.expired = True
            if old != self.health:
                self.steps.append(round(self.health, 4))
        return kind, data


def play(endpoint, console):
    rows = {}
    with closing(Patient(endpoint, console)) as c:
        c.login()
        c.phase('join')
        c.warp(0, 160, 0)
        for command in ['fill -2 159 -2 2 159 2 stone', 'difficulty normal',
                        'gamerule minecraft:natural_health_regeneration false',
                        'gamerule minecraft:spawn_mobs false', 'time set noon', 'weather clear']:
            c.issue(command)
        c.phase('floor')
        c.switch(False)
        for label, seconds, level, protection in CASES:
            c.issue('effect clear ' + PROBE)
            c.issue(f'effect give {PROBE} instant_health 1 3')
            if protection:
                c.issue(f'effect give {PROBE} {protection} 30 0')
            # Clear hurt immunity left by the previous trial.
            start = c.clocks
            c.wait(lambda: c.clocks >= start + 3, 'settle')
            assert c.health == 20., (label, c.health)
            c.steps.clear()
            c.hits.clear()
            c.afflictions.clear()
            c.expired = False
            c.issue(f'effect give {PROBE} poison {seconds} {level}')
            c.wait(lambda: c.expired, 'poison expired')
            c.phase('after ' + label)
            assert ['poison', level, 20*seconds] in c.afflictions, c.afflictions
            row = dict(health=round(c.health, 4), steps=list(c.steps),
                       damage_sources=[hit['source'] for hit in c.hits])
            print(label, row, flush=True)
            rows[label] = row
    return rows


def main():
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--reference', action='store_true')
    mode.add_argument('--host')
    parser.add_argument('--exe', type=Path)
    parser.add_argument('--against', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if (not __debug__ or args.output.exists() or bool(args.exe) != bool(args.host)
            or (args.host and args.host.startswith('-'))):
        parser.error('Use assertions, a new report path and a candidate executable with --host')
    if args.reference:
        binary = BUNDLE_DIGEST
        with vanilla(distance=2) as (endpoint, console):
            rows = play(endpoint, console)
    else:
        binary = digest(args.exe)
        ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=7', args.host]
        with fixture(ssh, full=True) as work:
            write_test_operator(ssh, work[0])
            with candidate(args.host, 'flat', 4, 2, full=True, reuse=work, workers=4,
                           guard=True, executable=args.exe) as endpoint:
                rows = play(endpoint, None)
        assert digest(args.exe) == binary
    with args.output.open('x') as out:
        json.dump(dict(binary=binary, rows=rows), out, indent=2)
        out.write('\n')
    assert rows['ordinary']['health'] == 17 and rows['threshold']['health'] == 1
    assert rows['resistance']['health'] > rows['ordinary']['health']
    if args.against:
        ref = json.loads(args.against.read_bytes())
        assert ref['binary'] == BUNDLE_DIGEST
        assert rows.keys() == ref['rows'].keys()
        different = {k:(v, rows[k]) for k,v in ref['rows'].items() if rows[k] != v}
        assert not different, different


if __name__ == '__main__':
    main()
