#!/usr/bin/env python3
"""Inspect generated room packets, sealed seeds, opened loot, per-cell biomes and preview tools on ARM."""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import json
import struct
import subprocess

from anvil import _Nbt, read_column, read_record
from beichen import REPORT, candidate, fixture
from beichen_reference import write_test_operator
from protocol import block, read_var, string, unvar, var, window
from reference import BUNDLE_DIGEST, PROBE, Observer, digest, vanilla
from region_transport import DEFAULT
from terrain_report import column, palette
from travel import block_state, command


SHAFT = (16, -52, -80)
CENTERS = [(16, -52, -87), (133, -25, -113)]
CHESTS = [(13, -52, -88), (17, -52, -89), (132, -25, -116), (132, -25, -110)]
OPENED = CHESTS[1]


def key(pos):
    return pos[0] // 16, pos[2] // 16


def wire_records(chunk):
    cx, cz = struct.unpack('>ii', chunk[:8])
    data = BytesIO(chunk)
    data.seek(8)
    for _ in range(read_var(data.read)):
        read_var(data.read)
        data.read(8 * read_var(data.read))
    data.read(read_var(data.read))
    result = {}
    for _ in range(read_var(data.read)):
        xz, y = struct.unpack('>Bh', data.read(3))
        kind = read_var(data.read)
        pos = (cx * 16 + (xz >> 4), y, cz * 16 + (xz & 15))
        nbt = _Nbt(chunk)
        nbt.pos = data.tell()
        tag_type = nbt.number(1)
        tag = nbt.value(tag_type) if tag_type else {}
        data.seek(nbt.pos)
        assert pos not in result
        result[pos] = kind, tag
    return result


def entities_in(folder):
    result = {}
    positions = [SHAFT, *CENTERS, *CHESTS]
    for coords in sorted(set(map(key, positions))):
        root = read_record(folder, *coords)
        assert root is not None and root.get('status', root.get('Status')) == 'minecraft:full', coords
        for entity in root['block_entities']:
            pos = tuple(entity[k] for k in 'xyz')
            if pos in positions:
                assert pos not in result, pos
                result[pos] = entity
    assert set(result) == set(positions), set(positions) - set(result)
    return result


def spawner_name(tag):
    return tag['SpawnData']['entity']['id']


def inspect_save(ssh, folder, expected, opened=False):
    with TemporaryDirectory(dir=REPORT) as scratch:
        # Copy only the specified closed test region. The preview has a
        # separate world directory and is never opened by this script.
        with (Path(scratch) / 'r.0.-1.mca').open('wb') as dest:
            subprocess.run([*ssh, f'cd {folder}/world/dimensions/minecraft/overworld/region && '
                            'test -f r.0.-1.mca && test ! -L r.0.-1.mca && '
                            'test "$(stat -c%s r.0.-1.mca)" -le 33554432 && cat r.0.-1.mca'],
                           stdout=dest, check=True)
        actual = entities_in(scratch)
    for pos in [SHAFT, *CENTERS]:
        assert spawner_name(actual[pos]) == spawner_name(expected[pos]), pos
    for pos in CHESTS:
        nbt = actual[pos]
        if opened:
            assert nbt['Items'] and 'LootTable' not in nbt and 'LootTableSeed' not in nbt
            slots = [row['Slot'] for row in nbt['Items']]
            assert len(set(slots)) == len(slots) and all(0 <= s < 27 for s in slots)
        else:
            assert nbt['LootTable'] == expected[pos]['LootTable']
            assert nbt['LootTableSeed'] == expected[pos]['LootTableSeed'], pos
    print('Verified saved spawners and chests', 'after opening' if opened else 'before opening', flush=True)
    return [actual[pos].get('Items', []) for pos in CHESTS]


class Explorer(Observer):
    def __init__(self, endpoint, trace, name=PROBE, console=None):
        super().__init__(endpoint, trace)
        self.console = console
        self.name = name
        self.events_seen = []

    def hello(self, name):
        return super().hello(self.name)

    def observe(self):
        kind = super().observe()
        # A respawn announces its position before any new-world columns.
        # Visitor verifies that sequence independently, including the terrain
        # event and batch. Same-world jumps still require the landing first.
        if kind == 74 and len(self.teleports) > 1 and self.console is None and not getattr(self, 'waiting_loaded', False):
            x, _, z = self.pos
            dest = int(x // 16), int(z // 16)
            assert self.batch is None and dest in self.loaded, ('teleport before terrain', self.pos)
        return kind

    def recv(self):
        kind, data = super().recv()
        if self.state == 'play' and kind in (5, 14, 19, 61, 125):
            self.events_seen.append((kind, data))
        return kind, data

    def await_packet(self, desired, matches=lambda data: True, seconds=45):
        deadline = monotonic() + seconds
        while True:
            for i, (kind, data) in enumerate(self.events_seen):
                if kind == desired and matches(data):
                    self.events_seen.pop(i)
                    return data
            if monotonic() > deadline:
                raise AssertionError(('packet timeout', desired, self.packets[-18:]))
            self.observe()

    def issue(self, cmd):
        self.events_seen.clear()
        if self.console is None:
            command(self, cmd)
        else:
            self.console(cmd)
        self.send(13)

    def warp(self, x, y, z):
        old = self.pos
        distant = (x // 16, z // 16) not in self.loaded
        self.issue(f'tp {self.name} {x + .5} {y} {z + .5}')
        if distant and old and self.console is None:
            # Two movement frames already in flight from the previous world position.
            self.move(*old)
            self.move(old[0], old[1] - .2, old[2])
        self.phase('warp', (x // 16, z // 16), (x + .5, float(y), z + .5))
        assert self.loaded.keys() == window(self.center, 2)

    def open_chest(self, pos, sequence):
        self.events_seen.clear()
        self.send(66, b'\0' + block(*pos) + var(1) + struct.pack('>fffBB', .5, 1., .5, 0, 0) + var(sequence))
        self.send(13)
        opened = self.await_packet(61, seconds=10)
        menu, rest = unvar(opened)
        kind, _ = unvar(rest)
        assert menu and kind == 2, (menu, kind)
        body = self.await_packet(19, lambda data: unvar(data)[0] == menu)
        _, rest = unvar(body)
        _, rest = unvar(rest)
        size, items = unvar(rest)
        assert size == 63 and len(items) > 64
        self.await_packet(5, lambda data: data == var(sequence))
        self.send(19, var(menu))
        self.send(13)
        return sha256(items).hexdigest()


def open_rooms(c, start):
    # Keep the same ordering across Java, ARM and a fresh process after save.
    results = []
    for i, pos in enumerate(CHESTS):
        if i == 0 and c.pos != (16.5, -52.0, -88.5):
            c.warp(16, -52, -89)
        if i == 2:
            c.warp(134, -25, -114)
        first = c.open_chest(pos, start + 2*i)
        assert c.open_chest(pos, start + 2*i + 1) == first, ('changed on reopen', pos)
        results.append(first)
    return results


def check_packets(c, locations, expected):
    records = {k: wire_records(c.loaded[k]) for k in set(map(key, locations))}
    for pos in locations:
        x, y, z = pos
        kind, nbt = records[key(pos)][pos]
        java = read_column(DEFAULT, *key(pos))[0]
        assert block_state(c.loaded[key(pos)], *pos) == java[(y + 64)*256 + (z % 16)*16 + x % 16], pos
        if pos in CHESTS:
            assert kind == 1 and 'LootTableSeed' not in nbt and 'Items' not in nbt, (pos, kind)
        else:
            assert kind == 9 and spawner_name(nbt) == spawner_name(expected[pos]), (pos, kind)
    print('Verified wire states and block entities', len(locations), flush=True)


def preview_tools(c):
    for name, token in [('chunks', b'loaded'), ('stats', b'mc264-server-blood'), ('biome', b'minecraft:')]:
        assert string(name) in c.initial[17]
        c.issue(name)
        c.await_packet(125, lambda data: token in data, 8)
    assert string('wild') in c.initial[17] and string('spawn') in c.initial[17]
    home = c.center
    c.issue('wild')
    c.phase('creative exploration')
    assert c.pos[1] == 320 and abs(c.pos[0]) > 300 and abs(c.pos[2]) > 300
    assert c.loaded.keys() == window(c.center, 2) and c.center != home
    c.issue('spawn')
    c.phase('return to spawn')
    assert abs(c.pos[0]) < 64 and abs(c.pos[2]) < 64
    assert c.loaded.keys() == window(c.center, 2)
    print('PASS ordinary preview user commands', flush=True)


def biome_deltas(c):
    c.warp(-1, 80, -1)
    names = c.tables['minecraft:worldgen/biome']
    keys = [(-1, -1), (0, -1)]
    start = {k: column(c.loaded[k], names)['biomes'] for k in keys}
    for name, suffix in [('the_end', ''), ('desert', ' replace minecraft:the_end')]:
        c.issue('fillbiome -1 65 -1 0 65 -1 minecraft:' + name + suffix)
        data = BytesIO(c.await_packet(14, seconds=12))
        changed = set()
        for _ in range(read_var(data.read)):
            z, x = struct.unpack('>ii', data.read(8))
            k = x, z
            assert k in keys and k not in changed
            changed.add(k)
            buf = BytesIO(data.read(read_var(data.read)))
            actual = [names[i] for _ in range(24) for i in palette(buf, True)]
            assert not buf.read()
            idx = (65 + 64)*256 + 15*16 + (15 if x == -1 else 0)
            start[k][idx] = 'minecraft:' + name
            assert actual == start[k], (k, sum(a != b for a, b in zip(actual, start[k], strict=True)))
        assert not data.read() and changed == set(keys)
    return start


def reference():
    expected = entities_in(DEFAULT)
    with vanilla() as (endpoint, console), (REPORT / 'features-java.txt').open('w') as trace, closing(
            Explorer(endpoint, trace, console=console)) as c:
        c.login()
        c.phase('reference login')
        edited = biome_deltas(c)
        c.warp(16, -52, -89)
        check_packets(c, [SHAFT, CENTERS[0], *CHESTS[:2]], expected)
        c.warp(134, -25, -114)
        check_packets(c, [CENTERS[1], *CHESTS[2:]], expected)
        inventories = open_rooms(c, 31)
    contents = inventories[CHESTS.index(OPENED)]
    result = dict(source=BUNDLE_DIGEST, items_sha256=contents, chest_payloads=inventories,
                  changed_chunks=len(edited))
    (REPORT / 'features-java.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PASS Java reference, sealed dungeon wire data, per-block biome edits and reopened loot', contents)


def run(host, workers=None, tools=True, check_loot=False):
    if not host or host.startswith('-'):
        raise ValueError('Invalid SSH host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    expected = entities_in(DEFAULT)
    binary = digest(REPORT.parent / 'bam-arm64')
    sessions = []
    with fixture(ssh, full=True) as workspace, (REPORT / 'features-779.txt').open('w') as trace:
        write_test_operator(ssh, workspace[0])

        def launch():
            sessions.append({})
            return candidate(host, 'vanilla', 4, 3, full=True, reuse=workspace, metrics=sessions[-1],
                             workers=workers, workshop=tools)

        with launch() as endpoint:
            if tools:
                with closing(Explorer(endpoint, trace, 'Explorer')) as c:
                    c.login()
                    c.phase('non-operator login')
                    preview_tools(c)
            with closing(Explorer(endpoint, trace)) as c:
                c.login()
                c.phase('inspector login')
                edited = biome_deltas(c)
                c.warp(16, -52, -89)
                check_packets(c, [SHAFT, CENTERS[0], *CHESTS[:2]], expected)
                c.warp(134, -25, -114)
                check_packets(c, [CENTERS[1], *CHESTS[2:]], expected)
        inspect_save(ssh, workspace[0], expected)
        with launch() as endpoint, closing(Explorer(endpoint, trace)) as c:
            c.login()
            c.phase('saved player login')
            c.warp(-1, 80, -1)
            names = c.tables['minecraft:worldgen/biome']
            for coords, values in edited.items():
                assert column(c.loaded[coords], names)['biomes'] == values, coords
            c.warp(16, -52, -89)
            check_packets(c, [SHAFT, CENTERS[0], *CHESTS[:2]], expected)
            inventories = open_rooms(c, 31)
            contents = inventories[CHESTS.index(OPENED)]
        items = inspect_save(ssh, workspace[0], expected, True)
        with launch() as endpoint, closing(Explorer(endpoint, trace)) as c:
            c.login()
            c.phase('opened chest login')
            assert open_rooms(c, 51) == inventories
        assert items == inspect_save(ssh, workspace[0], expected, True)
    assert binary == digest(REPORT.parent / 'bam-arm64')
    summary = dict(binary=binary, workers=workers, commands=tools, spawners=3, chests=4,
                   opened_slot_count=len(items[CHESTS.index(OPENED)]), items_sha256=contents,
                   chest_payloads=inventories, occupied_slots=[len(slots) for slots in items],
                   restarts=2, sessions=sessions)
    write_summary(summary, check_loot)
    print('PASS saved room states, biome changes across X=0 and four inventories before and after restart')


def write_summary(summary, check_loot):
    recorded = REPORT / 'features-java.json'
    inventories = summary['chest_payloads']
    assert len(inventories) == len(CHESTS)
    summary.pop('matching_chests', None)
    summary.pop('loot_matches_java_packet', None)
    if recorded.is_file():
        java = json.loads(recorded.read_text())
        assert java['source'] == BUNDLE_DIGEST
        compared = java.get('chest_payloads', [])
        if len(compared) == len(CHESTS):
            summary['loot_matches_java_packet'] = compared == inventories
            summary['matching_chests'] = [i for i, item in enumerate(compared) if item == inventories[i]]
            print('Whole inventory payloads matched', len(summary['matching_chests']), '/', len(CHESTS),
                  'at', [CHESTS[i] for i in summary['matching_chests']])
    (REPORT / 'features-779.json').write_text(json.dumps(summary, indent=2) + '\n')
    if check_loot:
        assert summary.get('loot_matches_java_packet'), 'Missing or differing Java inventory recording'


def interactive(host, workers):
    if not host or host.startswith('-'):
        raise ValueError('Missing SSH host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    with fixture(ssh, full=True) as space:
        write_test_operator(ssh, space[0], 'WorkshopProbe')
        with candidate(host, 'vanilla', 4, 4, full=True, reuse=space, workers=workers or 4,
                       simulation=3, workshop=True, share_terrain=3, worker_sky=True):
            input('Press enter to end the isolated stock client check.\n')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host', nargs='?')
    parser.add_argument('--reference', action='store_true')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--no-tools', action='store_true')
    parser.add_argument('--check-loot', action='store_true', help='Require exact stock chest payload')
    parser.add_argument('--interactive', action='store_true',
                        help='Private loopback world for the stock client test profile')
    args = parser.parse_args()
    if args.reference:
        reference()
    if args.interactive:
        interactive(args.host, args.workers)
    elif args.host:
        run(args.host, args.workers, not args.no_tools, args.check_loot)
    elif args.check_loot:
        write_summary(json.loads((REPORT / 'features-779.json').read_text()), True)
    elif not args.reference:
        parser.error('Choose --reference, --check-loot or an SSH host')
