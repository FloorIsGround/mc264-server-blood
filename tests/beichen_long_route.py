#!/usr/bin/env python3
"""Move a stock-protocol visitor through disjoint views until generation caches must evict."""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from statistics import median
import json
import re

from beichen import REPORT
from beichen_overworld_light import LightVisitor, SECTIONS, apply_packet, light_world
from reference import digest
from travel import block_state, command


# Points alternate signs and lie on region edges. Neither a moving
# player's active view nor the terrain neighborhood can span two stops.
STOPS = [(32, 32), (-32, 32), (64, -32), (-64, -32),
         (-96, 0), (96, 64), (0, -96), (-128, 96),
         (128, -64), (-32, -128), (160, 32), (-160, -32)]
MARK = (2, 66, 2)
COUNTERS = re.compile(rb'Overworld \| (\d+) loaded, (\d+) pending for you \| (\d+) generated, (\d+) restored')


class Scout(LightVisitor):
    last_report = None

    def __init__(self, addr, observe_light):
        super().__init__(addr, frozen=observe_light)
        self.light = {} if observe_light else None

    def fingerprints(self):
        assert self.light.keys() == self.loaded.keys()
        sections = {}
        for p, (body, blocks, sky) in self.light.items():
            # Include both vertical padding layers and apply incremental
            # light updates before taking the per-chunk digest.
            assert len(blocks) == len(sky) == SECTIONS
            sections[f'{p[0]},{p[1]}'] = (body, sha256(b''.join(blocks)).hexdigest(),
                                         sha256(b''.join(sky)).hexdigest())
        return sections

    def recv(self):
        kind, data = super().recv()
        if self.light is not None and self.state == 'play':
            apply_packet(self.light, kind, data)
        if self.state == 'play' and kind == 125:
            match = COUNTERS.search(data)
            if match:
                self.last_report = dict(zip(('resident', 'pending', 'generated', 'restored'),
                                            map(int, match.groups()), strict=True))
        return kind, data

    def residency(self):
        self.last_report = None
        command(self, 'chunks')
        self.send(13)
        self.wait_for(lambda: self.last_report is not None, 'waiting for chunk status', 8)
        return self.last_report


def run(host, distance, workers, worker_sky=False, sample_light=False, share_terrain=0, stage_regions=False):
    metrics = {}
    binary = digest(REPORT.parent/'bam-arm64')
    points = []
    unique = set()
    with (light_world(host, sample_light, distance=distance, simulation=3, workers=workers,
                      metrics=metrics, workshop=True, monitoring=True, worker_sky=worker_sky,
                      share_terrain=share_terrain, stage_regions=stage_regions) as (addr, sample),
          closing(Scout(addr, sample_light)) as c):
        c.travel_to('login')
        c.travel_to('origin', (0, 0), y=66.)
        assert block_state(c.loaded[0, 0], *MARK) == 0
        c.edit(MARK, 1657, 34973, 51)
        if distance != 2:
            c.travel_to('expand', distance=distance)
        unique.update(c.loaded)
        previous = sample()
        last_wire = c.wire
        for i, center in enumerate([*STOPS, (0, 0)]):
            c.travel_to(f'stop-{i+1}', center)
            if center != (0, 0):
                assert not unique.intersection(c.loaded)
            unique.update(c.loaded)
            if sample_light:
                c.settle('post-travel light')
            state = c.residency()
            assert not state['pending'] and state['resident'] >= len(c.loaded), state
            here = sample()
            elapsed = here['elapsed'] - previous['elapsed']
            used = here['used'] - previous['used']
            assert elapsed > 0 and used > 0
            row = dict(**c.stats[-1], **state, rss_kib=here['VmRSS'], peak_kib=here['VmHWM'],
                       cores=round(used/elapsed, 3), wire_bytes=c.wire-last_wire)
            print('Resident', row['resident'], 'RSS MiB', round(here['VmRSS']/1024, 2),
                  'interval CPU cores', row['cores'], flush=True)
            if sample_light:
                row['light'] = c.fingerprints()
            points.append(row)
            previous, last_wire = here, c.wire
        assert block_state(c.loaded[0, 0], *MARK) == 34973
        c.edit(MARK, None, 0, 52)
        # An idle interval drains old view tickets and any remaining saves.
        c.settle('final home')
        settled = c.residency()
        footprint = len(c.loaded)
    assert binary == digest(REPORT.parent/'bam-arm64')
    if share_terrain or 'terrain_work' in metrics:
        counts = metrics['terrain_work']
        assert counts['mode'] == share_terrain and counts['bases'] > 0 and counts['owners'] > 0
        print('Terrain work', counts)
    if stage_regions or 'save_images' in metrics:
        saved = metrics['save_images']
        assert saved['failed'] == 0 and bool(saved['staged']) == stage_regions
        print('Save images', saved)
    if worker_sky or 'sky_light_workers' in metrics:
        assert metrics['sky_light_workers'] is worker_sky
    report = dict(binary=binary, threads=4, workers=workers, distance=distance, unique=len(unique),
                  worker_sky=worker_sky, sample_light=sample_light, share_terrain=share_terrain,
                  stage_regions=stage_regions, metrics=metrics, stops=points, settled=settled, footprint=footprint,
                  median_arrival_ms=median(row['milliseconds'] for row in points[:-1]),
                  median_cores=median(row['cores'] for row in points[:-1]),
                  peak_mib=round(metrics['VmHWM_KiB']/1024, 2))
    suffix = ('-sky' if worker_sky else '') + ('-light' if sample_light else '')
    if share_terrain:
        suffix += f'-m{share_terrain}'
    if stage_regions:
        suffix += '-staged'
    path = REPORT / f'stream-{binary[:12]}-d{distance}-w{workers or 0}{suffix}.json'
    path.write_text(json.dumps(report, indent=2)+'\n')
    print('Route', {k: v for k, v in report.items() if k not in ('metrics', 'stops')})
    assert len(unique) > 512 and metrics['stream']['restored'] > 0
    assert not settled['pending'] and settled['resident'] <= 2 * footprint, settled
    print('PASS disjoint signed views, release after travel and edited home restored')
    return report


def compare_light(control, trial):
    for field in ('binary', 'threads', 'workers', 'distance', 'unique', 'footprint', 'sample_light'):
        assert control[field] == trial[field], field
    assert control['sample_light'] and trial['worker_sky']
    changes = [k for k in ('worker_sky', 'share_terrain', 'stage_regions') if control[k] != trial[k]]
    assert len(changes) == 1 and not control[changes[0]] and trial[changes[0]], changes
    print('Isolated change', changes[0])
    errors = [0, 0, 0]
    first = []
    columns = 0
    for a, b in zip(control['stops'], trial['stops'], strict=True):
        assert a['center'] == b['center'] and a['light'].keys() == b['light'].keys()
        for cp, hashes in a['light'].items():
            columns += 1
            for i, (u, v) in enumerate(zip(hashes, b['light'][cp], strict=True)):
                if u != v:
                    errors[i] += 1
                    if len(first) < 12:
                        first.append((cp, ('terrain', 'block', 'sky')[i]))
    assert columns == len(STOPS + [(0, 0)]) * control['footprint']
    print('Columns', columns, 'values per light channel', columns * SECTIONS * 4096,
          'different terrain / block / sky', errors, first)
    assert not any(errors), first


if __name__ == '__main__':
    ap = ArgumentParser(description=__doc__)
    ap.add_argument('host')
    ap.add_argument('--distance', type=int, choices=range(2, 5), default=2)
    ap.add_argument('--workers', type=int, choices=range(1, 5))
    ap.add_argument('--share-terrain', type=int, choices=range(4), default=0,
                    help='Coalesce concurrent base columns (1), decorations (2), or both (3)')
    ap.add_argument('--stage-regions', action='store_true', help='Prepare region images on the save worker')
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--compare-sharing', action='store_true', help='Check a nonzero sharing mode against independent work')
    mode.add_argument('--compare-staging', action='store_true', help='Compare saves with and without worker region preparation')
    mode.add_argument('--worker-sky', action='store_true', help='Enable terrain-worker daylight preparation')
    mode.add_argument('--compare-sky', action='store_true', help='Run both modes and check delivered light')
    args = ap.parse_args()
    if not __debug__:
        ap.error('Run with assertions enabled')
    base = args.host, args.distance, args.workers
    if args.compare_sharing and not args.share_terrain:
        ap.error('--compare-sharing requires --share-terrain 1, 2 or 3')
    if args.compare_sky or args.compare_sharing or args.compare_staging:
        control = run(*base, not args.compare_sky, True, 0 if args.compare_sharing else args.share_terrain,
                      False if args.compare_staging else args.stage_regions)
        trial = run(*base, True, True, args.share_terrain, args.compare_staging or args.stage_regions)
        compare_light(control, trial)
    else:
        run(*base, args.worker_sky, share_terrain=args.share_terrain, stage_regions=args.stage_regions)
