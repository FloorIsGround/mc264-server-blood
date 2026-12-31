#!/usr/bin/env python3
"""Bounded travel test for the TV box. No edits or writes to the test world."""
import argparse
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from protocol import Client, string, window
from travel import settled, shift


def compare(address, players, radius):
    phase = threading.Barrier(players, timeout=25)
    window_size = len(window((0, 0), radius))
    origins = set()
    results = {}

    def drive(index):
        try:
            with closing(Client(address)) as c:
                c.sock.settimeout(15)
                phase.wait()
                start = time.monotonic()
                c.join(f'Rover{index:02}', radius)
                initial = hashlib.sha256(c.loaded[0, 0]).digest()
                joined = time.monotonic()
                phase.wait()
                # Step together, split into independent regions, return as a
                # group and leave the initial window resident only once.
                shift(c, 17 + index % 6, 2, radius)
                phase.wait()
                shift(c, -1000 - index * 450, 1000 + index * 610, radius)
                phase.wait()
                if index == 0:
                    results['apart'] = settled(c, players * window_size + 1)
                phase.wait()
                shift(c, .5 + index % 5, .5, radius)
                assert initial == hashlib.sha256(c.loaded[0, 0]).digest()
                phase.wait()
                if index == 0:
                    results['together'] = settled(c, window_size)
                    time.sleep(max(.6, 5.5 - (time.monotonic() - start)))
                    c.send(7, string('stats'))
                    for _ in range(2048):
                        if c.pump()[0] == 125 and 'chunk threads' in c.chat[-1]:
                            results['stats'] = c.chat[-1]
                            break
                    assert 'stats' in results
                phase.wait()
                return initial, dict(join_ms=round((joined - start) * 1000), received=len(c.received),
                                     unloaded=len(c.forgotten), wire_bytes=c.wire)
        except Exception:
            phase.abort()
            raise

    with ThreadPoolExecutor(max_workers=players) as executor:
        tasks = [executor.submit(drive, i) for i in range(players)]
        finished = []
        for task in tasks:
            try:
                finished.append(task.result())
            except threading.BrokenBarrierError:
                continue
        assert len(finished) == players
        origins.update(digest for digest, _ in finished)
        assert len(origins) == 1
        results.update(players=players, radius=radius, clients=[m for _, m in finished])
        assert all(m['received'] - m['unloaded'] == window_size for _, m in finished)
        print(json.dumps(results))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('host')
    p.add_argument('port', type=int)
    p.add_argument('--players', type=int, choices=range(2, 9), default=4)
    p.add_argument('--radius', type=int, choices=range(2, 11), default=6)
    args = p.parse_args()
    if args.port == 25565:
        p.error('Select a disposable port.')
    compare((args.host, args.port), args.players, args.radius)
