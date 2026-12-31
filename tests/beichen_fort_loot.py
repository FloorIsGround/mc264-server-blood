#!/usr/bin/env python3
"""Follow one actual Nether fortress from creation through two clean restarts."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess

from anvil import read_record
from beichen import REPORT, candidate, fixture
from beichen_dimension_route import Reader
from beichen_dimensions import HOME, NETHER, decode
from beichen_features import Explorer, key, spawner_name, wire_records
from beichen_reference import read_capture, write_capture, write_test_operator
from protocol import window
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla_restarts


CENTER = (-4, -10)
CAGES = [(-50, 70, -118)]
BOXES = [(-37, 53, -169), (-27, 60, -184)]
CONTROL = 'fortress-34--4--10'


class Guest(Reader):
    await_packet = Explorer.await_packet
    open_chest = Explorer.open_chest

    def __init__(self, addr, trace):
        super().__init__(addr, trace)
        self.events_seen = []

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play' and kind in (5, 14, 19, 61, 125):
            self.events_seen.append((kind, data))
        return kind, data

    def stage(self, server, first):
        self.login()
        self.phase('login')
        if self.world == HOME:
            assert first, 'Lost saved dimension'
            self.visit((NETHER, CENTER[0]*16+8, 160, CENTER[1]*16+8), server)
        assert self.world == NETHER and not self.waiting_loaded
        assert self.loaded.keys() == window(self.center, 2)
        if first:
            assert self.center == CENTER
            self.entities()

    def entities(self):
        expected = read_capture(CONTROL)
        for pos in CAGES + BOXES:
            x, y, z = pos
            reference = expected['packets'][key(pos)]
            packet = self.loaded[key(pos)]
            state = (y*256 + (z%16)*16 + x%16)
            before = decode(reference, expected['names'], 16)[0][state]
            current = decode(packet, self.tables['minecraft:worldgen/biome'], 16)[0][state]
            assert before == current, (pos, before, current)
            records = wire_records(packet)
            assert pos in records, (pos, records.keys())
            kind, tag = records[pos]
            if pos in CAGES:
                assert kind == 9 and spawner_name(tag) == 'minecraft:blaze'
            else:
                assert kind == 1 and 'LootTableSeed' not in tag and 'Items' not in tag
        print('Verified newly generated chest and spawner packets', flush=True)

    def inspect(self, console, offset):
        replies = []
        for i, pos in enumerate(BOXES):
            x, y, z = pos
            goal = (x - .5, float(y), z + .5)
            request = f'tp {PROBE} {goal[0]} {y} {goal[2]}'
            if console is None:
                self.issue(request)
            else:
                console(f'execute in {NETHER} run {request}')
            self.phase('fortress chest', ((x-1)//16, z//16), goal)
            assert self.world == NETHER
            first = self.open_chest(pos, offset+2*i)
            assert self.open_chest(pos, offset+2*i+1) == first, ('changed on reopen', pos)
            replies.append(first)
        return replies


def saved_entities(region, opened):
    expected = read_capture(CONTROL)['entities']
    found = {}
    for cp in set(map(key, BOXES + CAGES)):
        record = read_record(region, *cp)
        assert record and record['status'] == 'minecraft:full', cp
        for be in record.get('block_entities', []):
            pos = tuple(be[k] for k in 'xyz')
            if pos not in expected:
                continue
            assert pos not in found and expected[pos][0] == be['id']
            if pos in CAGES:
                assert spawner_name(be) == expected[pos][1]
                found[pos] = spawner_name(be)
            elif not opened:
                assert [be.get('LootTable'), be.get('LootTableSeed')] == expected[pos][1:], (pos, be)
                found[pos] = be['LootTableSeed']
            else:
                assert 'LootTable' not in be and 'LootTableSeed' not in be
                slots = sorted(be.get('Items', []), key=lambda i: i['Slot'])
                assert slots and len(set(e['Slot'] for e in slots)) == len(slots)
                assert all(0 <= e['Slot'] < 27 for e in slots)
                found[pos] = slots
    assert set(found) == set(CAGES + BOXES), (opened, set(found))
    print('Closed save', 'opened' if opened else 'sealed', [len(found[p]) if opened else found[p] for p in BOXES])
    return [found[p] for p in BOXES]


def remote_entities(ssh, world, opened):
    with TemporaryDirectory(dir=REPORT) as work:
        path = Path(work) / 'r.-1.-1.mca'
        with path.open('wb') as output:
            cmd = (f'cd {world}/world/dimensions/minecraft/the_nether/region && '
                   'test -f r.-1.-1.mca && test ! -L r.-1.-1.mca && '
                   'test "$(stat -c%s r.-1.-1.mca)" -le 33554432 && cat r.-1.-1.mca')
            subprocess.run([*ssh, cmd], stdout=output, check=True)
        return saved_entities(work, opened)


def run(host, check):
    binary = digest(REPORT.parent/'bam-arm64') if host else None
    label = 'arm64' if host else 'java'
    prefix = REPORT / f'fortress-loot-{label}'
    metrics = []
    views = []
    stored = []

    def stage(addr, server, index):
        with closing(Guest(addr, trace)) as c:
            c.stage(server, index == 0)
            if not index and host:
                write_capture(CONTROL+'-arm64', dict(binary=binary, center=c.center,
                              packets=dict(c.loaded), names=c.tables['minecraft:worldgen/biome']))
            if index:
                views.append(c.inspect(server, 40 * index))

    with prefix.with_suffix('.txt').open('w') as trace:
        if host:
            if host.startswith('-'):
                raise ValueError('Invalid test host')
            ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
            with fixture(ssh, full=True) as place:
                write_test_operator(ssh, place[0])
                for i in range(3):
                    metrics.append({})
                    with candidate(host, 'vanilla', 4, 3, full=True, reuse=place, metrics=metrics[-1]) as addr:
                        stage(addr, None, i)
                    stored.append(remote_entities(ssh, place[0], bool(i)))
            assert binary == digest(REPORT.parent/'bam-arm64')
        else:
            with vanilla_restarts(seed=34, distance=3) as launch:
                def inspect(save):
                    folder = save / 'dimensions/minecraft/the_nether/region'
                    stored.append(saved_entities(folder, bool(stored)))
                for i in range(3):
                    with launch(on_saved=inspect) as (addr, console):
                        stage(addr, console, i)
    assert stored[1] == stored[2] and views[0] == views[1]
    result = dict(source=BUNDLE_DIGEST, binary=binary, metrics=metrics, seeds=stored[0],
                  positions=BOXES, items=views[0], slots=list(map(len, stored[1])))
    prefix.with_suffix('.json').write_text(json.dumps(result, indent=2)+'\n')
    print('Loot', result['items'])
    if host and check:
        java = json.loads((REPORT/'fortress-loot-java.json').read_text())
        for name in ('source', 'seeds', 'items', 'slots'):
            assert result[name] == java[name], (name, result[name], java[name])
    print('PASS fortress save, two inventory reopens and two fresh processes')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument('--reference', action='store_true')
    which.add_argument('--host')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not __debug__ or (args.check and not args.host):
        parser.error('Check an ARM host with assertions enabled')
    run(args.host, args.check)
