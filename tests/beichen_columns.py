#!/usr/bin/env python3
"""Compare bare generated terrain with Java in two coordinate orders."""
from argparse import ArgumentParser
from array import array
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import re
import struct
import subprocess

from anvil import _registries
from beichen import REPORT
from beichen_data import FULL
from beichen_streamed import radial
from compare_columns import compare_records
from protocol import window
from reference import ROOT, digest
from terrain_report import column


def registry_map():
    registry = _registries()[1]
    palette = ROOT / 'engine/pkg/xb_worldgen/palette.blood'
    body = palette.read_text().split('pub fn biome_name_from_id', 1)[1].split('\n}', 1)[0]
    pairs = re.findall(r'(\d+)u32 => "(minecraft:[^"]+)"', body)
    mapping = {int(key): registry[name] for key, name in pairs}
    assert set(mapping.values()) == set(registry.values())
    return mapping


def sample(exe, coordinates, folder, name, *, world='overworld', seed=34, runtime=FULL, center=None, order="pool"):
    if order not in ('pool', 'wave', 'jump') or (order != 'pool' and center is None):
        raise ValueError('Supply a center for a wave or jump')
    if center is not None:
        coordinates = radial(coordinates, center)
        if order != 'pool':
            assert coordinates[0] == center and len(set(coordinates)) == len(coordinates)
    keys = folder / f'{name}.keys'
    keys.write_bytes(b''.join(struct.pack('>ii', x, z) for x, z in coordinates))
    out = folder / f'{name}.bin'
    if world not in ('overworld', 'the_nether', 'the_end'):
        raise ValueError('Unknown dimension')
    extra = [] if world == 'overworld' else [world]
    if center is not None:
        extra = [world, order]
    subprocess.run(['nice', '-n', '18', exe, runtime, str(seed), keys, out, *extra],
                   env=dict(os.environ, BLOOD_THREADS='1' if center is None else '4'), check=True, cwd=folder, timeout=420)
    values = {}
    with out.open('rb') as stream:
        for key in coordinates:
            length, = struct.unpack('>I', stream.read(4))
            assert 0 < length < 2097152
            packet = stream.read(length)
            assert len(packet) == length
            actual = struct.unpack_from('>ii', packet)
            if order == 'pool':
                assert actual == key
            else:
                key = actual
                assert key not in values
            if key in values:
                assert values[key] == packet, ('inconsistent duplicate', key)
            values[key] = packet
        assert not stream.read()
    if order != 'pool':
        assert next(iter(values)) == center and values.keys() == set(coordinates)
    return values


def fingerprints(values, mapping):
    result = {}
    for key, raw in values.items():
        col = column(raw, mapping)
        h = sha256(array('H', col['states']).tobytes())
        h.update(bytes(col['biomes']))
        result[key] = h.hexdigest()
    return result


def check(args):
    main = sorted(window((-1, 0), 2))
    other = [(x, z) for x in (-10, -7, -5, 5, 7, 10) for z in (-8, -4, 5, 9)]
    keys = main + other if args.holdout else main
    if args.all:
        keys = [(x, z) for z in range(-10, 11) for x in range(-10, 11)]
    exe = args.exe.resolve(strict=True)
    mapping = registry_map()
    with TemporaryDirectory(dir=REPORT) as scratch:
        result = sample(exe, keys, Path(scratch), 'forward')
        if args.both_orders:
            back = sample(exe, list(reversed(keys)), Path(scratch), 'backward')
            if result != back:
                a, b = fingerprints(result, mapping), fingerprints(back, mapping)
                different = [k for k in a if a[k] != b[k]]
                assert not different, ('different output in reverse order', different[:6], len(different))
        def compare(which):
            return compare_records((key, column(result[key], mapping)) for key in which)
        report = dict(binary=digest(exe), seed=34, total=len(keys), both_orders=args.both_orders,
                      opening=compare(main), terrain=compare(keys))
        if args.holdout or args.all:
            report['holdout'] = compare(other)
        if args.expect_biomes:
            assert report['terrain']['exact_biome_chunks'] == len(keys), report
        return report


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, default=REPORT / 'bam_columns-amd64')
    parser.add_argument('--holdout', action='store_true')
    parser.add_argument('--both-orders', action='store_true')
    parser.add_argument('--all', action='store_true', help='Check all 441 full columns of the reference region')
    parser.add_argument('--expect-biomes', action='store_true')
    args = parser.parse_args()
    print(json.dumps(check(args), indent=2))
