#!/usr/bin/env python3
"""Time isolated ARM64 release generators and compare every output byte, in both orders."""
from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
import json
import struct
import subprocess
import tarfile

from beichen import REPORT, fixture, probe_slot
from protocol import window
from reference import ROOT, digest


def measure(host, directory, desktop):
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    keys = []
    for center in [(0, 0), (64, -32), (-32, 32)]:
        keys.extend(sorted(window(center, 2)))
    raw = b''.join(struct.pack('>ii', x, z) for x, z in keys)
    assert len(set(keys)) == len(keys) == 147
    hashes = {}
    files = {'generic': directory/'generic', 'a53': directory/'a53'}
    files.update({name: ROOT/name for name in ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES')})
    for name, path in files.items():
        assert path.is_file() and not path.is_symlink()
        if name in ('generic', 'a53'):
            with path.open('rb') as f:
                header = f.read(20)
                assert header[:6] == b'\x7fELF\x02\x01' and header[18:20] == b'\xb7\0'
        hashes[name] = digest(path)
    assert hashes['a53'] != hashes['generic']
    reference = digest(desktop)
    with TemporaryDirectory(dir=REPORT) as tmp:
        from beichen_data import FULL
        inputs = Path(tmp)/'coords'
        outputs = Path(tmp)/'control'
        inputs.write_bytes(raw)
        subprocess.run(['nice', '-n', '18', desktop, FULL, '34', inputs, outputs],
                       cwd=tmp, check=True, timeout=300)
        expected = digest(outputs)
    assert reference == digest(desktop)
    with fixture(ssh, full=True) as (scratch, runtime):
        cmd = f'umask 077; cd {scratch} && tar xzf - --no-same-owner'
        with subprocess.Popen([*ssh, cmd], stdin=subprocess.PIPE) as remote:
            with tarfile.open(mode='w|gz', fileobj=remote.stdin, compresslevel=1) as archive:
                for name, path in files.items():
                    archive.add(path, arcname=name, recursive=False)
                entry = tarfile.TarInfo('coords')
                entry.size = len(raw)
                archive.addfile(entry, BytesIO(raw))
            remote.stdin.close()
            assert remote.wait(timeout=40) == 0
        verify = '\n'.join(f"echo '{h}  {name}' | sha256sum -c --quiet -" for name, h in hashes.items())
        sequence = ('generic', 'a53', 'a53', 'generic')
        program = f'''
set -eu
cd {scratch}
test "$(uname -m)" = aarch64
grep -q 'CPU part.*0xd03' /proc/cpuinfo
{verify}
chmod 700 generic a53
ulimit -c 0
ulimit -v 900000
export BLOOD_THREADS=1
for name in {' '.join(sequence)};do
    start=$(date +%s%N)
    nice -n 15 ./$name {runtime} 34 coords output
    end=$(date +%s%N)
    echo "{expected}  output" | sha256sum -c --quiet -
    echo "$name $((end-start))"
done
'''
        trials = []
        with probe_slot(), subprocess.Popen([*ssh, program], stdout=subprocess.PIPE, text=True) as job:
            for line in job.stdout:
                fields = line.strip().split()
                if len(fields) == 2 and fields[0] in hashes and fields[1].isdigit():
                    trials.append(dict(build=fields[0], elapsed_ms=round(int(fields[1])/1e6, 3)))
                    print('Verified', trials[-1], flush=True)
            assert job.wait(timeout=120) == 0
    assert [t['build'] for t in trials] == list(sequence)
    times = {name: median(t['elapsed_ms'] for t in trials if t['build'] == name) for name in set(sequence)}
    result = dict(columns=len(keys), desktop=reference, inputs=hashes, output=expected, trials=trials,
                  median_ms=times, gain_percent=round(100*(1-times['a53']/times['generic']), 3))
    (directory/'cpu-comparison.json').write_text(json.dumps(result, indent=2)+'\n')
    print('PASS', len(keys), 'columns, medians', times, 'change', result['gain_percent'], '%')


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('host')
    p.add_argument('directory', type=Path)
    p.add_argument('desktop', type=Path)
    args = p.parse_args()
    if not __debug__ or not args.host or args.host.startswith('-'):
        p.error('Enable assertions and select a valid host')
    measure(args.host, args.directory.resolve(strict=True), args.desktop.resolve(strict=True))
