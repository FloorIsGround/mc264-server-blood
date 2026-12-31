#!/usr/bin/env python3
"""Score independent generation and compare the relative order of overlapping decorators."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import struct
import zlib

from anvil import _registries
from bam_decoration_views import CENTERS
from bam_parity import stats, volume
from bam_schedule import admission
from beichen import REPORT
from beichen_columns import registry_map, sample
from beichen_data import FULL
from beichen_dimensions import HOME
from beichen_generation_trace import key, read_view
from beichen_streamed import radial
from protocol import window
from reference import BUNDLE_DIGEST, digest


def event_number(path):
    # Compressed streams can begin with a long coding table.
    decoder = zlib.decompressobj()
    header = bytearray()
    with path.open('rb') as f:
        while len(header) < 4:
            data = f.read(4096)
            if not data:
                raise ValueError(f'Incomplete event header in {path}')
            header += decoder.decompress(data, 4-len(header))
    return struct.unpack('>I', header)[0]


def compare_order(first, second):
    # Exchanging disjoint 3x3 decorators cannot directly change their writes.
    assert len(first) == len(set(first)) == len(second) and set(first) == set(second)
    a = {p:i for i,p in enumerate(first)}
    b = {p:i for i,p in enumerate(second)}
    pairs = inversions = 0
    for p in a:
        for i,j in product(range(-2,3), repeat=2):
            q = p[0]+i, p[1]+j
            if q in a and a[p] < a[q]:
                pairs += 1
                inversions += b[p] > b[q]
    return Counter(pairs=pairs, inversions=inversions)


def starts(root):
    lines = (root/'starts.txt').read_text().splitlines()
    assert lines and len(lines) == len(set(lines))
    return {s:i for i,s in enumerate(lines)}


def cases(a, b, jumps):
    if jumps:
        for x,z in CENTERS:
            yield f'{x},{z}', a, b, HOME, (x,z)
    else:
        plan = json.loads((a/'targets.json').read_bytes())
        assert plan == json.loads((b/'targets.json').read_bytes())
        for title,(folder,dim,x,z) in plan.items():
            yield title, a/folder, b/folder, dim, (x,z)


def inspect(args):
    first, second = args.references
    assert first.resolve() != second.resolve()
    traces = [starts(p) for p in args.references] if args.views else [None, None]
    blocks, biomes = _registries()
    ids = {i:k for k,i in biomes.items()}
    names = {i:ids[k] for i,k in registry_map().items()}
    air = {blocks['minecraft:'+k][1] for k in ('air','cave_air','void_air')}
    exe = args.exe.resolve(strict=True)
    data = args.runtime.resolve(strict=True)
    tags = {p.name:json.loads((p/'arm.json').read_bytes())['binary'] for p in args.arm}
    assert len(tags) == len(args.arm) and not (tags.keys() & {'java','wave','radial'})
    result = dict(bundle=BUNDLE_DIGEST, binary=digest(exe), arm=tags, sites={})
    rows = result['sites']
    with TemporaryDirectory(dir=REPORT) as folder:
        for label, a, b, dim, center in cases(first, second, args.views):
            seed, lookup, ref = read_view(b, dim, *center)
            assert result.setdefault('seed', seed) == seed
            keys = radial(ref['packets'], center)
            assert set(keys) == window(center, 8 if args.views else 2)
            base = admission(keys)
            orders = []
            for root, trace in zip([a,b], traces, strict=True):
                def stamp(p):
                    name = key(dim, *p)
                    return trace[name] if trace else event_number(root/(name+'.events'))
                stamps = {p:stamp(p) for p in base}
                assert len(set(stamps.values())) == len(base)
                orders.append(sorted(base, key=stamps.get))
            packets = sample(exe, keys, Path(folder), 'probe', seed=seed, world=dim.split(':')[-1],
                             runtime=data, center=center, order='jump' if args.views else 'wave')
            order = admission(packets)
            scores = dict(java=compare_order(*orders))
            for tag, seq in [('radial', base), ('wave', order)]:
                scores[tag] = sum((compare_order(seq,j) for j in orders), Counter())
            matches = dict(wave=volume(dim, ref, lookup, dict(packets=packets), names, air))
            for tag, root in [('java',a), *((p.name,p) for p in args.arm)]:
                other, table, site = read_view(root, dim, *center)
                assert seed == other
                matches[tag] = volume(dim, ref, lookup, site, table, air)
                if tag != 'java':
                    # The actual server has a bounded pending window and may
                    # include ticks between admitting and sending a chunk.
                    matches[tag+'_vs_probe'] = volume(dim, site, table, dict(packets=packets), names, air)
            rows[label] = dict(point=[dim,*center], order=scores, packets=matches)
            print(label, scores['radial']['inversions'], scores['wave']['inversions'],
                  {k:v['differences'] for k,v in matches.items()}, flush=True)
    assert rows and digest(exe) == result['binary']
    result['order'] = {tag:sum((r['order'][tag] for r in rows.values()), Counter()) for tag in scores}
    result['packets'] = {tag:stats([r['packets'][tag] for r in rows.values()]) for tag in matches}
    return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('references', type=Path, nargs=2, help='Two Java traversals, second is the block reference')
    parser.add_argument('--views', action='store_true', help='Use view-8 captures instead of two survey trees')
    parser.add_argument('--arm', type=Path, nargs='+', default=[], help='Additional ARM64 view-8 packet folders')
    parser.add_argument('--exe', type=Path, default=REPORT.parent/'bam-columns-amd64')
    parser.add_argument('--runtime', type=Path, default=FULL)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not __debug__ or (args.arm and not args.views) or args.output.exists():
        parser.error('Enable assertions, use --arm with --views and choose a new output file')
    report = inspect(args)
    with args.output.open('x') as f:
        json.dump(report, f, indent=2)
        f.write('\n')
    print(report['order'], report['packets'])
