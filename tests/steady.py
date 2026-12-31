#!/usr/bin/env python3
"""Measure CPU after eight separated views finish loading, on the isolated ARM64 port."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from threading import Barrier
import time

from protocol import Client, string
from reference import ROOT, arm64, digest
from travel import settled, shift


def trial(host, binary):
    players = 8
    phase = Barrier(players, timeout=30)
    records = []
    with arm64(host, binary, measurements=True) as (address, sample):
        def player(index):
            try:
                with closing(Client(address)) as c:
                    c.sock.settimeout(20)
                    c.join(f'Stand{index}', 8)
                    phase.wait()
                    shift(c, -1000 - index * 450, 1000 + index * 610, 8)
                    phase.wait()
                    if index == 0:
                        assert settled(c, 2633)['waiting'] == 0
                    phase.wait()
                    # Stationary players tick, respond to keepalives and receive
                    # animal movement. Take all counters on the server clock.
                    start = time.monotonic()
                    then = start
                    if index == 0:
                        before = None
                    for tick in range(240):
                        c.send(13)
                        if tick % 20 == 0:
                            c.send(38, tick.to_bytes(8, 'big'))
                            while True:
                                kind, data = c.pump()
                                if kind == 64 and data == tick.to_bytes(8, 'big'):
                                    break
                        if index == 0 and tick in (10, 80, 150, 220):
                            now = sample()
                            if before is not None:
                                duration = now['uptime'] - before['uptime']
                                usage = (now['cpu_ticks'] - before['cpu_ticks']) / now['clock_ticks'] / duration
                                records.append(dict(elapsed=round(duration, 3), cpu_core_pct=round(100 * usage, 2),
                                                    rss_kib=now['Rss:'], high_water=now['VmHWM:']))
                            before = now
                        then += .05
                        time.sleep(max(0, then - time.monotonic()))
                    if index == 0:
                        c.send(7, string('stats'))
                        for _ in range(512):
                            if c.pump()[0] == 125 and 'chunk threads' in c.chat[-1]:
                                print(json.dumps(dict(binary=binary, players=players, chunks=2633,
                                                      stats=c.chat[-1], samples=records)), flush=True)
                                break
                        else:
                            raise AssertionError('stats unavailable')
                    phase.wait()
            except Exception:
                phase.abort()
                raise

        with ThreadPoolExecutor(max_workers=players) as executor:
            futures = [executor.submit(player, i) for i in range(players)]
            for future in futures:
                future.result()


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    trial(parser.parse_args().host, digest(ROOT / 'build/workshop-arm64'))
