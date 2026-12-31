#!/usr/bin/env python3
"""Record actual fortress starts, block entities and a 7 by 7 Nether view on Java."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import struct

from anvil import _registries, read_record
from beichen import REPORT
from beichen_columns import registry_map, sample
from beichen_dimension_columns import block_names
from beichen_dimensions import NETHER, Visitor, decode
from beichen_reference import read_capture, write_capture
from protocol import window
from reference import BUNDLE_DIGEST, digest, vanilla


ROOT = 'minecraft:fortress'


def saved(folder, positions):
    region = folder / 'dimensions/minecraft/the_nether/region'
    roots = set()
    owned = {}
    blocks = {}
    for x, z in sorted(positions):
        record = read_record(region, x, z)
        assert record is not None and record['status'] == 'minecraft:full'
        refs = record['structures']['References'].get(ROOT, b'')
        for rz, rx in struct.iter_unpack('>ii', refs):
            assert abs(rx-x) <= 8 and abs(rz-z) <= 8
            roots.add((rx, rz))
        for be in record.get('block_entities', []):
            p = be['x'], be['y'], be['z']
            if be['id'] == 'minecraft:chest':
                blocks[p] = [be['id'], be.get('LootTable'), be.get('LootTableSeed')]
            if be['id'] == 'minecraft:mob_spawner':
                blocks[p] = [be['id'], be.get('SpawnData', {}).get('entity', {}).get('id')]
    for x, z in sorted(roots):
        record = read_record(region, x, z)
        start = record['structures']['starts'][ROOT]
        assert (start['ChunkX'], start['ChunkZ']) == (x, z)
        parts = []
        for part in start['Children']:
            fields = {k: v for k, v in part.items() if isinstance(v, (str, int))}
            fields['box'] = struct.unpack('>6i', part['BB'])
            parts.append(fields)
        owned[x, z] = parts
    return owned, blocks


def capture(seed, center, label):
    result = dict(seed=seed, center=center)

    def on_saved(folder):
        result['roots'], result['entities'] = saved(folder, window(center, 2))
        assert result['roots'], 'Choose a view near a Nether fortress'

    with vanilla(seed=seed, distance=3, on_saved=on_saved) as (address, console):
        with closing(Visitor(address, None)) as c:
            c.login()
            c.phase('start')
            area = c.visit((NETHER, 16*center[0]+8, 160, 16*center[1]+8), console)
            assert area['center'] == center and len(area['packets']) == 49
            result['packets'] = area['packets']
            result['names'] = c.tables['minecraft:worldgen/biome']
    print('Starts', {p: len(parts) for p, parts in result['roots'].items()}, 'block entities', result['entities'])
    write_capture(label, result)


def compare(label, exe, strict, both_orders, check_arm, check_marked):
    result = read_capture(label)
    name = block_names()
    java = result['packets']
    assert java.keys() == window(result['center'], 2)
    before = digest(exe)
    with TemporaryDirectory(dir=REPORT) as folder:
        def trial(keys, prefix):
            return sample(exe, keys, Path(folder), prefix, world='the_nether', seed=result['seed'])
        native = trial(sorted(java), 'fortress')
        if both_orders:
            alternate = trial(sorted(java, reverse=True), 'reverse')
            assert native == alternate, 'Reversed generation changed the Nether payload'
    assert before == digest(exe)
    server = None
    if check_arm:
        live = read_capture(label+'-arm64')
        server = live['binary']
        assert server == digest(REPORT.parent/'bam-arm64')
        assert live['center'] == result['center'] and java.keys() == live['packets'].keys()
        by_number = {index: key for key, index in _registries()[1].items()}
        names = {k: by_number[v] for k, v in registry_map().items()}
        for cp in java:
            assert decode(native[cp], names, 16) == decode(live['packets'][cp], live['names'], 16), cp
        print('Identical ARM and desktop states, biomes and heights', len(java), 'columns')

    box_map = {}
    for parts in result['roots'].values():
        for part in parts:
            x0, y0, z0, x1, y1, z1 = part['box']
            for x in range(x0, x1+1):
                for z in range(z0, z1+1):
                    if (x//16, z//16) not in java:
                        continue
                    for y in range(y0, y1+1):
                        box_map[x, y, z] = part['id']
    misses, parts = Counter(), Counter()
    watched = {'nether_bricks', 'nether_brick_stairs', 'nether_brick_fence',
               'nether_wart', 'chest', 'spawner'}
    exact = marked = marked_errors = errors = total = inside = 0
    first = []
    for key, packet in java.items():
        a = decode(packet, result['names'], 16)[0]
        b = decode(native[key], range(65536), 16)[0]
        total += len(a)
        for i, (u, v) in enumerate(zip(a, b, strict=True)):
            p = key[0]*16+(i&15), i//256, key[1]*16+(i//16&15)
            part = box_map.get(p)
            if part is not None:
                inside += 1
                exact += u == v
            if u == v:
                if u and name(u) in watched:
                    marked += 1
                continue
            errors += 1
            au, bv = name(u), name(v)
            if au in watched or bv in watched:
                marked += 1
                marked_errors += 1
            if part is not None or au in watched or bv in watched:
                misses[au+' / '+bv] += 1
                parts[part or 'outside'] += 1
                if len(first) < 12:
                    first.append([p, part, u, v, au, bv])
    summary = dict(seed=result['seed'], center=result['center'], executable=digest(exe), bundle=BUNDLE_DIGEST,
                   roots={str(p): len(v) for p, v in result['roots'].items()}, total=total, differences=errors,
                   inside=inside, exact=exact, marked=marked, marked_errors=marked_errors,
                   parts=parts, causes=dict(misses.most_common(16)), first=first,
                   both_orders=both_orders, arm64=server)
    (REPORT / f'{label}.json').write_text(json.dumps(summary, indent=2)+'\n')
    print({k: v for k, v in summary.items() if k not in ('first', 'executable', 'bundle')})
    assert inside > 0 and marked > 0
    if strict:
        assert inside == exact and marked_errors == 0, first
    if check_marked:
        assert marked_errors == 0, (misses, first)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--reference', action='store_true')
    parser.add_argument('--compare', action='store_true')
    parser.add_argument('--check', action='store_true', help='Check every cell in every bounding box')
    parser.add_argument('--check-marked', action='store_true', help='Check all fortress-specific block states')
    parser.add_argument('--check-arm', action='store_true', help='Compare the center recorded by the ARM loot test')
    parser.add_argument('--both-orders', action='store_true')
    parser.add_argument('--seed', type=int, default=34)
    parser.add_argument('--center', type=int, nargs=2, default=(-1, -1))
    parser.add_argument('--exe', type=Path, default=REPORT / 'bam_columns-amd64')
    args = parser.parse_args()
    compare_now = args.compare or args.check or args.check_marked or args.check_arm or args.both_orders
    if not __debug__ or not (args.reference or compare_now):
        parser.error('Choose --reference, --compare or --check with assertions enabled')
    label = f'fortress-{args.seed}-{args.center[0]}-{args.center[1]}'
    if args.reference:
        capture(args.seed, tuple(args.center), label)
    if compare_now:
        compare(label, args.exe.resolve(strict=True), args.check, args.both_orders, args.check_arm, args.check_marked)
