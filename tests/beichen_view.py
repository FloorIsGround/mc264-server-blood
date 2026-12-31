#!/usr/bin/env python3
"""Measure the negotiated view, tick rate and missing terrain on an isolated ARM64 server."""
from argparse import ArgumentParser
from contextlib import closing
from math import ceil, floor, sqrt
from pathlib import Path
from time import monotonic
import json

from beichen import REPORT
from beichen_flight import Pilot, TICK, flight_world
from beichen_long_route import MARK
from travel import block_state
from protocol import window
from reference import digest


def leg(c, sample, start, speed, seconds):
    """Keep moving west, turning toward the southwest midway. Never double back."""
    radius = c.radius
    sent, gone, wire, corrections = len(c.received), len(c.forgotten), c.wire, len(c.teleports)
    state = c.residency()
    before = sample()
    c.listen_until(monotonic() + .1)
    c.clocks.clear()
    c.max_window = c.center_misses = 0
    c.timed = True
    x, z = start
    span = len(c.loaded)
    samples = []
    begin = due = last = monotonic()
    frames = round(seconds/TICK)
    for i in range(frames):
        due += TICK
        c.listen_until(due)
        now = monotonic()
        if now - due > TICK:
            due = now
        if i < frames//2:
            x -= speed*TICK
        else:
            x -= speed*TICK/sqrt(2)
            z += speed*TICK/sqrt(2)
        center = floor(x/16), floor(z/16)
        wanted = window(center, radius)
        missing = wanted - c.loaded.keys()
        near = sum((center[0]+dx, center[1]+dz) in missing
                   for dx in (-1, 0, 1) for dz in (-1, 0, 1))
        samples.append([round((now-last)*1000, 2), *center, len(missing), near, int(center in missing)])
        last = now
        c.move(x, 180., z)
    end = monotonic()
    clocks = c.clocks.copy()
    delivered = len(c.received) - sent
    assert len(clocks) >= 3 and all(b[1]-a[1] == 20 for a, b in zip(clocks, clocks[1:])), clocks
    tps = (clocks[-1][1]-clocks[0][1])/(clocks[-1][0]-clocks[0][0])
    after = sample()
    c.wait_for(lambda: c.center == center and c.batch is None and c.loaded.keys() == wanted,
               'finishing the requested view', 90)
    settled = monotonic()
    c.timed = False
    final = c.residency()
    assert not final['pending'], final
    assert c.radius == radius and len(c.loaded) == span and c.max_window <= span
    assert len(c.teleports) == corrections and len(c.received)-sent == len(c.forgotten)-gone
    absent = sorted(s[3] for s in samples)
    missing95 = absent[ceil(.95*len(samples))-1]
    result = dict(speed=speed, actual=round(speed*frames*TICK/(end-begin), 2),
                  seconds=round(end-begin, 3), start=start, end=(x, z), frames=frames,
                  tps=round(tps, 4), max_step_ms=max(s[0] for s in samples),
                  min_coverage=round(100*(1-absent[-1]/span), 2),
                  p05_coverage=round(100*(1-missing95/span), 2),
                  mean_coverage=round(100*(1-sum(absent)/frames/span), 2),
                  full_samples=absent.count(0), missing_end=samples[-1][3],
                  near_misses=sum(s[4] > 0 for s in samples), center_misses=sum(s[5] for s in samples),
                  lost_centers=c.center_misses, arrivals=delivered, received=len(c.received)-sent,
                  generated=final['generated']-state['generated'], restored=final['restored']-state['restored'],
                  resident=final['resident'], wire_bytes=c.wire-wire, settle_s=round(settled-end, 3),
                  rss_mib=round(after['VmRSS']/1024, 2),
                  cores=round((after['used']-before['used'])/(after['elapsed']-before['elapsed']), 3))
    print('Flight', result, flush=True)
    result['samples'] = samples
    result['clocks'] = [(round(t-begin, 5), age) for t, age in clocks]
    return result


def duration_stats(samples):
    """Nearest-rank durations in milliseconds from nonnegative nanoseconds."""
    ordered=sorted(samples)
    if not ordered or ordered[0]<0:
        raise ValueError('Expected nonempty, nonnegative time samples')
    n=len(ordered)
    def pct(p):
        return round(ordered[(p*n+99)//100-1]/1e6,3)
    return dict(mean_ms=round(sum(ordered)/n/1e6,3),p50_ms=pct(50),p95_ms=pct(95),
                p99_ms=pct(99),max_ms=pct(100),over50=sum(t>50_000_000 for t in ordered))


def interval_detail(trace):
    """Keep work and time outside measured work separate at the longest interval."""
    first,next_tick=max(zip(trace,trace[1:]),key=lambda pair:pair[1][1]-pair[0][1])
    gap=next_tick[1]-first[1]
    return dict(age=first[0],ms=round(gap/1e6,3),work_ms=round(first[2]/1e6,3),
                outside_work_ms=round((gap-first[2])/1e6,3))


def timing(trace, clocks):
    """Match world ages seen during movement to the corresponding tick starts."""
    first, last = clocks[0][1], clocks[-1][1]
    segment = [(age, t, ns) for age, t, ns in trace if first <= age <= last]
    assert last > first and [age for age, _, _ in segment] == list(range(first, last+1))
    work = [ns for _, _, ns in segment[:-1]]
    periods = [b[1]-a[1] for a, b in zip(segment, segment[1:])]
    assert min(periods) > 0
    return dict(ticks=len(periods), tps=round(len(periods)*1e9/sum(periods), 5),
                **duration_stats(work),max_period_ms=round(max(periods)/1e6,3),
                period_over55=sum(t>55_000_000 for t in periods),
                longest_interval=interval_detail(segment))


def sweep(host, distance, speeds, seconds, output, exe, smooth, trace, arenas):
    binary = digest(exe)
    metrics, legs = {}, []
    options = dict(full=True, simulation=3, workers=4, workshop=True, worker_sky=True,
                   share_terrain=3, stage_regions=True, save_batch_frames=16, pace_ticks=True,
                   flight_lead=2, terrain_lanes=8, batch_light=True, monitoring=True,
                   smooth_unload=smooth, trace_flight=trace, arenas=arenas, guard=True)
    with (flight_world(host, 'vanilla', 4, distance, metrics=metrics, executable=exe, **options) as (addr, sample),
          closing(Pilot(addr)) as c):
        c.travel_to('login')
        assert c.limit == distance, c.info
        c.travel_to('origin', (0, 0), y=66.)
        c.edit(MARK, 1661, 34989, 51)  # Waxed copper bulb stays unchanged under random ticks.
        c.move(.5, 180., .5)
        c.travel_to('expand', distance=distance)
        home = window((0, 0), distance)
        assert c.loaded.keys() == home and c.radius == distance
        c.timed = True
        c.listen_until(monotonic()+5.2)
        idle = c.clocks.copy()
        assert len(idle) >= 4 and all(b[1]-a[1] == 20 for a, b in zip(idle, idle[1:]))
        idle_tps = (idle[-1][1]-idle[0][1])/(idle[-1][0]-idle[0][0])
        start = (.5, .5)
        for speed in speeds:
            flight = leg(c, sample, start, speed, seconds)
            start = flight['end']
            legs.append(flight)
        # Return after a real unload and verify the marker in a newly delivered packet.
        assert (0, 0) not in c.loaded
        c.move(.5, 180., .5)
        c.wait_for(lambda: c.center == (0, 0) and c.batch is None and c.loaded.keys() == home,
                   'reloading home', 90)
        marker = block_state(c.loaded[0, 0], *MARK)
        print('Marker', marker, flush=True)
        state = c.residency()
        assert not state['pending'] and state['restored'] > 0, state
    assert binary == digest(exe)
    if trace:
        ns = metrics['flight_ns']
        metrics['longest_interval'] = interval_detail(ns)
        assert len(ns) == metrics['all_ticks']['count']
        assert sum(work > 50_000_000 for _, _, work in ns) == metrics['all_ticks']['over50']
        for flight in legs:
            flight['server'] = timing(ns, flight['clocks'])
            print('Server', flight['speed'], flight['server'], flush=True)
    cadence = metrics['cadence_us']
    assert cadence['intervals'] == metrics['all_ticks']['count']-1
    server_tps = round(cadence['intervals']*1e6/cadence['elapsed'], 5)
    report = dict(binary=binary, seed=34, setup=options, distance=distance, chunks=len(home),
                  server_tps=server_tps, idle_tps=round(idle_tps, 4), startup=c.stats, marker=marker,
                  final=state, metrics=metrics, flights=legs,
                  sample_fields=['gap_ms', 'cx', 'cz', 'missing', 'nearby', 'underfoot'])
    with output.open('x') as out:
        json.dump(report, out, indent=2)
        out.write('\n')
    print('Distance', distance, 'TPS', server_tps, 'Ticks', metrics['all_ticks'], 'Peak MiB',
          round(metrics['VmHWM_KiB']/1024, 2), flush=True)
    assert metrics['save_images']['failed'] == 0 and metrics['save_images']['staged'] > 0
    assert metrics['sky_light_workers'] and metrics['terrain_work']['mode'] == 3
    assert marker == 34989, ('Expected waxed bulb on return', marker)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('distance', type=int, choices=range(3, 17))
    parser.add_argument('output', type=Path)
    parser.add_argument('speeds', type=int, nargs='+')
    parser.add_argument('--seconds', type=int, default=12)
    parser.add_argument('--exe', type=Path, default=REPORT.parent/'bam-arm64')
    parser.add_argument('--smooth-unload', action='store_true')
    parser.add_argument('--arenas', type=int, choices=(4, 8), default=8)
    parser.add_argument('--trace', action='store_true', help='Require clock-aligned server timings')
    args = parser.parse_args()
    if not __debug__ or not 8 <= args.seconds <= 90 or any(s < 5 or s > 100 for s in args.speeds):
        parser.error('Enable assertions and use 8 to 90 seconds at 5 to 100 blocks/s')
    if args.seconds*len(args.speeds) > 200 or args.output.exists():
        parser.error('Use up to 200 seconds in flight and a new output path')
    if args.seconds*sum(args.speeds)*.85 <= 16*(args.distance+2):
        parser.error('Choose a route long enough to unload the home marker')
    sweep(args.host, args.distance, args.speeds, args.seconds, args.output, args.exe,
          args.smooth_unload, args.trace, args.arenas)
