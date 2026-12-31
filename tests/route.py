#!/usr/bin/env python3
"""End-to-end join and travel timings over real TCP using the same fixed route."""
from argparse import ArgumentParser
from contextlib import closing
import hashlib
import json
from statistics import median
import struct
from time import monotonic

from protocol import Client, window
from travel import settled, shift


def measure(address, radius=8):
    result = {}
    with closing(Client(address)) as client:
        digest = hashlib.sha256()
        start = monotonic()
        client.join('TravelProbe', radius, 32.)
        joined = monotonic()
        result['join_ms'] = round((joined - start) * 1000, 2)
        seen = 0
        hops, steps = [], []
        # A short flight, two nonoverlapping regions, and return to spawn.
        for x, z in [(1, 0), (2, 0), (3, 0), (4, 0), (-55, 29), (85, -30), (0, 0)]:
            for pos in sorted(client.received[seen:]):
                digest.update(struct.pack('>ii', *pos))
                digest.update(client.loaded[pos])
            seen = len(client.received)
            then = monotonic()
            shift(client, x * 16 + .5, z * 16 + .5, radius)
            elapsed = (monotonic() - then) * 1000
            (steps if 0 < x <= 4 else hops).append(round(elapsed, 2))
        for pos in sorted(client.received[seen:]):
            digest.update(struct.pack('>ii', *pos))
            digest.update(client.loaded[pos])
        final = settled(client, len(window((0, 0), radius)))
        result.update(total_ms=round((monotonic() - start) * 1000, 2),
                      steps_ms=steps, jumps_ms=hops, step_median_ms=median(steps),
                      jump_median_ms=median(hops), resident=final['resident'],
                      received=len(client.received), unloaded=len(client.forgotten),
                      wire_bytes=client.wire, raw_bytes=client.plain,
                      light_updates=client.packets.count(50), sha256=digest.hexdigest())
    return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('port', type=int)
    parser.add_argument('--radius', type=int, choices=range(2, 11), default=8)
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    args = parser.parse_args()
    if args.port == 25565:
        parser.error('Select a disposable test port.')
    result = measure((args.host, args.port), args.radius)
    result.update(workers=args.workers, radius=args.radius)
    print(json.dumps(result))
