#!/usr/bin/env python3
"""Check a Nether spawner and a live blaze encounter on a private 779 server.

The spawn point is fixed. The first encounter is isolated from ambient mobs
above the roof. Aim and random hit outcomes are observations only.
"""
from argparse import ArgumentParser
from contextlib import closing, nullcontext
from io import BytesIO
from math import sqrt
from time import monotonic
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_dimensions import NETHER, Visitor
from beichen_placements import require
from beichen_reference import write_test_operator
from protocol import block, read_var, unvar
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla
from travel import command


CAGE = ('spawner{Delay:8s,MinSpawnDelay:30s,MaxSpawnDelay:31s,SpawnCount:3s,SpawnRange:4s,'
        'RequiredPlayerRange:7s,MaxNearbyEntities:1s,SpawnData:{entity:{id:"minecraft:blaze",'
        'Pos:[10.5d,154.0d,8.5d],NoAI:1b,PersistenceRequired:1b,Tags:["bam_cage"]}}}')


def vector(src):
    lead = src.read(1)[0]
    if not lead:
        return 0., 0., 0.
    word = lead | (src.read(1)[0] << 8) | (int.from_bytes(src.read(4), 'big') << 16)
    scale = lead & 3
    if lead & 4:
        scale |= read_var(src.read) << 2
    return tuple((min((word >> k) & 32767, 32766) / 16383 - 1) * scale for k in (3, 18, 33))


def charge_flag(src):
    while True:
        field, = src.read(1)
        if field == 255:
            return
        serializer = read_var(src.read)
        if field == 16:
            require(serializer == 0, 'Wrong blaze flags serializer')
            return bool(src.read(1)[0] & 1)
        if serializer in (0, 8):
            src.read(1)
        elif serializer == 3:
            src.read(4)
        elif serializer in (1, 20):
            read_var(src.read)
        else:
            raise ValueError(('Unexpected blaze metadata', field, serializer))


class Watch(Visitor):
    def __init__(self, endpoint, trace):
        super().__init__(endpoint, trace)
        self.created = {}
        self.dead = set()
        self.charged = set()
        self.transitions = []
        self.shots, self.sounds, self.hits = [], [], []
        self.fires, self.power = set(), {}
        self.resets = 0
        self.mode = 1
        self.clock = 0
        self.start = monotonic()

    def recv(self):
        kind, body = super().recv()
        if self.state != 'play':
            return kind, body
        src = BytesIO(body)
        if kind == 51:
            self.eid = struct.unpack_from('>i', body)[0]
        elif kind == 40 and body[:1] == b'\3':
            self.mode = int(struct.unpack('>f', body[1:])[0])
        elif kind == 116:
            self.clock += 1
        elif kind == 1 and self.world == NETHER:
            eid = read_var(src.read)
            src.read(16)
            typ = read_var(src.read)
            pos = struct.unpack('>ddd', src.read(24))
            if pos[1] < 145 or typ not in (14, 123):
                return kind, body
            motion = vector(src)
            src.read(3)
            owner = read_var(src.read)
            require(not src.read(), 'Trailing entity data')
            if typ == 14:
                self.created[eid] = pos
            else:
                self.shots.append((eid, owner, pos, motion, self.elapsed(), owner in self.charged))
        elif kind == 8 and body.startswith(block(8, 154, 8) + bytes([1, 0])):
            self.resets += 1
        elif kind == 139:
            eid = read_var(src.read)
            if any(shot[0] == eid for shot in self.shots):
                amount, = struct.unpack('>d', src.read())
                require(abs(amount - .1) < 1.e-6, ('Incorrect fireball acceleration', amount))
                self.power[eid] = amount
        elif kind == 79:
            for _ in range(read_var(src.read)):
                self.dead.add(read_var(src.read))
        elif kind == 102:
            eid = read_var(src.read)
            if any(shot[0] == eid for shot in self.shots):
                flags = src.read()
                if flags == bytes([0, 0, 1, 255]):
                    self.fires.add(eid)
            elif eid in self.created:
                charging = charge_flag(src)
                if charging is not None and charging != (eid in self.charged):
                    self.transitions.append((eid, charging, self.elapsed()))
                    if charging:
                        self.charged.add(eid)
                    else:
                        self.charged.discard(eid)
        elif kind == 26 and read_var(src.read) == self.eid:
            typ, cause, direct = [read_var(src.read) for _ in range(3)]
            self.hits.append([typ, cause - 1, direct - 1])
        elif kind == 48:
            event, = struct.unpack_from('>i', body)
            if event in (1018, 2004):
                self.sounds.append(event)
        return kind, body

    def issue(self, text):
        command(self, text)
        self.send(13)

    def elapsed(self):
        return round(monotonic() - self.start, 3)

    def wait(self, test, label, seconds=12):
        end = monotonic() + seconds
        while not test():
            require(monotonic() < end, (label, self.mode, self.created, self.transitions, self.shots, self.feedback[-2:]))
            self.observe()

    def settle(self, seconds=1.3):
        start = monotonic()
        count = self.clock
        self.wait(lambda: self.clock > count and monotonic() - start >= seconds, 'settle')

    def switch(self, mode):
        self.issue('gamemode ' + ['survival', 'creative', 'adventure', 'spectator'][mode] + ' ' + PROBE)
        self.wait(lambda: self.mode == mode, 'mode')


def capture(endpoint, console, trace):
    with closing(Watch(endpoint, trace)) as c:
        c.login()
        c.phase('login')
        if console:
            console(f'op {PROBE}')
        c.visit((NETHER, 0, 154, 8), console)
        c.issue('gamerule minecraft:spawn_mobs false')
        c.issue('difficulty normal')
        c.issue('fill -3 153 2 15 153 14 nether_bricks')
        c.issue('setblock 8 154 8 ' + CAGE)
        c.settle()
        rows = dict(distant=len(c.created))
        c.switch(3)
        c.issue(f'tp {PROBE} 3.5 154 8.5')
        c.phase('spectator', (0, 0), (3.5, 154., 8.5))
        c.move(3.5, 154., 8.5)
        c.settle()
        rows['spectator'] = len(c.created)
        c.switch(1)
        c.wait(lambda: bool(c.created), 'No active spawner')
        c.settle(2.)
        rows['spawned'] = list(c.created.values())
        rows['spawn_fx'] = c.sounds.count(2004)
        rows['timer_reset'] = c.resets > 0
        print('Spawner', rows, flush=True)
        c.issue('setblock 8 154 8 air')
        c.issue('kill @e[tag=bam_cage]')
        c.wait(lambda: c.created.keys() <= c.dead, 'cage removal')
        c.issue('summon minecraft:blaze 12.5 154 8.5 {PersistenceRequired:1b,Tags:["bam_flight"]}')
        c.wait(lambda: bool(c.created.keys() - c.dead), 'No attacker')
        blaze, = c.created.keys() - c.dead
        c.start = monotonic()
        c.switch(0)
        c.wait(lambda: len(c.shots) >= 3, 'Missing opening volley', seconds=20)
        c.wait(lambda: blaze not in c.charged, 'Charge flag did not clear')
        c.switch(1)
        c.settle(.6)
        rows['charge'] = [state for eid, state, _ in c.transitions if eid == blaze]
        rows['shots'] = len(c.shots)
        rows['launch_fx'] = c.sounds.count(1018)
        rows['owners'] = [owner == blaze for _, owner, *_ in c.shots]
        rows['while_charged'] = [flag for *_, flag in c.shots]
        rows['toward_player'] = [vel[0] < 0 for _, _, _, vel, *_ in c.shots]
        rows['fire_flags'] = [shot[0] in c.fires for shot in c.shots]
        rows['accelerating'] = [shot[0] in c.power for shot in c.shots]
        rows['launch_speed'] = [round(sqrt(sum(d*d for d in vel)), 4) for _, _, _, vel, *_ in c.shots]
        rows['launch_height'] = [round(pos[1], 4) for _, _, pos, *_ in c.shots]
        rows['seconds'] = [at for _, _, _, _, at, _ in c.shots]
        rows['hits'] = [[k, cause == blaze, any(shot[0] == direct for shot in c.shots)] for k, cause, direct in c.hits]
        return rows


def main():
    parser = ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--reference', action='store_true')
    source.add_argument('--host')
    parser.add_argument('--trace', action='store_true')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not __debug__ or (args.workers and not args.host):
        parser.error('Use assertions. --workers requires --host.')
    if not args.reference and (not args.host.strip() or args.host.startswith('-')):
        parser.error('Invalid host')
    kind = 'java' if args.reference else 'arm64'
    binary = digest(REPORT.parent / 'bam-arm64') if args.host else None
    REPORT.mkdir(parents=True, exist_ok=True)
    path = REPORT / f'blazes-{kind}.json'
    pending = path.with_suffix('.pending')
    pending.write_text('Incomplete blaze check\n')
    with path.with_suffix('.txt').open('w') if args.trace else nullcontext() as log:
        if args.reference:
            with vanilla(distance=2) as (endpoint, console):
                rows = capture(endpoint, console, log)
        else:
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
            with fixture(ssh, full=True) as work:
                write_test_operator(ssh, work[0])
                with candidate(args.host, 'vanilla', 4, 2, full=True, reuse=work, workers=args.workers) as endpoint:
                    rows = capture(endpoint, None, log)
            require(binary == digest(REPORT.parent / 'bam-arm64'), 'ARM binary changed')
    summary = dict(endpoint=kind, source=BUNDLE_DIGEST, binary=binary, rows=rows)
    pending.write_text(json.dumps(summary, indent=2) + '\n')
    pending.replace(path)
    print(json.dumps(summary, indent=2))
    if args.check:
        require(rows['distant'] == rows['spectator'] == 0 and len(rows['spawned']) == 1, 'Spawner activation')
        require(tuple(rows['spawned'][0]) == (10.5, 154., 8.5) and rows['spawn_fx'] == 1 and rows['timer_reset'],
                'Fixed spawn location and feedback')
        require(rows['shots'] == rows['launch_fx'] == 3 and rows['charge'] == [True, False], 'Opening volley')
        require(all(abs(speed - .1) < .001 for speed in rows['launch_speed']), 'Initial projectile speed')
        require(all(rows[k] == [True] * 3 for k in ('owners', 'while_charged', 'toward_player', 'fire_flags', 'accelerating')), 'Projectile state')


if __name__ == '__main__':
    main()
