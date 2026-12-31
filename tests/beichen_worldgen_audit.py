#!/usr/bin/env python3
"""Compare generated columns against 26.4.1 client packets for seed 34."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from anvil import _registries
from beichen import REPORT
from beichen_data import FULL
from beichen_columns import registry_map, sample
from beichen_dimension_columns import block_names
from beichen_dimensions import Visitor, HOME, END, NETHER, decode
from beichen_reference import read_capture, write_capture
from protocol import window
from reference import BUNDLE_DIGEST, digest, vanilla


# First seven centers selected with the reference server's locate biome at
# (0, -16, 0). Each sample is a whole vertical view, including other biomes.
SITES = {
    'ice_caves': (2, 2), 'sulfur_caves': (-22, -14), 'deep_dark': (40, 28),
    'lush_caves': (-40, 38), 'dripstone_caves': (-4, -16),
    'mangrove_swamp': (-78, -74), 'pale_garden': (90, -28),
    'spruce': (67, -92), 'jungle': (53, 195), 'iceberg': (-30, 41),
    'plains_village': (1, -27), 'snowy_village': (3, 45),
}
TAG = 'java-779-terrain-sites'


def capture():
    sites = {}
    with vanilla(distance=3) as (address, console), closing(Visitor(address, None)) as c:
        c.login()
        c.phase('spawn')
        sites['nether'] = c.visit((NETHER, -1, 154, -1), console)
        for label, (x, z) in SITES.items():
            end = c.visit((END, 100, 154, 0), console)
            sites.setdefault('end', end)
            sites[label] = c.visit((HOME, x*16+8, 160, z*16+8), console)
            assert sites[label]['packets'].keys() == window((x, z), 2)
        names = c.tables['minecraft:worldgen/biome']
    write_capture(TAG, dict(seed=34, sites=sites, names=names))


def compare(label, site, java_names, native, native_names):
    count = 16 if label in ('nether', 'end') else 24
    registry, _ = _registries()
    air = {registry['minecraft:'+k][1] for k in ('air', 'cave_air', 'void_air')}
    name = block_names()
    sizes, left, right, both, errors, habitats = (Counter() for _ in range(6))
    for key, raw in site['packets'].items():
        a, ab, ah = decode(raw, java_names, count)
        b, bb, bh = decode(native[key], native_names, count)
        assert len(a) == len(ab) == len(b) == len(bb) == 4096*count
        sizes['chunks'] += 1
        sizes['exact_chunks'] += a == b
        sizes['exact_biome_chunks'] += ab == bb
        sizes['cells'] += len(a)
        sizes['exact_heights'] += sum(j == k for j, k in zip(ah, bh, strict=True))
        sizes['absolute_height_error'] += sum(abs(j-k) for j, k in zip(ah, bh, strict=True))
        habitats.update(ab)
        left.update(a)
        right.update(b)
        for j, k in zip(a, b, strict=True):
            if j != k:
                errors[j, k] += 1
        if ab != bb:
            sizes['biome_mismatches'] += sum(j != k for j, k in zip(ab, bb, strict=True))
    for state, total in left.items():
        both[state] = total
    pairs = Counter()
    for (j, k), n in errors.items():
        both[j] -= n
        pairs[name(j), name(k)] += n
    exact = sum(n for k, n in both.items() if k not in air)
    occupied = exact + sum(n for (j, k), n in errors.items() if j not in air or k not in air)
    assert sum(both.values()) + sum(errors.values()) == sizes['cells']
    # Group by block identifier for readability, but require all properties
    # and the exact same coordinates for the overlap column.
    blocks = {}
    for i, histogram in enumerate((left, right, both)):
        for state, total in histogram.items():
            blocks.setdefault(name(state), [0, 0, 0])[i] += total
    assert all(0 <= n <= min(j, k) for j, k, n in blocks.values())
    return dict(center=site['center'], **sizes, occupied_union=occupied, occupied_matches=exact,
                occupied_percent=round(100*exact/occupied, 4), differences=sum(errors.values()),
                height_mae=round(sizes['absolute_height_error']/(256*sizes['chunks']), 4),
                top_differences=[[j, k, n] for (j, k), n in pairs.most_common(24)],
                java_biomes=habitats, blocks=blocks)


def audit(exe, runtime, stateless):
    data = read_capture(TAG)
    assert data['seed'] == 34 and set(data['sites']) == set(SITES) | {'nether', 'end'}
    by_number = {index: name for name, index in _registries()[1].items()}
    names = {idx: by_number[code] for idx, code in registry_map().items()}
    result = dict(seed=34, binary=digest(exe), bundle=BUNDLE_DIGEST, stateless=stateless,
                  block_columns=['java', 'native', 'exact_state_and_position'], sites={})
    with TemporaryDirectory(dir=REPORT) as tmp:
        for label, site in data['sites'].items():
            if label in SITES:
                assert SITES[label] == site['center']
            assert site['packets'].keys() == window(site['center'], 2)
            world = {'nether': 'the_nether', 'end': 'the_end'}.get(label, 'overworld')
            native = sample(exe, sorted(site['packets']), Path(tmp), label, world=world, runtime=runtime,
                            center=None if stateless else site['center'])
            row = compare(label, site, data['names'], native, names)
            result['sites'][label] = row
            print(label, 'occupied %', row['occupied_percent'], 'exact chunks', row['exact_chunks'],
                  'exact biomes', row['exact_biome_chunks'], 'height MAE', row['height_mae'], flush=True)
    assert result['binary'] == digest(exe)
    return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, default=FULL)
    parser.add_argument('--stateless', action='store_true')
    parser.add_argument('--reference', action='store_true', help='Capture new stock client packets on loopback')
    parser.add_argument('--exe', type=Path, default=REPORT/'bam_columns-amd64')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or args.output.exists():
        parser.error('Enable assertions and use a new file')
    if args.reference:
        capture()
    report = audit(args.exe.resolve(strict=True), args.runtime.resolve(strict=True), args.stateless)
    with args.output.open('x') as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write('\n')
