#!/usr/bin/env python3
"""Capture fresh view-8 teleports. Only the isolated 779 JVM records decorator entries."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import json

from beichen import REPORT
from beichen_dimensions import HOME
from beichen_generation_trace import diagnostic, view_file
from beichen_reference import portable
from protocol import string, window
from reference import BUNDLE_DIGEST, Observer, PROBE, vanilla


# Outside spawn, disjoint even including all the adjacent feature owners.
CENTERS = ((67, -91), (53, 195), (-90, 48), (-137, -2), (238, 143), (-211, -357))


def capture(directory, address, console):
    with closing(Observer(address)) as c:
        c.login()
        c.phase('spawn')
        c.settings(8)
        assert c.phase('view 8')['radius'] == 8
        for x, z in CENTERS:
            goal = (16*x+8.5, 210., 16*z+8.5)
            cmd = f'tp {PROBE} {goal[0]} 210 {goal[2]}'
            if console is None:
                c.send(7, string(cmd))
                c.send(13)
            else:
                console(cmd)
            area = c.phase('teleport', (x, z), goal)
            assert area['loaded'] == area['received'] == window((x,z), 8)
            site = dict(center=c.center, packets=c.loaded)
            value = (BUNDLE_DIGEST, HOME, 34, c.tables['minecraft:worldgen/biome'], site)
            with gzip.open(view_file(directory, HOME, x, z), 'xt', compresslevel=1) as f:
                json.dump(portable(value), f, separators=(',', ':'))


def java(directory):
    directory.mkdir(mode=0o700)
    with TemporaryDirectory(dir=REPORT) as tmp:
        args = ['-Dtrace.orderOnly=true', *diagnostic(directory, (), Path(tmp))]
        with vanilla(seed=34, distance=8, diagnostic=args) as (addr, console):
            capture(directory, addr, console)
    starts = (directory/'starts.txt').read_text().splitlines()
    assert starts and len(starts) == len(set(starts))
    print('Java decorator starts', len(starts))


def arm(directory, host, exe):
    from beichen import candidate, fixture
    from beichen_reference import write_test_operator
    from reference import digest
    if not host or host.startswith('-'):
        raise ValueError('Missing SSH host')
    directory.mkdir(mode=0o700)
    stats = dict(binary=digest(exe))
    options = dict(full=True, simulation=3, workers=4, workshop=True, worker_sky=True,
                   share_terrain=3, stage_regions=True, save_batch_frames=16, pace_ticks=True,
                   flight_lead=2, terrain_lanes=8, batch_light=True, smooth_unload=True,
                   arenas=8, guard=True)
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    with fixture(ssh, full=True) as work:
        write_test_operator(ssh, work[0])
        with candidate(host, 'vanilla', 4, 8, metrics=stats, reuse=work, executable=exe, **options) as addr:
            capture(directory, addr, None)
    assert stats['binary'] == digest(exe) and stats['save_images']['failed'] == 0
    (directory/'arm.json').write_text(json.dumps(stats, indent=2)+'\n')


if __name__ == '__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('output', type=Path)
    cli.add_argument('--host')
    cli.add_argument('--exe', type=Path)
    args = cli.parse_args()
    if not __debug__ or bool(args.host) != bool(args.exe):
        cli.error('Use assertions and supply both --host and --exe for a private ARM64 run')
    if args.host:
        arm(args.output.resolve(), args.host, args.exe.resolve(strict=True))
    else:
        java(args.output.resolve())
