#!/usr/bin/env python3
"""Compare chest contents on first open and reopen at bastions and villages."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import struct

from beichen import REPORT, candidate, fixture
from beichen_dimensions import END, HOME, NETHER
from beichen_features import key, wire_records
from beichen_fort_loot import Guest
from beichen_reference import read_capture, write_test_operator
from protocol import block, unvar, var
from reference import BUNDLE_DIGEST, PROBE, digest, vanilla


AREAS = ('housing', 'treasure', 'bridge', 'stables', 'village-plains', 'village-snowy', 'village-taiga')


class Visitor(Guest):
    def examine(self, pos, sequence, hold=None):
        self.events_seen.clear()
        payload = b'\0' + block(*pos) + var(1) + struct.pack('>fffBB', .5, 1., .5, 0, 0) + var(sequence)
        self.send(66, payload)
        self.send(13)
        opened = self.await_packet(61, seconds=10)
        menu, rest = unvar(opened)
        kind, _ = unvar(rest)
        assert menu > 0 and kind in (2, 5), ('Unknown chest type', pos, kind)
        body = self.await_packet(19, lambda data: unvar(data)[0] == menu)
        _, rest = unvar(body)
        _, rest = unvar(rest)
        size, items = unvar(rest)
        assert size == 36 + (kind+1)*9, (kind, size)
        self.await_packet(5, lambda data: data == var(sequence))
        if hold is not None:
            hold(menu)
        self.send(19, var(menu))
        self.send(13)
        return dict(kind=kind, bytes=len(items), slots=size-36, payload=sha256(items).hexdigest())

    def visit_site(self, control, console):
        self.login()
        self.phase('Overworld')
        x, z = control['center']
        world = control['world']
        assert world in (NETHER, HOME)
        if world == HOME:
            self.visit((END, 100, 154, 0), console)
        arrival = self.visit((world, x*16+8, 160, z*16+8), console)
        assert arrival['packets'].keys() == control['packets'].keys()
        family = 'bastion_' if world == NETHER else 'village/'
        chests = sorted(p for p, marker in control['markers'].items()
                        if marker[0] == 'minecraft:chest' and marker[1]
                        and marker[1].startswith('minecraft:chests/'+family))
        assert chests
        results = []
        for i, p in enumerate(chests):
            x, y, z = p
            tx, ty, tz = x+.5, float(y+1), z+.5
            move = f'tp {PROBE} {tx} {y+1} {tz}'
            if console is not None:
                console(f'execute in {world} run {move}')
            else:
                self.issue(move)
            self.phase(f'chest {i+1}', key(p), (tx, ty, tz))
            ident, nbt = wire_records(self.loaded[key(p)])[p]
            assert ident == 1 and 'Items' not in nbt and 'LootTableSeed' not in nbt
            row = self.examine(p, 50 + i*2)
            assert self.examine(p, 51 + i*2) == row, ('Reopened inventory changed', p)
            print(p, row['slots'], row['bytes'], row['payload'][:12], flush=True)
            results.append(dict(position=list(p), table=control['markers'][p][1], **row))
        return results


@contextmanager
def session(host, seed):
    if host:
        ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
        with fixture(ssh, full=True) as place:
            write_test_operator(ssh, place[0])
            with candidate(host, 'vanilla', 4, 3, full=True, reuse=place, seed=seed, simulation=3) as addr:
                yield addr, None
    else:
        with vanilla(seed=seed, distance=3) as server:
            yield server


def prefix(site, label):
    if site.startswith('village-'):
        return REPORT / f'village-loot-{site.removeprefix("village-")}-{label}'
    return REPORT / f'bastion-loot-{site}-{label}'


def probe(site, host):
    control = read_capture('area-'+site)
    output = prefix(site, 'arm64' if host else 'java')
    source = REPORT.parent/'bam-arm64'
    binary = digest(source) if host else BUNDLE_DIGEST
    trace = output.with_suffix('.txt')
    with session(host, control['seed']) as (endpoint, console):
        with trace.open('w') as stream, closing(Visitor(endpoint, stream)) as c:
            rows = c.visit_site(control, console)
    if host:
        assert digest(source) == binary
    data = dict(version=BUNDLE_DIGEST, binary=binary, site=site, trace=digest(trace), rows=rows)
    output.with_suffix('.json').write_text(json.dumps(data, indent=2)+'\n')


def compare(site):
    def load(label, expected):
        src = prefix(site, label)
        data = json.loads(src.with_suffix('.json').read_text())
        assert data['site'] == site and data['version'] == BUNDLE_DIGEST and data['binary'] == expected
        assert data['trace'] == digest(src.with_suffix('.txt'))
        return data['rows']
    java = load('java', BUNDLE_DIGEST)
    arm = load('arm64', digest(REPORT.parent/'bam-arm64'))
    assert len(java) == len(arm) > 0
    diff = [a['position'] for a, b in zip(java, arm, strict=True) if a != b]
    print(site, len(java)-len(diff), '/', len(java), 'matching inventories. Differences', diff, flush=True)
    return diff


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--reference', action='store_true')
    mode.add_argument('--host')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('areas', nargs='+', choices=AREAS)
    args = parser.parse_args()
    if not __debug__ or not (args.reference or args.host or args.check) or (args.host and args.host.startswith('-')):
        parser.error('Choose the reference, an ARM host or saved recordings with --check')
    missed = {}
    for site in args.areas:
        if args.reference or args.host:
            probe(site, args.host)
        if args.check:
            missed[site] = compare(site)
    assert not any(missed.values()), missed
