#!/usr/bin/env python3
"""Inspect both seed-34 forest reports, including multi-column conifers and jungle branches."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from anvil import _registries, read_column
from beichen import REPORT, candidate
from beichen_columns import registry_map, sample
from beichen_long_route import Scout
from protocol import window
from reference import digest
from terrain_report import column


CENTER = (67, -92)
JUNGLE = (53, 195)
AREA = sorted(window(CENTER, 2))
TROPICS = sorted(window(JUNGLE, 2))


def forest(columns, species='spruce'):
    blocks = _registries()[0]
    logs, leaves = set(), set()
    watch = {}
    starts = sorted((value[0], key) for key, value in blocks.items())
    for (first, name), (last, _) in zip(starts, starts[1:]):
        if name in (f'minecraft:{species}_log', f'minecraft:{species}_leaves'):
            for state in range(first, last):
                watch[state] = logs if name.endswith('_log') else leaves
    for (cx, cz), states in columns:
        for i in range(128 * 256, len(states)):
            if states[i] in watch:
                watch[states[i]].add((cx * 16 + i % 16, i // 256 - 64, cz * 16 + i // 16 % 16))
    return logs, leaves


def inspect(records, area=AREA):
    logs, leaves = records
    trees = []
    for x, y, z in sorted(logs):
        if y < 84 or (x, y+1, z) in logs:
            continue
        if not all((x+a, y-h, z+b) in logs for h in range(1, 11) for a in (0, 1) for b in (0, 1)):
            continue
        if not all(((x+a)//16, (z+b)//16) in area for a in (-4, 5) for b in (-4, 5)):
            continue
        # Even a short crown has foliage outside the trunk's 2 by 2 footprint.
        outer = sum(1 for a, h, b in leaves if y-3 <= h <= y+1 and -4 <= a-x <= 5 and -4 <= b-z <= 5
                    and (a-x not in (0, 1) or b-z not in (0, 1)))
        trees.append(dict(top=(x, y, z), outer=outer))
    return dict(trees=trees, high_leaves=sum(y >= 84 for _, y, _ in leaves))


def check(args):
    mapping = registry_map()
    binary = args.exe.resolve(strict=True)
    with TemporaryDirectory(dir=REPORT) as tmp:
        keys = AREA + TROPICS
        packets = sample(binary, keys, Path(tmp), 'forests')
        reverse = sample(binary, keys[::-1], Path(tmp), 'reverse')
        assert packets == reverse, 'Crown depends on generation order'
        local = forest((pos, column(packets[pos], mapping)['states']) for pos in AREA)
        jungle = forest(((pos, column(packets[pos], mapping)['states']) for pos in TROPICS), 'jungle')
    report = dict(generator=digest(binary), native=inspect(local), jungle=inspect(jungle, TROPICS))
    if args.jungle_java:
        reference = forest(((pos, read_column(args.jungle_java, *pos)[0]) for pos in TROPICS), 'jungle')
        report['jungle_java'] = inspect(reference, TROPICS)
        report['common_jungle_leaves'] = len(reference[1] & jungle[1])
    if args.java:
        reference = forest((pos, read_column(args.java, *pos)[0]) for pos in AREA)
        report['java'] = inspect(reference)
        report['common_high_leaves'] = sum(y >= 84 for _, y, _ in local[1] & reference[1])
    if args.host:
        report['server'] = digest(REPORT.parent/'bam-arm64')
        with candidate(args.host, 'vanilla', 4, 4, full=True, workers=4, simulation=3, workshop=True,
                       worker_sky=True, share_terrain=3, stage_regions=True, save_batch_frames=16,
                       flight_lead=args.flight_lead, terrain_lanes=args.terrain_lanes,
                       batch_light=True) as addr, closing(Scout(addr, False)) as c:
            c.travel_to('login')
            c.travel_to('conifers', CENTER)
            received = forest((p, column(c.loaded[p], range(len(_registries()[1])))['states']) for p in AREA)
            c.travel_to('jungle', JUNGLE)
            tropics = forest(((p, column(c.loaded[p], range(len(_registries()[1])))['states'])
                              for p in TROPICS), 'jungle')
        report['arm'] = inspect(received)
        report['arm_jungle'] = inspect(tropics, TROPICS)
        assert tropics == jungle, 'ARM jungle logs or leaves differ from the native generator'
        assert received == local, 'ARM spruce logs or leaves differ from the native generator'
    print(json.dumps(report, indent=2))
    if args.output:
        with args.output.open('x') as f:
            json.dump(report, f, indent=2)
            f.write('\n')
    assert len(report['native']['trees']) >= 4
    assert all(tree['outer'] >= 12 for tree in report['native']['trees'])
    assert report['native']['high_leaves'] > 500
    assert report['jungle']['trees'] and all(t['outer'] > 50 for t in report['jungle']['trees'])
    if args.java:
        assert report['common_high_leaves'] > 300


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('--exe', type=Path, default=REPORT/'bam_columns-amd64')
    p.add_argument('--java', type=Path, help='Java region directory for the same seed and area')
    p.add_argument('--jungle-java', type=Path, help='Second Java region directory for the tropical trees')
    p.add_argument('--host', help='Also verify the installed ARM candidate over a private tunnel')
    p.add_argument('--flight-lead', type=int, choices=range(4), default=0)
    p.add_argument('--terrain-lanes', type=int, choices=(4, 6, 8), default=4)
    p.add_argument('--output', type=Path)
    args = p.parse_args()
    if not __debug__ or (args.output and args.output.exists()):
        p.error('Use assertions and a new report path')
    check(args)
