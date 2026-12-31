#!/usr/bin/env python3
"""Convert a disposable stopped world. Exercise worker determinism and offline restarts."""
from argparse import ArgumentParser
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import re
import shutil
import struct
import subprocess
import zlib

from local import ROOT, server
from reference import digest
from region_transport import DEFAULT, signatures, transfer_fixture, verify
from restart import hardware

NAMES = ['world.bcw', 'world.bcw.d/terrain.bci', 'world.bcw.d/terrain.bcr']


def convert(source, folder, workers, success=True):
    result = subprocess.run([ROOT / 'build/workshop-amd64', '--import-overworld', source, 'world.bcw'],
                            cwd=folder, capture_output=True, text=True, timeout=90,
                            env=dict(os.environ, BLOOD_THREADS=str(workers), BLOOD_SEED='34', BLOOD_ANVIL_REGION=''))
    assert result.returncode == (0 if success else 1), (result.returncode, result.stderr)
    if success:
        assert f'Imported 441 columns, 1408 unfinished,' in result.stderr
        assert f'{workers} worker' in result.stderr
        print(result.stderr.strip())


def confirm_table(folder):
    manifest, table, terrain = [(folder / name).read_bytes() for name in NAMES]
    assert manifest[:4] == b'BCW4' and len(manifest) == 23
    assert struct.unpack_from('>II', manifest, 15) == (zlib.crc32(table), zlib.crc32(manifest[:19]))
    assert terrain.startswith(b'BCR1') and table.startswith(b'BCI1')
    count, skipped, size = struct.unpack_from('>IIQ', table, 4)
    assert (count, skipped, size) == (441, 1408, len(terrain))
    cursor = 4
    offsets = {}
    for x, z, offset, amount, crc in struct.iter_unpack('>iiQII', table[20:]):
        assert cursor == offset and (x, z) not in offsets
        packed = terrain[offset:offset + amount]
        assert zlib.crc32(packed) == crc and len(zlib.decompress(packed)) == 98304 * 3
        offsets[x, z] = offset
        cursor += amount
    assert cursor == len(terrain)
    assert set(offsets) == {(x, z) for x in range(-10, 11) for z in range(-10, 11)}
    return offsets[0, 0]


def refuse_corrupt(folder):
    origin = confirm_table(folder)
    for name, index, message in [(NAMES[1], 20, b'terrain index'), (NAMES[2], origin + 5, b'spawn terrain')]:
        path = folder / name
        good = path.read_bytes()
        bad = good[:index] + bytes([good[index] ^ 1]) + good[index + 1:]
        path.write_bytes(bad)
        failed = subprocess.run([ROOT / 'build/workshop-amd64', '127.0.0.1:0', 'world.bcw'],
                                cwd=folder, capture_output=True, timeout=10, env=dict(os.environ, BLOOD_ANVIL_REGION=''))
        assert failed.returncode == 1 and message in failed.stderr
        assert path.read_bytes() == bad
        path.write_bytes(good)
    print('PASS damaged index and origin data rejected intact')


def check_cpu():
    before = signatures(DEFAULT)
    with TemporaryDirectory(dir=ROOT / 'build') as root:
        folder = Path(root)
        private = folder / 'region'
        private.mkdir()
        for name in before:
            shutil.copyfile(DEFAULT / name, private / name)
        assert signatures(private) == before
        paths = []
        for workers in (1, 4):
            destination = folder / f'save{workers}'
            destination.mkdir()
            convert(private, destination, workers)
            paths.append(destination)
        first, second = paths
        expected = [digest(first / name) for name in NAMES]
        assert expected == [digest(second / name) for name in NAMES]
        convert(private, first, 2, False)
        assert [digest(first / name) for name in NAMES] == expected
        assert signatures(private) == signatures(DEFAULT) == before
        # The conversion input is deliberately absent from its previous path.
        private.rename(folder / 'offline')
        refuse_corrupt(first)
        result = verify(DEFAULT, persistent=lambda: server(second, 2, 'world.bcw'))
        assert [digest(second / name) for name in NAMES] == expected
        assert not list((second / 'world.bcw.d').glob('*.bce'))
        assert result['compared'] == 441
        (ROOT / 'build/import-hashes.json').write_text(json.dumps(dict(zip(NAMES, expected)), indent=2) + '\n')
        print('PASS serial and parallel files identical, overwrite refused, source offline and edit restored')
        return result


def check_box(host):
    with ExitStack() as stack:
        with transfer_fixture(host) as folder:
            start = stack.enter_context(hardware(host, import_dir=folder))
        # Both world launches and all three logins happen after removing
        # the verified remote test copies of the source regions.
        log = (ROOT / 'build/restart-arm64.log').read_text()
        assert 'Imported 441 columns, 1408 unfinished,' in log and '4 workers.' in log
        fingerprints = {name: value for value, name in re.findall(r'^([a-f0-9]{64})  (world\.bcw.*)$', log, re.M)}
        expected = json.loads((ROOT / 'build/import-hashes.json').read_text())
        assert fingerprints == expected, (fingerprints, expected)
        result = verify(DEFAULT, host=host, persistent=start)
        assert result['compared'] == 441
        print('PASS identical ARM64 conversion on four workers, source removed and edits across restarts')
        return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--arm-host', help='Run after the local check and installing the matching ARM64 build')
    args = parser.parse_args()
    print(check_box(args.arm_host) if args.arm_host else check_cpu())
