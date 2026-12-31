#!/usr/bin/env python3
"""Record complete view footprints sent by a stock 26.4.1 server."""
from contextlib import closing

from protocol import WIDTHS, window
from reference import Observer, vanilla


def check():
    with vanilla(distance=16) as (address, _), closing(Observer(address)) as c:
        c.login()
        assert c.limit == 16, c.info
        c.phase('spawn')
        origin = c.center
        for distance in [*range(3, 17), 10, 2]:
            c.settings(distance)
            phase = c.phase(f'distance {distance}', origin)
            assert phase['radius'] == distance and phase['loaded'] == window(origin, distance)
            rows = [sum(z == origin[1] + dz for _, z in phase['loaded']) for dz in range(distance+2)]
            print(distance, len(phase['loaded']), rows, flush=True)
            assert rows == WIDTHS[distance]


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run with assertions')
    check()
