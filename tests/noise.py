#!/usr/bin/env python3
"""Check the separate preview on disposable loopback sockets without opening real saves."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from protocol import Client, var
from travel import block_state, command, edit, settled, shift, travel

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / 'build' / 'bam-noise-amd64'
ENV = dict(os.environ, BLOOD_VIEW_DISTANCE='2', BLOOD_THREADS='1', BLOOD_SEED='34')
ENV.pop('BLOOD_ANVIL_REGION', None)


def check_guards(directory):
    for args, env in ((['127.0.0.1:0', 'protected.world'], ENV),
                      (['--import-overworld', 'source', 'protected.world'], ENV),
                      (['127.0.0.1:0'], dict(ENV, BLOOD_ANVIL_REGION='source'))):
        result = subprocess.run([SERVER, *args], cwd=directory, env=env, capture_output=True,
                                timeout=5, text=True)
        assert result.returncode == 2 and 'No saves or imports.' in result.stderr, result


@contextmanager
def instance(directory):
    with subprocess.Popen([SERVER, '127.0.0.1:0'], cwd=directory, env=ENV, text=True,
                          stderr=subprocess.PIPE) as proc:
        try:
            logs = []
            for line in proc.stderr:
                logs.append(line)
                if 'Ready' in line:
                    break
            output = ''.join(logs)
            port = re.search(r'\(port (\d+)\)', output)
            assert port and 'World and player edits are temporary' in output, output
            yield '127.0.0.1', int(port[1])
        finally:
            proc.terminate()
            _, tail = proc.communicate(timeout=12)
            assert proc.returncode == 0 and 'Clean shutdown' in tail, tail


def check():
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as directory:
        check_guards(directory)
        target = (-1, 65, 2)
        with instance(directory) as addr, closing(Client(addr)) as player:
            chunks = player.join('TestNoise')
            assert player.pos == (.5, 65., .5)
            assert block_state(chunks[-1, 0], *target) == 0
            assert edit(player, True, 1, target) == var(1)
            shift(player, 1000.5, -611.5, 2)
            settled(player, 50)
            command(player, 'biome')
            until = time.monotonic() + 6
            while time.monotonic() < until:
                kind, _ = player.pump()
                if kind == 125 and player.chat[-1].startswith('Biome '):
                    break
            else:
                raise AssertionError('No biome response')
            restored = travel(player, 'spawn', (0, 0), 2)
            assert block_state(restored[-1, 0], *target) == 1
        with instance(directory) as addr, closing(Client(addr)) as clean:
            original = clean.join('AfterRestart')
            assert block_state(original[-1, 0], *target) == 0
        assert not list(Path(directory).iterdir())
    print('PASS memory-only guards, 779 login, travel, biome response, edit reload and clean restart')


if __name__ == '__main__':
    check()
