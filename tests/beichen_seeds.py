#!/usr/bin/env python3
"""Record and compare independent, freshly generated Java, ARM and desktop views."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
import json

from beichen import REPORT, candidate, fixture
from beichen_arrival import default_spawn
from beichen_dimensions import HOME, NETHER, END, Visitor, compare_dimensions
from beichen_dimension_columns import block_names, errors, generate
from beichen_reference import read_capture, write_capture, write_test_operator
from reference import BUNDLE_DIGEST, digest, vanilla


# Keep points fixed when changing the generator. None are in the seed-34
# reference region. Three signs, quadrants, region boundaries and outer End.
ROUTES = {
    'west': (-903298721, [(-512, 480), (1040, 0), (-2048, -511)]),
    'east': (1, [(511, -513), (-1360, 592), (3263, 2400)]),
    'wide': (481516234200017, [(-1111, -617), (1952, -1441), (100000, -98303)]),
}
ORDER = (NETHER, END, HOME)


def capture(endpoint, console, key, label):
    seed, places = ROUTES[key]
    with (REPORT / f'sweep-{key}-{label}.txt').open('w') as trace, closing(Visitor(endpoint, trace)) as c:
        c.login()
        c.phase('initial Overworld')
        c.sock.settimeout(70)
        result = {}
        for world, (x, z) in zip(ORDER, places, strict=True):
            result[world] = c.visit((world, x, 175, z), console)
            assert len(result[world]['packets']) == 49
            assert not c.waiting_loaded
        assert c.respawns == list(ORDER)
        return dict(seed=seed, dimensions=result, names=c.tables['minecraft:worldgen/biome'])


def record(key, host):
    seed, _ = ROUTES[key]
    if host:
        if host.startswith('-'):
            raise ValueError('Invalid test host')
        ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
        binary = digest(REPORT.parent / 'bam-arm64')
        label = 'arm64'
        metrics = {}
        with fixture(ssh, full=True) as folder:
            write_test_operator(ssh, folder[0])
            with candidate(host, 'vanilla', 4, 3, full=True, reuse=folder, simulation=3,
                           seed=seed, metrics=metrics) as endpoint:
                data = capture(endpoint, None, key, label)
        assert binary == digest(REPORT.parent / 'bam-arm64')
        data.update(binary=binary, metrics=metrics)
    else:
        label = 'java'
        with vanilla(seed=seed, distance=3) as (endpoint, console):
            data = capture(endpoint, console, key, label)
    write_capture(f'sweep-{key}-{label}', data)


def load_view(key, label):
    seed, places = ROUTES[key]
    data = read_capture(f'sweep-{key}-{label}')
    assert data['seed'] == seed
    assert list(data['dimensions']) == list(ORDER)
    for world, (x, z) in zip(ORDER, places, strict=True):
        area = data['dimensions'][world]
        assert area['center'] == (x // 16, z // 16) and len(area['packets']) == 49
    return data


def compare(key, exe, arm, reverse):
    java = load_view(key, 'java')
    seed = java['seed']
    summary = dict(seed=seed, bundle=BUNDLE_DIGEST, desktop=digest(exe), reverse=reverse)
    summary['spawn'] = dict(java=default_spawn(REPORT / f'sweep-{key}-java.txt'))
    desktop = generate(exe, java, reverse, seed=seed)
    assert digest(exe) == summary['desktop']
    targets = {'desktop': (java, desktop)}
    if arm:
        native = load_view(key, 'arm64')
        summary['arm64'] = native['binary']
        summary['metrics'] = native['metrics']
        summary['spawn']['arm64'] = default_spawn(REPORT / f'sweep-{key}-arm64.txt')
        print('Global spawn', seed, summary['spawn'], flush=True)
        targets.update(server=(java, native), consistency=(desktop, native))
    summary['results'] = {}
    names = block_names()
    for label, (a, b) in targets.items():
        rows = compare_dimensions(a, b)
        for world, row in rows.items():
            row['differences'] = errors(world, a, b, names)
            assert row['differences']['total'] == row['cells'] - row['states']
            print(key, label, world, 'occupied %', row['occupied_percent'], 'biomes',
                  row['biomes'], '/', row['cells'], 'height MAE', row['height_mae'],
                  'mismatches', row['differences']['total'], flush=True)
        summary['results'][label] = rows
    (REPORT / f'sweep-{key}.json').write_text(json.dumps(summary, indent=2) + '\n')
    return summary


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--route', action='append', choices=ROUTES)
    parser.add_argument('--reference', action='store_true', help='Record loopback Java on new worlds')
    parser.add_argument('--host', help='Record private ARM64 test worlds via SSH')
    parser.add_argument('--compare', action='store_true', help='Compare desktop to saved Java views')
    parser.add_argument('--include-arm', action='store_true', help='Compare ARM with both sources')
    parser.add_argument('--both-orders', action='store_true')
    parser.add_argument('--check-arm', action='store_true', help='Also require identical live and desktop terrain')
    parser.add_argument('--exe', type=Path, default=REPORT / 'bam_columns-amd64')
    parser.add_argument('--server-exe', type=Path, default=REPORT.parent / 'bam-arm64',
                        help='Expected ARM64 capture binary for --check-arm, including archived versions')
    args = parser.parse_args()
    if not (args.reference or args.host or args.compare or args.include_arm or args.check_arm):
        parser.error('Choose --reference, --host or --compare')
    reports = []
    for key in args.route or ROUTES:
        if args.reference:
            record(key, None)
        if args.host:
            record(key, args.host)
        if args.compare or args.include_arm or args.check_arm:
            reports.append(compare(key, args.exe.resolve(strict=True), args.include_arm or args.check_arm,
                                   args.both_orders))
    if args.check_arm:
        expected = digest(args.server_exe.resolve(strict=True))
        failures = []
        for report in reports:
            seed = report['seed']
            if report['arm64'] != expected:
                failures.append((seed, 'wrong binary', report['arm64']))
            if report['spawn']['java'] != report['spawn']['arm64']:
                failures.append((seed, 'spawn', report['spawn']))
            for world, row in report['results']['consistency'].items():
                if row['states'] != row['cells'] or row['biomes'] != row['cells'] or row['height_mae']:
                    failures.append((seed, world, row['differences']['first'],
                                     row['cells'] - row['biomes'], row['height_mae']))
        if failures:
            raise AssertionError(failures)
