#!/usr/bin/env python3
"""Check isolated Java terrain against itself and native generation.

Each additional capture starts a fresh private server. Keep all original
mismatch counts. Report positions where two valid Java observations differ
and separately count native values that matched any observed Java state.
"""
from argparse import ArgumentParser
from collections import Counter
import json

from beichen import REPORT
from beichen_dimension_columns import block_names
from beichen_dimensions import NETHER, decode
from beichen_reference import read_capture, write_capture
from beichen_structures import AREAS, capture
from protocol import window
from reference import BUNDLE_DIGEST, digest, vanilla


# These starts have overlapping minerals close to chunk boundaries.
# The repeated view and the center of the affected chunk are separate cases.
SHIFTS = {'soul': (-3, -4), 'bone': (-33, 31), 'fort-east': (43, 4)}
SAME = {'soul': 'fortress-34--1--1', 'valley': 'fortress-34--4--10'}


def obtain(key, target, label):
    seed, world, *_ = AREAS[key]
    assert world == NETHER
    result = dict(seed=seed, world=world, center=target)
    with vanilla(seed=seed, distance=3) as (addr, console):
        capture(addr, console, result, None)
    write_capture(label, result)


def load(label, seed, center):
    record = read_capture(label)
    assert record['seed'] == seed and record['center'] == center
    assert record.get('world', NETHER) == NETHER and record['packets'].keys() == window(center, 2)
    return record


def compare(key, repeats, shifted, arm):
    seed, world, x, z = AREAS[key]
    assert world == NETHER
    pairs = [('area-'+key, (x, z))]
    if key in SAME:
        pairs.append((SAME[key], (x, z)))
    labels = [(f'variance-{key}-same-{n}', (x, z)) for n in range(repeats)]
    if shifted:
        labels.append((f'variance-{key}-shift', SHIFTS[key]))
    pairs.extend(labels)
    assert len(pairs) >= 2
    records = [load(label, seed, center) for label, center in pairs]
    native = load(f'area-{key}-arm64', seed, (x, z)) if arm else None
    if native:
        assert native['binary'] == digest(REPORT.parent/'bam-arm64')
    names = block_names()
    causes, counts, ore = Counter(), Counter(), []
    matched_columns = Counter()
    for xz in sorted(records[0]['packets']):
        columns = [decode(r['packets'][xz], r['names'], 16)[0] for r in records if xz in r['packets']]
        if len(columns) < 2:
            continue
        other = decode(native['packets'][xz], native['names'], 16)[0] if native else None
        matched_columns[len(columns)] += 1
        counts['cells'] += len(columns[0])
        for i, options in enumerate(zip(*columns, strict=True)):
            base = options[0]
            changed = options.count(base) != len(options)
            if changed:
                counts['java_changes'] += 1
                causes[' / '.join(sorted(set(names(v) for v in options)))] += 1
            if other is not None and other[i] != base:
                counts['original_native_errors'] += 1
                counts['native_matched_different_java_run' if other[i] in options else 'native_never_matched'] += 1
            if changed or (other is not None and other[i] != base):
                values = [names(v) for v in options]
                trial = names(other[i]) if other is not None else None
                if 'ancient_debris' in values or trial == 'ancient_debris':
                    position = (xz[0]*16 + (i&15), i>>8, xz[1]*16 + ((i>>4)&15))
                    ore.append(dict(pos=position, java=values, native=trial))
    assert matched_columns
    report = dict(bundle=BUNDLE_DIGEST, captures=pairs, native=native['binary'] if native else None,
                  columns_by_observations=dict(matched_columns), totals=counts, conflicts=causes.most_common(), debris=ore)
    label = 'arm' if arm else 'reference'
    path = REPORT/f'variance-{key}-{repeats}-{int(shifted)}-{label}.json'
    path.write_text(json.dumps(report, indent=2)+'\n')
    print(key, dict(counts), causes.most_common(4), ore[:4], flush=True)


if __name__ == '__main__':
    arg = ArgumentParser(description=__doc__)
    arg.add_argument('--reference', action='store_true', help='Collect missing observations')
    arg.add_argument('--repeats', type=int, choices=range(5), default=0)
    arg.add_argument('--shifted', action='store_true')
    arg.add_argument('--arm64', action='store_true')
    arg.add_argument('areas', choices=sorted(SAME.keys() | SHIFTS.keys()), nargs='+')
    args = arg.parse_args()
    if not __debug__:
        arg.error('Use assertions')
    for area in args.areas:
        if args.shifted and area not in SHIFTS:
            arg.error(f'No alternate view for {area}')
        if not args.repeats and not args.shifted and area not in SAME:
            arg.error('Request repeats or a shifted view')
        if args.reference:
            import fcntl
            from reference import ROOT
            for n in range(args.repeats + int(args.shifted)):
                moving = n == args.repeats
                label = f'variance-{area}-shift' if moving else f'variance-{area}-same-{n}'
                target = SHIFTS[area] if moving else AREAS[area][2:]
                with (ROOT/'.tools/work-check.lock').open('a') as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    if not (REPORT/(label+'-recording.json.gz')).exists():
                        obtain(area, target, label)
        compare(area, args.repeats, args.shifted, args.arm64)
