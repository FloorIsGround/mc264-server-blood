"""Run a local or isolated ARM64 copy of the same Blood gameplay probe."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import json
import os
import subprocess

import beichen_data
from beichen import fixture, probe_slot
from reference import ROOT, digest


def options(parser):
    parser.add_argument('output', type=Path)
    parser.add_argument('--host', help='Optional ARM64 SSH destination')
    parser.add_argument('--exe', type=Path)
    parser.add_argument('--runtime', type=Path, default=beichen_data.FULL)
    parser.add_argument('--check', action='store_true', help='Require exact matches in every case')
    args = parser.parse_args()
    if not __debug__ or args.output.exists() or (args.host is not None and (not args.host or args.host.startswith('-'))):
        parser.error('Use assertions, a new file and a valid host')
    if args.exe is None:
        arch = 'arm64' if args.host else 'amd64'
        args.exe = ROOT/f'build/bam-probe-{arch}'
    args.exe = args.exe.resolve(strict=True)
    args.runtime = args.runtime.resolve(strict=True)
    args.output = args.output.resolve()
    return args


@contextmanager
def run_probe(args, operation):
    if operation not in ('enchant', 'brew'):
        raise ValueError('Unexpected probe')
    fingerprint = digest(args.exe)
    if args.host is None:
        with TemporaryDirectory(dir=args.output.parent) as temp:
            folder = Path(temp)
            (folder/'vanilla-data').symlink_to(args.runtime, target_is_directory=True)
            resources = folder/'resources'/'menu'/'checks'
            resources.mkdir(parents=True)

            def local(start, data):
                source = folder/f'{start}.jsonl'
                result = folder/f'{start}.txt'
                source.write_bytes(data)
                subprocess.run(['nice', '-n', '17', args.exe, operation, resources, source, result],
                               check=True, cwd=folder, env=dict(os.environ, BLOOD_THREADS='2'), timeout=150)
                return result.read_bytes()

            yield local
    else:
        ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', args.host]
        beichen_data.FULL = args.runtime
        with probe_slot(), fixture(ssh, full=True) as (folder, runtime):
            setup = f'''set -eu
umask 077
test "$(uname -m)" = aarch64
cd {folder}
mkdir -p resources/menu/checks
ln -s -- {runtime} vanilla-data
cat >probe
echo "{fingerprint}  probe" | sha256sum -c --quiet
chmod 700 probe'''
            with args.exe.open('rb') as src:
                subprocess.run(ssh+[setup], stdin=src, check=True, timeout=100)

            def remote(start, data):
                # The path is owned by fixture(). Only integer batch IDs
                # and one of the two fixed operations enter the shell.
                assert type(start) is int and start >= 0
                script = f'''set -eu
umask 077
ulimit -c 0
ulimit -v 900000
cd {folder}
test "$(cat /sys/class/thermal/thermal_zone*/temp |sort -nr|head -1)" -lt 80000
test "$(awk '/^MemAvailable:/ {{print $2}}' /proc/meminfo)" -ge 524288
export BLOOD_THREADS=2 MALLOC_ARENA_MAX=4
gzip -dc >input
nice -n 17 ./probe {operation} resources/menu/checks input out{start} >/dev/null
gzip -c out{start}'''
                packed = subprocess.check_output(ssh+[script], input=gzip.compress(data, 1), timeout=150)
                return gzip.decompress(packed)

            yield remote
    assert digest(args.exe) == fingerprint


def evaluate(args, operation, cases):
    # Keep the input bounded on the low-memory device.
    with run_probe(args, operation) as execute:
        for start in range(0, len(cases), 8192):
            batch = cases[start:start+8192]
            data = ''.join(json.dumps(spec, separators=(',', ':'))+'\n' for spec, _ in batch).encode()
            lines = execute(start, data).decode().splitlines()
            assert len(lines) == 2*len(batch), (start, len(lines))
            for index, (spec, expected) in enumerate(batch):
                assert lines[2*index] == f'case {index}'
                raw = lines[2*index+1]
                if not raw.startswith('value '):
                    raise ValueError((start+index, operation, raw[:160]))
                yield spec, expected, raw.removeprefix('value ')
