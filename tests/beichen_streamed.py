#!/usr/bin/env python3
"""Exercise the bounded decoration cache with identical requests and different workers."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import json
import os
import struct
import subprocess

from beichen import REPORT
from beichen_data import FULL
from reference import digest


def radial(keys, center):
    """A center-out request wave with stable signed coordinate ties."""
    x, z = center
    # Keep the same tie breaks as xb_world_sim.sort_closest_first.
    def rank(p):
        dx, dz = abs(p[0]-x), abs(p[1]-z)
        return dx*dx+dz*dz, max(dx, dz), p[1], p[0]
    return sorted(keys, key=rank)


def route(x, z, radius=3):
    return radial(((x+i, z+j) for i in range(-radius, radius+1)
                   for j in range(-radius, radius+1)), (x, z))


def traces(long_run):
    yield 'jungle', 34, 'overworld', route(53, 195)
    yield 'basalt', 1, 'the_nether', route(31, -33)
    yield 'end', 34, 'the_end', route(6, 0)
    yield 'settlements', 34, 'overworld', route(1, -27)+route(3, 45)+route(-78, -74)
    if long_run:
        travel = [(x, z) for x in range(-67, 67) for z in (0, -1, 1, -2, 2)]
        yield 'travel', 34, 'overworld', travel + travel[:53] + travel[-29:]


def inspect(exe, folder, runtime, name, seed, world, points, repeat):
    keys = folder / (name+'.keys')
    keys.write_bytes(b''.join(struct.pack('>ii', *p) for p in points))
    row = dict(world=world, seed=seed, length=len(points), seconds=[])
    reference = []
    for attempt in range(1+repeat):
        workers = 4 if attempt else 1
        mode = 'pool' if attempt else 'stream'
        out = folder / (name+'.bin')
        start = monotonic()
        subprocess.run(['nice', '-n', '16', exe, runtime, str(seed), keys, out, world, mode],
                       env=dict(os.environ, BLOOD_THREADS=str(workers)),
                       cwd=folder, check=True, timeout=420)
        row['seconds'].append(round(monotonic()-start, 3))
        packets = []
        with out.open('rb') as stream:
            for p in points:
                size, = struct.unpack('>I', stream.read(4))
                assert 0 < size < 2097152
                payload = stream.read(size)
                assert len(payload) == size and struct.unpack_from('>ii', payload) == p
                packets.append(sha256(payload).hexdigest())
            assert not stream.read()
        if not attempt:
            reference = packets
            row['digest'] = digest(out)
        else:
            errors = [(i, points[i]) for i, (a, b) in enumerate(zip(reference, packets, strict=True)) if a != b]
            assert not errors, (name, attempt, len(errors), errors[:8])
            assert digest(out) == row['digest']
        print(name, len(points), mode, attempt, row['seconds'][-1], row['digest'][:12], flush=True)
    return row


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('--exe', type=Path, default=REPORT/'bam_columns-amd64')
    p.add_argument('--runtime', type=Path, default=FULL)
    p.add_argument('--output', type=Path)
    p.add_argument('--repeat', type=int, default=2)
    p.add_argument('--travel', action='store_true')
    p.add_argument('--only', nargs='+')
    a = p.parse_args()
    if not __debug__ or a.repeat < 1:
        p.error('Use assertions and at least one repeat')
    exe = a.exe.resolve(strict=True)
    data = a.runtime.resolve(strict=True)
    results = dict(native=digest(exe), tests={})
    with TemporaryDirectory(dir=REPORT) as tmp:
        for key, *args in traces(a.travel):
            if not a.only or key in a.only:
                results['tests'][key] = inspect(exe, Path(tmp), data, key, *args, a.repeat)
    assert results['native'] == digest(exe)
    assert results['tests'] and (not a.only or set(a.only) == results['tests'].keys())
    if a.output:
        with a.output.open('x') as stream:
            json.dump(results, stream, indent=2)
            stream.write('\n')
