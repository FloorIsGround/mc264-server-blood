#!/usr/bin/env python3
"""Compare protocol 779 spawn terrain from the host and emulated ARM64 previews."""
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import subprocess

from noise import ENV, ROOT, SERVER, instance
from protocol import Client, read_var


def terrain(chunk):
    # Include coordinates, heightmaps and both section palettes. Lighting
    # converges separately as neighboring columns arrive in the window.
    src = BytesIO(chunk)
    assert len(src.read(8)) == 8
    for _ in range(read_var(src.read)):
        read_var(src.read)
        size = 8 * read_var(src.read)
        assert len(src.read(size)) == size
    size = read_var(src.read)
    assert size > 0 and src.tell() + size <= len(chunk)
    return chunk[:src.tell() + size]


def compare():
    with TemporaryDirectory(dir=ROOT / 'build') as cwd:
        with instance(cwd) as address, closing(Client(address)) as host:
            reference = host.join('TestPreview')
        arm = SERVER.with_name('bam-noise-arm64')
        with subprocess.Popen(['qemu-aarch64', arm, '127.0.0.1:0'], cwd=cwd, env=ENV,
                              stderr=subprocess.PIPE, text=True) as child:
            try:
                log = ''
                for line in child.stderr:
                    log += line
                    if 'Ready' in line:
                        break
                port = re.search(r'\(port (\d+)\)', log)
                assert port, log
                with closing(Client(('127.0.0.1', int(port[1])))) as client:
                    result = client.join('TestPreview')
                    assert reference.keys() == result.keys() and len(result) == 49
                    different = [k for k in reference if terrain(reference[k]) != terrain(result[k])]
                    assert not different, different
            finally:
                child.terminate()
                try:
                    tail = child.communicate(timeout=12)[1]
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    raise
                assert child.returncode == 0, tail
        assert not list(Path(cwd).iterdir())
    print('PASS matching AMD64 and emulated ARM64 terrain in all 49 spawn columns at seed 34')


if __name__ == '__main__':
    compare()
