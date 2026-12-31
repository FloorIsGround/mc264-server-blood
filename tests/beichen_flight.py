#!/usr/bin/env python3
"""Fly a timed route on the LAN, with simultaneous terrain decoding and acknowledgements."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from math import ceil, floor, hypot
from pathlib import Path
from select import select
from statistics import median
from time import monotonic
import json

from beichen import REPORT, candidate, fixture
from beichen_reference import write_test_operator
from beichen_long_route import MARK, Scout
from protocol import window
from reference import PROBE, digest
from travel import block_state, command


# A straight leg across the signed boundary and two oblique legs. No pauses
# at the corners. All points are in block units, measured from the home block.
ROUTE = [(-448, 0), (-192, 256), (0, 0)]
TICK = .05


class Reader:
    """Keep unread bytes visible to select between complete packet frames."""
    def __init__(self, sock):
        self.sock = sock
        self.data = bytearray()
        self.offset = 0

    def close(self):
        self.data.clear()

    def ready(self, seconds):
        return self.offset < len(self.data) or bool(select([self.sock], [], [], max(0, seconds))[0])

    def read(self, size):
        while len(self.data) - self.offset < size:
            more = self.sock.recv(65536)
            if not more:
                raise EOFError('Peer left during flight')
            if self.offset:
                del self.data[:self.offset]
                self.offset = 0
            self.data.extend(more)
        start = self.offset
        self.offset += size
        return bytes(self.data[start:self.offset])


@contextmanager
def flight_world(host,*args,**options):
    """Give the setup client teleport access in its disposable world only."""
    if not host or host.startswith('-'):
        raise ValueError('Invalid host')
    ssh=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',host]
    with fixture(ssh,full=True) as work:
        write_test_operator(ssh,work[0])
        with candidate(host,*args,reuse=work,**options) as endpoint:
            yield endpoint


class Pilot(Scout):
    def __init__(self, addr):
        super().__init__(addr, False)
        self.name = PROBE
        self.file.close()
        self.file = Reader(self.sock)
        self.timed = False
        self.max_window = 0
        self.center_misses = 0
        self.clocks = []

    def move(self,x,y,z):
        if self.timed:
            # The flight itself always uses ordinary movement with both
            # movement rules enabled. Corrections still fail the test.
            return super().move(x,y,z)
        previous=len(self.teleports)
        command(self,f'tp {self.name} {x} {y} {z}')
        self.send(13)
        self.wait_for(lambda:len(self.teleports)>previous and self.pos==(x,y,z),
                      'setup teleport',50)

    def recv(self):
        kind, body = super().recv()
        if self.timed and self.state == 'play' and kind == 116:
            self.clocks.append((monotonic(), int.from_bytes(body[:8], 'big', signed=True)))
        return kind, body

    def observe(self):
        kind = super().observe()
        if self.timed:
            if kind == 47:
                assert self.received[-1] in window(self.center, self.radius), ('stale send', self.center, self.received[-1])
                self.max_window = max(self.max_window, len(self.loaded))
            if kind == 97 and self.center not in self.loaded:
                self.center_misses += 1
        return kind

    def listen_until(self, until):
        while monotonic() < until:
            if not self.file.ready(until - monotonic()):
                continue
            self.observe()


def frames(speed, route=ROUTE):
    x, z = 0, 0
    for leg, (nx, nz) in enumerate(route):
        count = ceil(hypot(nx-x, nz-z) / (speed*TICK))
        for step in range(1, count+1):
            yield leg, x + (nx-x)*step/count + .5, z + (nz-z)*step/count + .5
        x, z = nx, nz


def fly(c, speed, distance, route=ROUTE):
    c.travel_to('login')
    c.travel_to('origin', (0, 0), y=66.)
    assert block_state(c.loaded[0, 0], *MARK) == 0
    # Waxed copper stays unchanged under random ticks during a long run.
    c.edit(MARK, 1661, 34989, 51)
    c.move(.5, 180., .5)
    c.travel_to('expand', distance=distance)
    home = window((0, 0), distance)
    assert c.loaded.keys() == home
    c.listen_until(monotonic()+.3)
    sent, gone, bytes_before, teleports = len(c.received), len(c.forgotten), c.wire, len(c.teleports)
    report = []
    started = monotonic()
    c.timed = True
    previous = started
    next_frame = started
    for leg, x, z in frames(speed, route):
        c.listen_until(next_frame)
        now = monotonic()
        requested = floor(x/16), floor(z/16)
        wanted = window(requested, distance)
        missing = wanted - c.loaded.keys()
        nearby = sum((requested[0]+dx, requested[1]+dz) not in c.loaded
                     for dx in (-1, 0, 1) for dz in (-1, 0, 1))
        lag = max(abs(requested[0]-c.center[0]), abs(requested[1]-c.center[1]))
        report.append(dict(leg=leg, x=round(x, 3), z=round(z, 3), gap_ms=round((now-previous)*1000, 2),
                           missing=len(missing), nearby=nearby, underfoot=requested in missing, lag=lag))
        if now > next_frame + TICK:
            next_frame = now
        next_frame += TICK
        previous = now
        c.move(x, 180., z)
    end = monotonic()
    # Use the server's world clock during actual movement. Packet counts
    # measure the input rate and would hide stalls in the simulation.
    clocks = c.clocks.copy()
    assert len(clocks) >= 3
    assert all(b[1] - a[1] == 20 for a, b in zip(clocks, clocks[1:])), clocks
    intervals = [(b[0] - a[0])*1000 for a, b in zip(clocks, clocks[1:])]
    ticks = clocks[-1][1] - clocks[0][1]
    elapsed = clocks[-1][0] - clocks[0][0]
    c.wait_for(lambda: c.center == (0, 0) and c.batch is None and c.loaded.keys() == home,
               'settling after the last turn', 90)
    complete = monotonic()
    c.timed = False
    counts = dict(seconds=round(end-started, 3), settle_ms=round((complete-end)*1000, 2),
                  frames=len(report), lost_center_packets=c.center_misses, maximum_loaded=c.max_window,
                  unique=len(set(c.received)), received=len(c.received)-sent, forgotten=len(c.forgotten)-gone,
                  wire_bytes=c.wire-bytes_before, corrections=len(c.teleports)-teleports)
    counts.update(world_ticks=ticks, clock_seconds=round(elapsed, 4), tps=round(ticks / elapsed, 4),
                  longest_20_ticks_ms=round(max(intervals), 2),
                  p95_20_ticks_ms=round(sorted(intervals)[len(intervals)*95//100], 2))
    gaps = sorted(r['gap_ms'] for r in report[1:])
    counts.update(gap_median=median(gaps), gap_max=max(gaps), gap_100ms=sum(q>100 for q in gaps))
    for k in ('missing', 'nearby', 'lag', 'underfoot'):
        values = sorted(int(f[k]) for f in report)
        counts[k] = dict(any=sum(v > 0 for v in values), p95=values[len(values)*95//100], peak=values[-1])
    marker = block_state(c.loaded[0, 0], *MARK)
    assert marker == 34989, ('Expected waxed bulb after continuous travel', marker)
    c.move(.5, 66., .5)
    c.edit(MARK, None, 0, 52)
    c.listen_until(monotonic()+1.5)
    counts['resident'] = c.residency()
    return counts, report, clocks


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('--output', type=Path, help='New JSON file for a named trial')
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--worker-sky', action='store_true')
    parser.add_argument('--share-terrain', type=int, default=0, choices=range(4))
    parser.add_argument('--stage-regions', action='store_true', help='Prepare region images on the save worker')
    parser.add_argument('--batch-light', action='store_true')
    parser.add_argument('--flight-lead', type=int, choices=range(4), default=0)
    parser.add_argument('--terrain-lanes', type=int, choices=(4, 6, 8), default=4)
    parser.add_argument('--save-batch-frames', type=int, default=0, choices=(0, 8, 16))
    parser.add_argument('--no-pacing', action='store_true', help='Use independent per-frame waits')
    parser.add_argument('--route-scale', type=int, default=1, choices=(1, 2, 3), help='Multiply all leg lengths')
    parser.add_argument('--speed', type=float, default=21.75, help='Blocks per second')
    parser.add_argument('--distance', type=int, default=4, choices=range(3, 17))
    parser.add_argument('--strict', action='store_true', help='Require the nine nearest columns at every sample')
    args = parser.parse_args()
    if not __debug__ or not 6 <= args.speed <= 80 or not args.host or args.host.startswith('-'):
        parser.error('Use assertions, a valid SSH host and a speed from 6 to 80')
    route = [(x * args.route_scale, z * args.route_scale) for x, z in ROUTE]
    if sum(1 for _ in frames(args.speed, route)) > 7400:
        parser.error('This route would exceed the private server lifetime. Increase speed or reduce --route-scale.')
    if args.save_batch_frames and not args.stage_regions:
        parser.error('Save batches require --stage-regions')
    if args.output and args.output.exists():
        parser.error('Choose an unused trial file')
    binary = digest(REPORT.parent/'bam-arm64')
    metrics = {}
    with flight_world(args.host, 'vanilla', 4, args.distance, full=True, simulation=3,
                   metrics=metrics, workers=args.workers, workshop=True, worker_sky=args.worker_sky,
                   share_terrain=args.share_terrain, stage_regions=args.stage_regions,
                   flight_lead=args.flight_lead, terrain_lanes=args.terrain_lanes, batch_light=args.batch_light,
                   save_batch_frames=args.save_batch_frames, pace_ticks=not args.no_pacing,
                   arenas=8) as addr, closing(Pilot(addr)) as c:
        summary, samples, clocks = fly(c, args.speed, args.distance, route)
    assert binary == digest(REPORT.parent/'bam-arm64')
    opts = dict(vars(args), arenas=8)
    del opts['host'], opts['output']
    data = dict(binary=binary, setup=opts, route=route, summary=summary, samples=samples, metrics=metrics)
    name = (f'flight-{binary[:12]}-d{args.distance}-w{args.workers or 0}-s{args.speed:g}'
            f'-m{args.share_terrain}' + ('-sky' if args.worker_sky else ''))
    if args.stage_regions:
        name += '-staged'
    if args.save_batch_frames:
        name += f'-batch{args.save_batch_frames}'
    if args.terrain_lanes != 4 or args.flight_lead:
        name += f'-tasks{args.terrain_lanes}-lead{args.flight_lead}'
    if args.batch_light:
        name += '-grouped-light'
    if args.no_pacing:
        name += '-unpaced'
    if args.route_scale != 1:
        name += f'-route{args.route_scale}'
    data['clock_samples'] = [(round(t - clocks[0][0], 6), age) for t, age in clocks]
    if cadence := metrics.get('cadence_us'):
        assert cadence['intervals'] == metrics['all_ticks']['count'] - 1
        summary['server_tps'] = round(cadence['intervals'] * 1_000_000 / cadence['elapsed'], 5)
    with (args.output or REPORT/(name+'.json')).open('x' if args.output else 'w') as out:
        json.dump(data, out, indent=2)
        out.write('\n')
    print('Flight', summary, flush=True)
    print('Travel cores', metrics.get('travel_cpu_cores'), 'Device load', metrics.get('device_busy_percent'),
          'Worst game step (us)', metrics.get('game_us'), flush=True)
    assert summary['received'] == summary['forgotten'] and summary['corrections'] == 0
    assert summary['maximum_loaded'] == len(window((0, 0), args.distance))
    assert not summary['resident']['pending'] and summary['resident']['resident'] <= 2 * summary['maximum_loaded']
    assert metrics['stream']['restored'] > 0 and not summary['underfoot']['peak']
    if args.strict:
        assert not summary['nearby']['peak'] and not summary['lost_center_packets']
    if args.stage_regions or 'save_images' in metrics:
        saved = metrics['save_images']
        print('Save images', saved)
        assert saved['failed'] == 0
        assert bool(saved['staged']) == args.stage_regions
        assert saved['direct'] + saved['staged'] > 0
    if args.share_terrain:
        assert metrics['terrain_work']['mode'] == args.share_terrain
    assert metrics['sky_light_workers'] is args.worker_sky
    print('PASS signed continuous flight, no missing center, old views released, home edit restored')


if __name__ == '__main__':
    main()
