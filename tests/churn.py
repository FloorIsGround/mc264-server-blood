#!/usr/bin/env python3
"""Drive view changes while earlier work is still outstanding, without editing a world."""
from argparse import ArgumentParser
from contextlib import closing
from time import sleep
import struct

from protocol import Client, window
from travel import counts, settled, shift


def check_churn(address, radius=8):
    size = len(window((0, 0), radius))
    with closing(Client(address)) as fast, closing(Client(address)) as observer:
        fast.join('FastRover', radius)
        reference = observer.join('Stationary', 2)
        # Move repeatedly while generation and compression are still in
        # flight. A TCP receive can see any number of these frames at once.
        for k in range(30):
            fast.move(16 * (k + 15) + .25, 220, -.25 - 16 * (k % 5))
            sleep(.011)
        destination = (-1874999, 1874998)
        fast.move(-29999982.75, 220, 29999982.75)
        first = fast.await_window(destination, radius)
        isolated = settled(fast, size + len(reference))
        assert isolated['unloaded'] == len(fast.forgotten)
        assert len(fast.received) - len(fast.forgotten) == size
        assert not observer.forgotten and observer.loaded == reference
        # One player can release every shared chunk without the remaining
        # player seeing a resend, duplicate or an unexpected forget.
        assert counts(observer)['visible'] == len(reference)
        assert not observer.forgotten and len(observer.received) == len(reference)
        assert shift(fast, 29999982.75, -29999982.75, radius)
        assert shift(fast, -29999982.75, 29999982.75, radius) == first
        observer.close()
        settled(fast, size + 1)
        shift(fast, .5, .5, radius)
        assert all(fast.loaded[key] == value for key, value in reference.items())
        final = settled(fast, size)
        assert final['unloaded'] == len(fast.forgotten)
        assert final['visible'] == size
        print(f'PASS rapid travel, both world corners, shared eviction, final {size} visible, '
              f'{len(fast.forgotten)} correctly unloaded, {final["evicted"]} evicted')


def check_pacing(address):
    # Stall one client's feedback after the first batch of a new view.
    with closing(Client(address)) as slow, closing(Client(address)) as fast:
        slow.join('SlowView', 2)
        slow.settings(5)
        while slow.pump(feedback=None)[0] != 13:
            pass
        fast.join('Independent', 2)
        assert len(fast.loaded) == 49
        # Flush feedback for all outstanding batches, then measure only
        # new batches after an ordered ping barrier.
        for _ in range(3):
            slow.send(11, struct.pack('>f', .5))
        slow.send(38, b'round123')
        while True:
            kind, data = slow.pump(feedback=.5)
            if kind == 64 and data == b'round123':
                break
        before = len(slow.batches)
        for _ in range(200):
            slow.pump(feedback=.5)
            if len(slow.batches) - before >= 4:
                break
        assert slow.batches[before:] == [1] * 4, slow.batches
        slow.send(11, struct.pack('>f', 20.))
        slow.await_window((0, 0), 5)
        print('PASS a delayed client, independent join, fractional feedback and rate recovery')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('port', type=int)
    parser.add_argument('--radius', type=int, choices=range(2, 11), default=8)
    args = parser.parse_args()
    if args.port == 25565:
        parser.error('Select a disposable test port.')
    check_churn((args.host, args.port), args.radius)
    check_pacing((args.host, args.port))
