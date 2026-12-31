#!/usr/bin/env python3
"""Measure structure starts and delivered columns in closed, disposable Java worlds."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import struct
import subprocess

from anvil import _registries, read_entities, read_record
from beichen import REPORT, candidate, fixture
from beichen_columns import registry_map, sample
from beichen_data import FULL
from beichen_dimension_columns import block_names
from beichen_dimensions import Visitor, NETHER, HOME, END, decode
from beichen_reference import read_capture, write_capture, write_test_operator
from protocol import window
from reference import BUNDLE_DIGEST, digest, vanilla


AREAS = {
    'village-plains': (34, HOME, 1, -27),
    'village-snowy': (34, HOME, 3, 45),
    'village-taiga': (34, HOME, 83, -12),
    'warped': (34, NETHER, 24, -8),
    'soul': (34, NETHER, -1, -1),
    'bone': (-903298721, NETHER, -32, 30),
    'valley': (34, NETHER, -4, -10),
    'fort-east': (1, NETHER, 44, 7),
    'fort-west': (-903298721, NETHER, -20, 40),
    'treasure': (1, NETHER, 13, 1),
    'housing': (34, NETHER, 11, 9),
    'stables': (-903298721, NETHER, 0, 35),
    'bridge': (34, NETHER, 17, 27),
    'basalt': (481516234200017, NETHER, 55, 34),
}
WATCH = {
    'nether_fossil': {'bone_block', 'dried_ghast'},
    'bastion_remnant': {'chiseled_polished_blackstone', 'polished_blackstone_bricks',
                        'cracked_polished_blackstone_bricks', 'polished_blackstone_brick_stairs',
                        'polished_blackstone_brick_slab', 'polished_blackstone_brick_wall',
                        'polished_blackstone_stairs', 'polished_blackstone', 'gilded_blackstone',
                        'gold_block', 'blackstone_stairs', 'blackstone_slab', 'blackstone_wall'},
    'container': {'chest'},
    'ancient_debris': {'ancient_debris'},
    'fortress': {'nether_brick_fence', 'nether_bricks', 'nether_brick_stairs', 'nether_wart', 'spawner'},
}


def inspect(folder, world, positions, markers, *, reference=True):
    region = folder / 'dimensions' / 'minecraft' / world.split(':')[1] / 'region'
    refs = set()
    for cp in sorted(positions):
        data = read_record(region, *cp)
        if data is None and not reference:
            continue
        assert data and data['status'] == 'minecraft:full', cp
        for block in data.get('block_entities', []):
            pos = tuple(block[axis] for axis in 'xyz')
            if block['id'] == 'minecraft:chest':
                markers[pos] = [block['id'], block.get('LootTable'), block.get('LootTableSeed')]
            if block['id'] == 'minecraft:mob_spawner':
                mob = block.get('SpawnData', {}).get('entity', {}).get('id')
                markers[pos] = [block['id'], mob]
        if not reference:
            continue
        for name, keys in data['structures']['References'].items():
            for z, x in struct.iter_unpack('>ii', keys):
                assert abs(cp[0]-x) <= 8 and abs(cp[1]-z) <= 8
                refs.add((name, x, z))
    records = []
    for name, x, z in sorted(refs):
        origin = read_record(region, x, z)
        start = origin['structures']['starts'][name]
        assert (start['ChunkX'], start['ChunkZ']) == (x, z)
        parts = []
        for p in start['Children']:
            fields = {k: v for k, v in p.items() if isinstance(v, (str, int, float))}
            fields['box'] = struct.unpack('>6i', p['BB'])
            if 'pool_element' in p:
                choice = p['pool_element']
                fields['template'] = choice.get('location')
                fields['rules'] = choice.get('processors') if type(choice.get('processors')) is str else None
            parts.append(fields)
        records.append(dict(kind=name, x=x, z=z, parts=parts))
    return records


def capture(address, console, result, trace):
    x, z = result['center']
    world = result['world']
    with closing(Visitor(address, trace)) as c:
        c.login()
        c.phase('start')
        if world == HOME:
            c.visit((END, 100, 154, 0), console)
        view = c.visit((world, 16*x+8, 160, 16*z+8), console)
        assert not c.waiting_loaded and view['center'] == (x, z)
        assert view['packets'].keys() == window((x, z), 2)
        result.update(packets=view['packets'], names=c.tables['minecraft:worldgen/biome'])
        if world == HOME:
            # A real move retriggers entity range checks after the view fills.
            c.move(16*x+8.625, 160., 16*z+8.5)
            c.phase('settle', (x, z))


def read_closed(ssh, scratch, result):
    positions = window(result['center'], 2)
    world = result['world']
    assert world in (NETHER, HOME, END)
    stem = 'dimensions/minecraft/' + world.split(':')[1]
    # The private process has exited. Pull only the region files touching
    # this view, with neither recursive transfers nor symlink traversal.
    with TemporaryDirectory(dir=REPORT) as work:
        for kind in ('entities', 'region'):
            local = Path(work) / stem / kind
            local.mkdir(parents=True)
            for rx, rz in sorted({(cx//32, cz//32) for cx, cz in positions}):
                name = f'r.{rx}.{rz}.mca'
                path = f'{stem}/{kind}/{name}'
                cmd = (f'set -eu; cd {scratch}/world; test ! -L {stem}; test ! -L {stem}/{kind}; '
                       f'test ! -L {path}; test -e {path} || exit 0; test -f {path}; '
                       f'test "$(stat -c%s {path})" -le 33554432; cat {path}')
                data = subprocess.check_output([*ssh, cmd], timeout=45)
                if data:
                    (local/name).write_bytes(data)
        result['markers'] = {}
        inspect(Path(work), world, positions, result['markers'], reference=False)
        actors = Path(work)/stem/'entities'
        result['entities'] = [entry for cp in sorted(positions)
                              for entry in read_entities(actors, *cp)]
        print('Closed', len(result['markers']), 'markers', len(result['entities']), 'entities')


def record_arm(key, host):
    seed, world, x, z = AREAS[key]
    exe = REPORT.parent / 'bam-arm64'
    result = dict(seed=seed, world=world, center=(x, z), binary=digest(exe))
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    with fixture(ssh, full=True) as folder:
        write_test_operator(ssh, folder[0])
        with candidate(host, 'vanilla', 4, 3, full=True, reuse=folder, simulation=3,
                       seed=seed) as address:
            with (REPORT/f'area-{key}-arm64.txt').open('w') as trace:
                capture(address, None, result, trace)
        read_closed(ssh, folder[0], result)
    assert result['binary'] == digest(exe)
    write_capture(f'area-{key}-arm64', result)


def reference(key):
    seed, world, x, z = AREAS[key]
    result = dict(seed=seed, world=world, center=(x, z))

    def on_saved(folder):
        result['markers'] = {}
        entities = folder / 'dimensions' / 'minecraft' / world.split(':')[1] / 'entities'
        result['entities'] = [tag for cp in sorted(window((x, z), 2))
                              for tag in read_entities(entities, *cp)]
        result['records'] = inspect(folder, world, window((x, z), 2), result['markers'])

    with vanilla(seed=seed, distance=3, on_saved=on_saved) as (address, console):
        with (REPORT/f'area-{key}-java.txt').open('w') as trace:
            capture(address, console, result, trace)
    write_capture('area-'+key, result)
    print(key, 'starts', dict(Counter(r['kind'] for r in result['records'])),
          'markers', dict(Counter(v[1] for v in result['markers'].values())))
    for r in result['records']:
        if r['kind'] == 'minecraft:nether_fossil':
            print('fossil', r['x'], r['z'], r['parts'])


def compare(key, exe, both, expected_arm, runtime):
    data = read_capture('area-'+key)
    seed, world, x, z = AREAS[key]
    assert data['seed'] == seed and data['world'] == world and data['center'] == (x, z)
    view = data['packets']
    assert view.keys() == window((x, z), 2)
    binary = digest(exe)
    with TemporaryDirectory(dir=REPORT) as temp:
        def build(order, tag):
            return sample(exe, order, Path(temp), tag, world=world.split(':')[1], seed=seed, runtime=runtime)
        native = build(sorted(view), 'forward')
        if both:
            assert build(sorted(view, reverse=True), 'backward') == native
    assert binary == digest(exe)
    size = 24 if world == HOME else 16
    if expected_arm:
        server = read_capture(f'area-{key}-arm64')
        assert server['binary'] == expected_arm
        assert all(server[k] == data[k] for k in ('seed', 'world', 'center'))
        assert server['packets'].keys() == view.keys()
        by_number = {n: k for k, n in _registries()[1].items()}
        names = {src: by_number[dst] for src, dst in registry_map().items()}
        for cp in sorted(view):
            first = decode(native[cp], names, size)
            second = decode(server['packets'][cp], server['names'], size)
            assert first == second, (key, cp, [a == b for a, b in zip(first, second, strict=True)])
        print(key, 'ARM and desktop identical across', len(view), 'columns')
    low = -64 if world == HOME else 0
    name = block_names()
    watched = {block: k for k, names in WATCH.items() for block in names}
    seen = {kind: dict(cells=0, java=0, native=0, errors=0, first=[]) for kind in WATCH}
    examples = Counter()
    for cp, packet in view.items():
        a = decode(packet, data['names'], size)[0]
        b = decode(native[cp], range(65536), size)[0]
        for i, (u, v) in enumerate(zip(a, b, strict=True)):
            if not (u or v):
                continue
            expected = name(u)
            actual = name(v) if u != v else expected
            if u != v:
                examples[expected+' / '+actual] += 1
            if expected not in watched and actual not in watched:
                continue
            for kind in {watched.get(expected), watched.get(actual)} - {None}:
                row = seen[kind]
                row['cells'] += 1
                row['java'] += expected in WATCH[kind]
                row['native'] += actual in WATCH[kind]
                if u != v:
                    row['errors'] += 1
                    if len(row['first']) < 8:
                        p = cp[0]*16+(i&15), low+i//256, cp[1]*16+(i//16&15)
                        row['first'].append([p, expected, actual, u, v])
    report = dict(key=key, seed=seed, world=world, x=x, z=z, exe=binary, bundle=BUNDLE_DIGEST,
                  arm64=expected_arm, both_orders=both, structures=seen,
                  errors=examples.total(), causes=dict(examples.most_common(20)))
    (REPORT / f'area-{key}.json').write_text(json.dumps(report, indent=2)+'\n')
    print(key, report['errors'], 'changes', {k: (v['cells'], v['errors']) for k, v in seen.items()})
    ore = seen['ancient_debris']
    print(key, 'ancient debris java/native/exact', ore['java'], ore['native'], ore['cells'] - ore['errors'])
    return seen


if __name__ == '__main__':
    opts = ArgumentParser(description=__doc__)
    opts.add_argument('--reference', action='store_true')
    opts.add_argument('--compare', action='store_true')
    opts.add_argument('--host', help='Record fresh ARM worlds through the private tunnel')
    opts.add_argument('--check-arm', action='store_true', help='Require ARM and desktop terrain to agree')
    opts.add_argument('--server-exe', type=Path, default=REPORT.parent/'bam-arm64')
    opts.add_argument('--check', choices=WATCH)
    opts.add_argument('--both-orders', action='store_true')
    opts.add_argument('--check-saves', action='store_true',
                      help='Compare raw chest table seeds and spawner targets from closed worlds')
    opts.add_argument('--exe', type=Path, default=REPORT/'bam_columns-amd64')
    opts.add_argument('--runtime', type=Path, default=FULL, help='Local generator data directory')
    opts.add_argument('areas', choices=AREAS, nargs='+')
    args = opts.parse_args()
    if args.host is not None and (not args.host or args.host.startswith('-')):
        opts.error('Invalid SSH host')
    comparing = args.compare or args.check or args.check_arm
    if args.check_saves and not args.check_arm:
        opts.error('--check-saves requires --check-arm')
    if not __debug__ or not (args.reference or args.host or comparing):
        opts.error('Choose a mode with assertions enabled')
    server = digest(args.server_exe.resolve(strict=True)) if args.check_arm else None
    results = []
    for key in args.areas:
        if args.reference:
            reference(key)
        if args.host:
            record_arm(key, args.host)
        if comparing:
            results.append(compare(key, args.exe.resolve(strict=True), args.both_orders, server,
                                   args.runtime.resolve(strict=True)))
        if args.check_saves:
            closed = read_capture(f'area-{key}-arm64')['markers']
            official = read_capture(f'area-{key}')['markers']
            differences = [(where, official.get(where), closed.get(where))
                           for where in sorted(official.keys() | closed.keys())
                           if official.get(where) != closed.get(where)]
            print(key, 'saved markers', len(closed), 'differences', len(differences))
            assert not differences, differences[:10]
    if args.check:
        if args.check == 'ancient_debris':
            assert all(row[args.check]['java'] for row in results), 'Missing Java debris control'
        assert sum(row[args.check]['cells'] for row in results)
        assert all(not row[args.check]['errors'] for row in results)
