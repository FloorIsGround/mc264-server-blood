#!/usr/bin/env python3
"""Verify a 21 by 21 area around the origin of a stopped Java reference world."""
from argparse import ArgumentParser
from array import array
from contextlib import closing, contextmanager
from pathlib import Path
from time import monotonic
import json
import re
import shlex
import subprocess

from anvil import read_column
from protocol import Client, block, unvar
from reference import ROOT, arm64, digest, native
from terrain_report import column
from travel import block_state, command, settled, shift


DEFAULT = ROOT / '.tools/reference/seed34/dimensions/minecraft/overworld/region'


def signatures(region):
    return {path.name: digest(path) for path in sorted(region.glob('r.*.mca'))}


@contextmanager
def transfer_fixture(host):
    """Send only our four disposable reference files to a private scratch directory."""
    if not host or host.startswith('-'):
        raise ValueError('Expected a test host')
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    files = [f'r.{x}.{z}.mca' for x in (-1, 0) for z in (-1, 0)]
    for name in files:
        path = DEFAULT / name
        assert path.is_file() and not path.is_symlink() and path.stat().st_size < 16 * 1024 * 1024
    staging = subprocess.check_output(ssh + [
        'set -eu; umask 077; cd "$HOME/bloodcraft"; mkdir -p probes; mktemp -d "$PWD/probes/region.XXXXXXXX"'
    ], text=True).strip()
    if not re.fullmatch(r'/[^\n]+/bloodcraft/probes/region\.[a-zA-Z0-9]{8}', staging):
        raise RuntimeError('Unexpected SSH scratch directory')
    folder = shlex.quote(staging)
    manifest = ''.join(f'{digest(DEFAULT / n)}  {n}\n' for n in files).encode()
    verify_copy = ssh + [f'cd {folder} && sha256sum --quiet --check -']
    try:
        with subprocess.Popen(['tar', '-C', DEFAULT, '-cf', '-', *files], stdout=subprocess.PIPE) as archive:
            subprocess.run(ssh + [f'cd {folder} && tar -xf -'], stdin=archive.stdout, check=True)
            assert archive.wait() == 0
        subprocess.run(verify_copy, input=manifest, check=True)
        yield staging
        subprocess.run(verify_copy, input=manifest, check=True)
    finally:
        subprocess.run(ssh + [f'cd {folder} && rm -f -- {" ".join(files)} && cd .. && rmdir -- {folder}'],
                       check=True)


def verify(folder, host=None, remote='', persistent=None):
    before = signatures(folder)
    assert before, 'No offline region files found'
    arch = 'arm64' if host else 'amd64'
    binary_hash = digest(ROOT / f'build/workshop-{arch}')

    @contextmanager
    def launch():
        if persistent:
            with persistent() as address:
                yield address, None
        else:
            with arm64(host, binary_hash, remote) if host else native(folder) as endpoint:
                yield endpoint

    visited = set()
    checked = 0
    with launch() as (address, _), closing(Client(address)) as c:
        c.join('TransportProbe', 3)
        initial = c.loaded[(0, 0)]
        route = [(0, 0), (-6, -6), (-6, 0), (-6, 6), (0, 6), (6, 6), (6, 0), (6, -6), (0, -6)]
        for cx, cz in route:
            if (cx, cz) != c.center:
                shift(c, cx * 16 + .5, cz * 16 + .5, 3)
            for key in sorted(c.loaded.keys() - visited):
                visited.add(key)
                expected = read_column(folder, *key)
                if expected is None:
                    continue
                packet = column(c.loaded[key], range(68))
                assert array('H', packet['states']) == expected[0], ('block state mismatch', key)
                assert bytes(packet['biomes']) == expected[1], ('biome mismatch', key)
                checked += 1
            print(f'Compared {checked} complete columns at {cx},{cz}', flush=True)
        assert len(visited) == 441 and checked > 0
        # Both preview and converted worlds retain an extended overlay
        # on eviction. Only a converted world retains it after a restart.
        assert shift(c, .5, .5, 3)[0, 0] == initial
        command(c, 'setblock -1 218 -1 copper_bulb')
        update = c.until(9, lambda data: data[:8] == block(-1, 218, -1))
        assert unvar(update[8:])[0] == 34973
        shift(c, 512.5, 512.5, 3)
        loaded = shift(c, .5, .5, 3)
        assert block_state(loaded[-1, -1], -1, 218, -1) == 34973
    with launch() as (address, _), closing(Client(address)) as c:
        restored = c.join('SecondReader')[-1, -1]
        assert block_state(restored, -1, 218, -1) == (34973 if persistent else 0)
        if persistent:
            command(c, 'setblock -1 218 -1 air')
            update = c.until(9, lambda data: data[:8] == block(-1, 218, -1))
            assert unvar(update[8:])[0] == 0
    if persistent:
        with launch() as (address, _), closing(Client(address)) as c:
            restored = c.join('ThirdReader')[-1, -1]
            assert block_state(restored, -1, 218, -1) == 0
    assert signatures(folder) == before
    result = dict(visited=len(visited), compared=checked, state_matches=checked * 98304,
                  biome_matches=checked * 98304, files_unchanged=len(before), overlay_survived_eviction=True,
                  overlay_cleared_by_restart=not persistent, architecture=arch, binary_sha256=binary_hash)
    test = 'region-import' if persistent else 'region-transport'
    (ROOT / f'build/{test}-{arch}.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def residency(host, directory, binary=None):
    binary = binary or digest(ROOT / "build/workshop-arm64")
    with (arm64(host, binary, directory, measurements=True) as (address, sample),
          closing(Client(address)) as c):
        start = monotonic()
        c.join('ViewProbe', 8)
        elapsed = monotonic() - start
        assert settled(c, 329)['visible'] == 329
        sample()
        print(f'ARM64 {binary[:12]}, 329 saved chunks, {elapsed:.3f} s to receive')
    for line in (ROOT / 'build/reference-arm.log').read_text().splitlines():
        if line.startswith(('VmRSS:', 'VmHWM:', 'Threads:', 'Rss:', 'Private_Dirty:')):
            print(line)


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('region', type=Path, nargs='?', default=DEFAULT)
    p.add_argument('--arm-host', help='Test the project fixture on the installed ARM64 build over SSH')
    p.add_argument('--measure', action='store_true', help='Also measure a 329-chunk view on ARM64')
    args = p.parse_args()
    if args.arm_host:
        if args.region != DEFAULT:
            p.error('The SSH test only accepts the disposable reference world.')
        with transfer_fixture(args.arm_host) as directory:
            result = verify(DEFAULT, args.arm_host, directory)
            if args.measure:
                residency(args.arm_host, directory)
    else:
        result = verify(args.region.resolve())
    print(result)
    if args.region == DEFAULT:
        assert result['compared'] == 441
