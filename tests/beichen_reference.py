#!/usr/bin/env python3
"""Compare an isolated ARM64 BeichenMC launch with an actual 26.4.1 server."""
from argparse import ArgumentParser
from contextlib import closing
from hashlib import md5
from uuid import UUID
import gzip
import json
import subprocess

from beichen import REPORT, candidate, fixture
from protocol import string
from reference import BUNDLE_DIGEST, PROBE, Observer, capture, compare, digest, validate_behavior, vanilla


def portable(value):
    # Preserve byte strings, coordinate pairs and integer keys in private
    # recordings without accepting executable deserialization formats.
    if isinstance(value, bytes):
        return {'bytes': value.hex()}
    if isinstance(value, dict):
        return {'pairs': [[portable(k), portable(v)] for k, v in value.items()]}
    if isinstance(value, (set, frozenset)):
        return {'set': [portable(x) for x in sorted(value)]}
    if isinstance(value, tuple):
        return {'tuple': [portable(x) for x in value]}
    if isinstance(value, list):
        return [portable(x) for x in value]
    return value


def restore(item):
    if 'bytes' in item:
        return bytes.fromhex(item['bytes'])
    if 'pairs' in item:
        return dict(item['pairs'])
    if 'set' in item:
        return frozenset(item['set'])
    if 'tuple' in item:
        return tuple(item['tuple'])
    raise ValueError('Unexpected object in local recording')


def write_capture(label, data):
    path = REPORT / f'{label}-recording.json.gz'
    temp = path.with_suffix('.pending')
    with gzip.open(temp, 'wt', compresslevel=2) as out:
        json.dump(portable((BUNDLE_DIGEST, data)), out, separators=(',', ':'))
    temp.replace(path)


def read_capture(label):
    path = REPORT / f'{label}-recording.json.gz'
    with gzip.open(path, 'rt') as inp:
        version, data = json.load(inp, object_hook=restore)
    assert version == BUNDLE_DIGEST
    return data


def write_test_operator(ssh, temp, profile=PROBE):
    if profile not in {PROBE, 'WorkshopProbe'}:
        raise ValueError('Only the two local synthetic profiles are allowed')
    # The offline profile is synthetic and receives level 2 only inside
    # this invocation's empty, loopback-only scratch directory.
    uid = UUID(bytes=md5(('OfflinePlayer:' + profile).encode(), usedforsecurity=False).digest(), version=3)
    entry = dict(uuid=str(uid), name=profile, level=2, bypassesPlayerLimit=False)
    subprocess.run([*ssh, f'umask 077; cd {temp} && test ! -e ops.json && cat >ops.json'],
                   input=json.dumps([entry]) + '\n', text=True, check=True)


def run(host, quick=False):
    if not host or host.startswith('-'):
        raise ValueError('Missing SSH host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    binary = digest(REPORT.parent / 'bam-arm64')
    with fixture(ssh, full=True) as workspace:
        write_test_operator(ssh, workspace[0])
        with candidate(host, 'vanilla', 4, 3 if quick else 10, full=True, reuse=workspace,
                       simulation=5) as address, (
                REPORT / ('comparison-quick.txt' if quick else 'comparison-779.txt')).open('w') as trace:
            if quick:
                with closing(Observer(address, trace)) as player:
                    player.login()
                    player.phase('login')
                    player.send(7, string(f'tp {PROBE} 0.5 160 0.5'))
                    player.send(13)
                    player.phase('test teleport', (0, 0), (.5, 160., .5))
                    print('PASS private test commands and exact teleport')
                return
            result = capture(address, None, test_operator=True, trace=trace)
            assert binary == digest(REPORT.parent / 'bam-arm64'), 'Test executable changed'
            result['binary'] = binary
            write_capture('arm64', result)


def report(check):
    observed = read_capture('arm64')
    result = compare(read_capture('java'), observed)
    result['binary'] = observed['binary']
    result['source'] = BUNDLE_DIGEST
    (REPORT / 'comparison-779.json').write_text(json.dumps(result, indent=2) + '\n')
    print('Matching view updates', result['steps_matching'], '/', result['steps_tested'])
    print('Registries', result['registries'])
    print('Tags', result['tags'])
    print('Player initialization', result['initialization'])
    print('Block checks', result['fixture']['matched'], '/', result['fixture']['checks'])
    print('Block discrepancies', result['fixture']['mismatches'])
    print('Terrain', result['terrain'])
    for phase in result['edits']:
        print('Light', {k: phase[k] for k in ['positions', 'matched', 'sky_matched']})
    if check:
        validate_behavior(result)
        assert result['steps_tested'] == 17
        assert result['fixture']['checks'] == 70
        assert result['terrain']['exact_biome_chunks'] == 98
        print('PASS gameplay comparisons and all 98 biome columns. Block generation is reported separately.')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--reference', action='store_true', help='Collect the Java recording locally')
    parser.add_argument('--host', help='Run a new comparison on an isolated ARM64 host')
    parser.add_argument('--quick', action='store_true', help='Verify fixture setup only')
    parser.add_argument('--compare', action='store_true', help='Report differences from existing recordings')
    parser.add_argument('--check', action='store_true', help='Compare and require the full gameplay regression suite')
    args = parser.parse_args()
    if args.quick and (not args.host or args.reference or args.compare or args.check):
        parser.error('Use --quick with --host by itself')
    if not (args.reference or args.host or args.compare or args.check):
        parser.error('Choose --reference, --host or --compare')
    if args.reference:
        with vanilla() as server:
            write_capture('java', capture(*server))
    if args.host:
        run(args.host, args.quick)
    if args.compare or args.check:
        report(args.check)
