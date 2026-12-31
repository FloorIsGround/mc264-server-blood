#!/usr/bin/env python3
"""Repeated four-core comparison. All runs use the same private ARM64 binary and route."""
from argparse import ArgumentParser
from array import array
from hashlib import sha256
from pathlib import Path
from statistics import median
import json
import struct

from beichen_route import run
from beichen import REPORT
from compare_columns import captured
from reference import digest


def fingerprints(trace):
    data = {}
    for key, col in captured(trace):
        hashed = sha256(array('H', col['states']).tobytes())
        hashed.update(bytes(col['biomes']))
        data[key] = hashed.digest()
    total = sha256()
    for key, value in sorted(data.items()):
        total.update(struct.pack('>ii', *key))
        total.update(value)
    return len(data), total.hexdigest()


def summarize(folder):
    rows = []
    for path in sorted(folder.glob('run-*/route-fresh-*.json')):
        result = json.loads(path.read_text())
        session, = result['sessions']
        timing = {r['phase']: r['milliseconds'] for r in result['stages']}
        chunks, checksum = fingerprints(path.with_suffix('.txt'))
        group = str(result['threads']) if not result.get('workers') else f"{result['threads']}w{result['workers']}"
        ticks = session.get('all_ticks', {})
        periods = session.get('period_us', {})
        peak = session.get('worst_us', {})
        row = dict(binary=result['binary'], workers=result['threads'], group=group, unique=chunks,
                   task_limit=result.get('workers'), worst_index=peak.get('index'),
                   period_ms=periods['max']/1000 if periods else None,
                   late=periods.get('over55'), steady_late=periods.get('active_over55'),
                   steady_max_ms=periods['active_max']/1000 if 'active_max' in periods else None,
                   ticks=ticks.get('count'), over50=ticks.get('over50'),
                   worst_ms=ticks['max_us']/1000 if ticks else None,
                   digest=checksum, order=path.parent.name,
                   events=[(r['phase'], r['center'], r['distance'], r['sent'], r['forgotten'])
                           for r in result['stages']], ready=session['ready_ms'],
                   travel=round(sum(timing.values()), 2), expand=timing['expand'],
                   outbound=timing['positive'], reverse=timing['reverse'], home=timing['home'],
                   p95=session['tick_us']['p95']/1000, p99=session['tick_us']['p99']/1000,
                   samples=session['tick_us']['samples'],
                   peak_mib=round(session['VmHWM_KiB']/1024, 2),
                   cpu_boot=session.get('startup_cpu_cores'), cpu_route=session.get('travel_cpu_cores'),
                   cpu_seconds=session.get('cpu_seconds'), **session['stream'])
        rows.append(row)
    assert rows
    assert len({r['binary'] for r in rows}) == 1
    fields = 'ready travel expand outbound reverse home p95 p99 peak_mib cpu_boot cpu_route cpu_seconds over50 worst_ms period_ms late steady_late steady_max_ms'.split()
    stats = {}
    for n in sorted({r['group'] for r in rows}):
        group = [row for row in rows if row['group'] == n]
        stats[n] = {k: round(median(r[k] for r in group), 3)
                    for k in fields if all(r[k] is not None for r in group)}
        stats[n]['runs'] = len(group)
    same_events = all(r['events'] == rows[0]['events'] for r in rows)
    same_blocks = len({r['digest'] for r in rows}) == 1
    out = dict(same_traffic=same_events, same_terrain=same_blocks, medians=stats, rows=rows)
    (folder / 'summary.json').write_text(json.dumps(out, indent=2) + '\n')
    print('Matching chunk deliveries', same_events, 'matching first-delivered terrain', same_blocks)
    for count in stats:
        print(count, stats[count])
    assert same_events and same_blocks, 'Check the per-run observations before comparing timings'


def measure(host, folder, trials, split):
    binary = digest(REPORT.parent / 'bam-arm64')
    # Alternate early and late positions. A new world and process for every trial.
    orders = [(1, 3, 4, 2), (4, 1, 2, 3), (2, 4, 3, 1), (3, 2, 1, 4)]
    if split:
        orders = [(3, 4, 0), (4, 0, 3), (0, 3, 4), (0, 4, 3)]
    for trial in range(trials):
        for i, value in enumerate(orders[trial]):
            threads = 4 if split else value
            chunk_workers = (value or None) if split else None
            assert digest(REPORT.parent / 'bam-arm64') == binary
            dest = folder / f'run-{trial*len(orders[trial]) + i + 1:02d}'
            dest.mkdir()
            print('Starting', dest.name, 'threads', threads, 'workers', chunk_workers, flush=True)
            row, _ = run(host, threads=threads, travel_only=True, output=dest, workers=chunk_workers)
            session, = row['sessions']
            print('Completed', dest.name, 'threads', threads, 'workers', chunk_workers,
                  'ready', session['ready_ms'],
                  'travel', round(sum(r['milliseconds'] for r in row['stages']), 2),
                  'peak KiB', session['VmHWM_KiB'], flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--host')
    parser.add_argument('--trials', type=int, choices=range(1, 5), default=3)
    parser.add_argument('--split', action='store_true',
                        help='Keep the four-thread pool and compare default, three and four chunk workers')
    args = parser.parse_args()
    if args.host:
        measure(args.host, args.folder, args.trials, args.split)
    else:
        summarize(args.folder)
