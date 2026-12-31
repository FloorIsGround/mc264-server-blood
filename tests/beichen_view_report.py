#!/usr/bin/env python3
"""Validate distance sweeps and export client and server measurements separately."""
from argparse import ArgumentParser
from math import ceil
from pathlib import Path
import csv
import json

from protocol import window


def rows(path):
    data = json.loads(path.read_text())
    d, m = data['distance'], data['metrics']
    n = len(window((0, 0), d))
    assert n == data['chunks'] and data['startup'][-1]['loaded'] == n
    assert data['marker'] == 34989 and not data['final']['pending'] and data['final']['restored']
    assert m['save_images']['staged'] > 0 and m['save_images']['failed'] == 0
    assert m['stream']['generated'] and m['terrain_work']['mode'] == 3 and m['sky_light_workers']
    assert m['cadence_us']['intervals'] == m['all_ticks']['count'] - 1
    assert abs(m['cadence_us']['intervals']*1e6 / m['cadence_us']['elapsed'] - data['server_tps']) < .00001
    setup = data['setup']
    assert setup['simulation'] == 3 and setup['workers'] == 4 and data['seed'] == 34
    assert set(m['device_busy_percent']) == {f'cpu{i}' for i in range(4)}
    base = dict(binary=data['binary'][:12], distance=d, chunks=n, ready_s=round(m['ready_ms']/1000, 2),
                arenas=setup.get('arenas') or 'default', smooth_unload=setup.get('smooth_unload', False),
                server_tps=data['server_tps'], peak_virtual_mib=round(m['VmPeak_KiB']/1024, 1),
                max_temp_c=m.get('max_temp_c'), min_available_kib=m.get('min_available_kib'),
                ticks=m['all_ticks']['count'], over_50=m['all_ticks']['over50'],
                peak_ms=round(m['all_ticks']['max_us']/1000, 3), peak_mib=round(m['VmHWM_KiB']/1024, 1))
    start = [.5, .5]
    for f in data['flights']:
        assert f['start'] == start and f['actual'] >= .99*f['speed'] and f['max_step_ms'] < 100
        start = f['end']
        samples = f['samples']
        assert len(samples) == f['frames'] and all(0 <= x[5] <= x[4] <= x[3] <= n for x in samples)
        assert f['near_misses'] == sum(x[4] > 0 for x in samples)
        assert f['center_misses'] == sum(x[5] for x in samples)
        assert f['generated'] > 0
        assert all(b[1]-a[1] == 20 for a,b in zip(f['clocks'], f['clocks'][1:]))
        missing = sorted(x[3] for x in samples)
        assert f['p05_coverage'] == round(100*(1-missing[ceil(.95*len(samples))-1]/n), 2)
        server = f.get('server', {})
        yield dict(**base, speed=f['speed'], actual_bps=f['actual'], flight_s=f['seconds'],
                   clock_tps=f['tps'], trace_tps=server.get('tps'), trace_over_50=server.get('over50'),
                   trace_ticks=server.get('ticks'), trace_peak_ms=server.get('max_ms'),
                   samples=f['frames'], missing_near=f['near_misses'], missing_center=f['center_misses'],
                   center_updates_missing=f['lost_centers'], mean_pct=f['mean_coverage'],
                   p05_pct=f['p05_coverage'], min_pct=f['min_coverage'], complete_samples=f['full_samples'],
                   settle_s=f['settle_s'], arrivals=f['arrivals'], new_including_settle=f['generated'],
                   process_cores=f['cores'])


def export(paths, output, compare=False):
    groups = {}
    for p in paths:
        group = list(rows(p))
        assert group
        row = group[0]
        key = row['binary'] if compare else row['distance']
        assert key not in groups
        groups[key] = group
    assert len({(g[0]['distance' if compare else 'binary'], g[0]['smooth_unload'],
                 tuple((r['speed'], r['samples']) for r in g)) for g in groups.values()}) == 1
    if compare:
        def conditions(path):
            run = json.loads(path.read_bytes())
            return run['setup'], [leg['end'] for leg in run['flights']]
        baseline = conditions(paths[0])
        assert all(conditions(path) == baseline for path in paths[1:]), 'Different route or server profile'
    with output.open('x', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=list(group[0]), lineterminator='\n')
        writer.writeheader()
        for d, group in (groups.items() if compare else sorted(groups.items())):
            writer.writerows(group)
            print(d, group[0]['server_tps'], group[0]['over_50'],
                  [(r['speed'],r['missing_near'],r['p05_pct']) for r in group])


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('inputs', type=Path, nargs='+')
    parser.add_argument('--compare', action='store_true',
                        help='Compare distinct builds using the same distance, profile and route')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Enable assertions')
    export(args.inputs, args.output, args.compare)
