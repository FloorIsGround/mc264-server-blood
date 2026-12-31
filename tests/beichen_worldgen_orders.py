#!/usr/bin/env python3
"""Compare native generation against a fixed 26.4.1 capture and independent traversal orders."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from anvil import _registries
from beichen import REPORT
from beichen_columns import registry_map, sample
from beichen_data import FULL
from beichen_dimension_columns import block_names
from beichen_dimensions import Visitor, HOME, END, NETHER, decode
from beichen_reference import read_capture, write_capture
from beichen_worldgen_audit import TAG, SITES
from protocol import window
from reference import BUNDLE_DIGEST, digest, vanilla


# Each repeat starts a fresh world. Shifted windows are intersections,
# so keep them out of the same-center statistics by default.
REPEATS = tuple(f'repeat-{i}' for i in range(1,6))
CONTROLS = ('same','back','shift-a','shift-b',*REPEATS)


def obtain(label, offset, reverse):
    recording = f'{TAG}-{label}'
    if (REPORT / f'{recording}-recording.json.gz').exists():
        raise FileExistsError(recording)
    sites = {}
    with vanilla(distance=3) as (address, console), closing(Visitor(address, None)) as c:
        c.login()
        c.phase('spawn')
        x0, z0 = offset
        sites['nether'] = c.visit((NETHER, -1+16*x0, 154, -1+16*z0), console)
        for key in (list(SITES)[::-1] if reverse else SITES):
            x, z = SITES[key]
            end = c.visit((END, 100+16*x0, 154, 16*z0), console)
            if offset != (0, 0):
                c.phase('settle end', end['center'])
            sites.setdefault('end', end)
            sites[key] = c.visit((HOME, (x+x0)*16+8, 160, (z+z0)*16+8), console)
            if offset != (0, 0):
                c.phase('settle '+key, sites[key]['center'])
        names = c.tables['minecraft:worldgen/biome']
    write_capture(recording, dict(seed=34, sites=sites, names=names, offset=offset, reverse=reverse))


class Traversals:
    """State distance to every recording and a leave-one-out control."""
    def __init__(self, count):
        if not 2 <= count <= 12:
            raise ValueError('Expected 2 through 12 reference worlds')
        self.n = count
        self.pairs = {(i,j):0 for i in range(count) for j in range(i)}
        self.native = [0]*count
        self.singletons = [0]*count
        self.outside = [0]*count

    def add(self, cells):
        # A unanimous match is filtered out upstream. Pair distances
        # include exact properties and distinguish the three air states.
        *java, native = cells
        for i,block in enumerate(java):
            self.native[i] += int(block!=native)
            self.singletons[i] += int(java.count(block)==1)
            self.outside[i] += int(java.count(native)==int(block==native))
        for i,j in self.pairs:
            self.pairs[i,j] += int(java[i]!=java[j])

    def report(self):
        return dict(java_pairs={f'{i},{j}':v for (i,j),v in self.pairs.items()},
                    native_to_java=self.native,
                    held_out_java_unique=self.singletons,
                    native_outside_remaining=self.outside)


def measurements(java, key, packets, mapping):
    layers = 16 if key in ('nether', 'end') else 24
    groups = Counter()
    changed = Counter()
    unmatched = Counter()
    spread = Traversals(len(java))
    name = block_names()
    for pos, packet in packets.items():
        if not all(pos in j['sites'][key]['packets'] for j in java):
            continue
        variants = [decode(j['sites'][key]['packets'][pos], j['names'], layers) for j in java]
        native = decode(packet, mapping, layers)
        base = variants[0]
        assert all(len(v[0]) == layers*4096 for v in [*variants, native])
        groups['chunks'] += 1
        groups['cells'] += layers*4096
        groups['exact_chunks'] += int(base[0] == native[0])
        groups['exact_biomes'] += int(base[1] == native[1])
        groups['variable_biomes'] += int(any(base[1] != v[1] for v in variants[1:]))
        groups['variable_chunks'] += int(any(base[0] != v[0] for v in variants[1:]))
        for field, label in ((0,'blocks'), (2,'heights')):
            for cells in zip(*(v[field] for v in variants), native[field], strict=True):
                b, n = cells[0], cells[-1]
                if cells.count(b) == len(cells):
                    continue
                if field == 0:
                    spread.add(cells)
                vary = cells.count(b) < len(cells)-int(b != n)
                if vary:
                    groups['java_'+label] += 1
                    if not field:
                        changed[' / '.join(sorted({name(t) for t in cells[:-1]}))] += 1
                if b != n:
                    groups['different_'+label] += 1
                    if n in cells[:-1]:
                        groups['other_java_'+label] += 1
                    elif not field:
                        unmatched[(name(b), name(n))] += 1
                if not field and b != n and not vary:
                    groups['stable_errors'] += 1
    assert groups['chunks']
    groups['unmatched_blocks'] = unmatched.total()
    assert spread.native[0] == groups['different_blocks']
    return dict(**groups, distances=spread.report(), java_disagreements=changed.most_common(12),
                differences=[[j, n, k] for (j, n), k in unmatched.most_common(20)])


def run(exe, output, controls, runtime, labels, stateless):
    if len(set(controls)) != len(controls):
        raise ValueError('Use independent, distinct reference labels')
    maps = {i: k for k, i in _registries()[1].items()}
    mapping = {idx: maps[code] for idx, code in registry_map().items()}
    recordings = [read_capture(TAG+suffix) for suffix in ['', *['-'+k for k in controls]]]
    assert all(j['seed'] == 34 for j in recordings)
    results = dict(bundle=BUNDLE_DIGEST, native=digest(exe), controls=controls, sites={}, stateless=stateless)
    for label in labels or recordings[0]['sites']:
        first = recordings[0]['sites'][label]
        assert first['packets'].keys() == window(first['center'], 2)
        expected = {tuple(p) for p in first['packets']}
        for j in recordings[1:]:
            area = j['sites'][label]
            assert area['packets'].keys() == window(area['center'], 2)
            expected.intersection_update(area['packets'])
        world = {'nether': 'the_nether', 'end': 'the_end'}.get(label, 'overworld')
        with TemporaryDirectory(dir=REPORT) as folder:
            packets = sample(exe, sorted(expected), Path(folder), 'native', world=world, runtime=runtime,
                             center=None if stateless else first['center'])
            row = measurements(recordings, label, packets, mapping)
        results['sites'][label] = row
        print(label, row['chunks'], 'Java spread', row.get('java_blocks',0),
              'native differences', row.get('different_blocks',0), 'outside all', row['unmatched_blocks'], flush=True)
    assert results['native'] == digest(exe)
    matrices = [row['distances'] for row in results['sites'].values()]
    totals = {}
    for k,values in matrices[0].items():
        if isinstance(values,dict):
            totals[k] = {p:sum(m[k][p] for m in matrices) for p in values}
        else:
            totals[k] = [sum(m[k][i] for m in matrices) for i in range(len(values))]
    results.update(order=['original',*controls], totals=totals)
    jj, bj = list(totals['java_pairs'].values()),totals['native_to_java']
    print('Java pairs min/mean/max',min(jj),round(sum(jj)/len(jj),1),max(jj),
          'native to Java',min(bj),round(sum(bj)/len(bj),1),max(bj))
    with output.open('x') as out:
        json.dump(results, out, indent=2)
        out.write('\n')


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('--record', choices=CONTROLS)
    p.add_argument('--exe', type=Path, default=REPORT/'bam_columns-amd64')
    p.add_argument('--runtime', type=Path, default=FULL)
    p.add_argument('--output', type=Path)
    p.add_argument('--stateless', action='store_true')
    p.add_argument('--controls', nargs='+', default=['same','back'], choices=CONTROLS)
    p.add_argument('--sites', nargs='+', choices=[*SITES, 'nether', 'end'])
    a = p.parse_args()
    if not __debug__ or (not a.record and not a.output):
        p.error('Use assertions and select a new recording or a new results path')
    if a.record:
        shift = {'shift-a': (1,-1), 'shift-b': (-1,1)}.get(a.record, (0,0))
        obtain(a.record, shift, a.record in ('back', 'shift-b', 'repeat-2', 'repeat-4'))
    if a.output:
        run(a.exe.resolve(strict=True), a.output, a.controls, a.runtime.resolve(strict=True), a.sites, a.stateless)
