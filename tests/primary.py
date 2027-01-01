#!/usr/bin/env python3
"""Check the primary server with one ordinary guest. No edits or operator commands."""
from argparse import ArgumentParser
from contextlib import closing
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import base64
import json
import re
import struct

from beichen_dimension_route import Reader
from beichen_dimensions import HOME
from protocol import Client, string, window


class Guest(Reader):
    brand = None

    def recv(self):
        kind, data = super().recv()
        if self.state == 'configuration' and kind == 1 and data.startswith(string('minecraft:brand')):
            self.brand = data
        return kind, data

    def send(self, kind, body=b''):
        # Request the maximum to exercise the server-side burst ceiling.
        if self.state == 'play' and kind == 11:
            body = struct.pack('>f', 64.)
        return super().send(kind, body)


def verify(addr, expected=None, *, description='mc264-server-blood | Java 26.4.1'):
    with closing(Client(addr)) as c:
        online = c.status()
        icon = Path(__file__).resolve().parents[1] / 'assets/server-icon.png'
        assert c.favicon == 'data:image/png;base64,' + base64.b64encode(icon.read_bytes()).decode()
        assert c.description == {'text': description}, c.description
    with closing(Guest(addr, None, 'BamHealth')) as c:
        c.login()
        assert c.brand == string("minecraft:brand") + string("mc264-server-blood")
        assert len(c.tables) == 34 and len(c.tags) == 807
        c.phase('join')
        difficulty = ('peaceful','easy','normal','hard')[c.initial[11][0]]
        assert c.world == HOME and c.pos and c.center in c.loaded
        assert all(string(s) in c.initial[17] for s in ('bam', 'stats', 'chunks', 'spawn', 'fortress', 'bastion'))
        limit = c.limit
        assert 3 <= limit <= 16 and (expected is None or limit == expected), (limit, expected)
        for distance in (limit, 2):
            c.settings(distance)
            c.phase(f'distance {distance}')
            assert c.radius == distance and c.loaded.keys() == window(c.center, distance)
        assert c.forgotten and c.batches and 0 < max(c.batches) <= 64
        # Verify the legacy shortcut still works without advertising it.
        for name, expected in [('chunks', b'Overworld |'), ('stats', b'mc264-server-blood'),
                               ('arm', b'Terrain workers'), ('bam', b'Terrain workers')]:
            c.feedback.clear()
            c.issue(name)
            c.await_result(lambda: any(expected in msg for msg in c.feedback), name, 10)
        panel = next(v for v in c.feedback if b'Terrain workers' in v)
        perf = re.search(rb'(\d+\.\d) TPS \| p95 (\d+\.\d) ms \| (\d+)/(\d+) over budget', panel)
        config = re.search(rb'Terrain workers (\d+) \| View (\d+) \| Simulation (\d+) \| Saves (\d+) queued, (idle|writing)', panel)
        assert perf and config, 'Missing /bam measurements'
        workers, reported_view, simulation, queued = map(int, config.groups()[:4])
        assert (workers, reported_view, simulation) == (4, limit, 3)
        late, samples = map(int, perf.groups()[2:])
        assert 0 <= late <= samples and 0 < samples <= 64
        reading = dict(tps=float(perf[1]), p95_ms=float(perf[2]), over_budget=late, samples=samples,
                       queued=queued, writer=config[5].decode())
        return dict(version='26.4.1', protocol=779, brand='mc264-server-blood', icon_bytes=icon.stat().st_size,
                    difficulty=difficulty, view=limit, simulation=simulation, workers=workers, bam=reading,
                    registries=len(c.tables), tags=len(c.tags),
                    online_before=online, received=len(c.received), forgotten=len(c.forgotten),
                    final=len(c.loaded), max_batch=max(c.batches))


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('address', type=IPv4Address)
    p.add_argument('--report', type=Path)
    p.add_argument('--distance', type=int, choices=range(3, 17), help='Require this configured view')
    p.add_argument('--difficulty', choices=('peaceful','easy','normal','hard'))
    args = p.parse_args()
    networks = ('127.0.0.1/32', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')
    if not __debug__ or not any(args.address in IPv4Network(n) for n in networks):
        p.error('Use assertions and a trusted LAN or loopback host')
    result = verify((str(args.address), 25565), args.distance)
    if args.difficulty:
        assert result['difficulty'] == args.difficulty, result
    print(json.dumps(result, indent=2))
    if args.report:
        args.report.write_text(json.dumps(result, indent=2)+'\n')
