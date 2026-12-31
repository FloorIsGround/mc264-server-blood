#!/usr/bin/env python3
"""Launch only local, disposable instances and compare the saved and encoded world."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from protocol import Client, block, exercise, struct, var
from travel import check_travel
from verify_migration import read_edits

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def server(folder, threads, name="workshop.bcw"):
    with subprocess.Popen([ROOT / 'build/workshop-amd64', '127.0.0.1:0', name],
                          cwd=folder, env=dict(os.environ, BLOOD_THREADS=str(threads), BLOOD_VIEW_DISTANCE="8",
                                               BLOOD_SEED="34", BLOOD_ANVIL_REGION=""),
                          stderr=subprocess.PIPE, text=True) as proc:
        try:
            line = proc.stderr.readline()
            match = re.search(r'\(port (\d+)\)', line)
            assert match, line
            line = proc.stderr.readline()
            assert 'terrain workers' in line, line
            assert proc.stderr.readline().strip() == 'Ready'
            yield '127.0.0.1', int(match[1])
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
            output = proc.stderr.read()
            assert 'Clean shutdown' in output and proc.returncode == 0, output


def place(client, x, seq):
    client.send(66, b'\0' + block(x, 64, 3) + b'\1' +
                struct.pack('>fffBB', .5, 1, .5, 0, 0) + var(seq))
    assert client.until(9) == block(x, 65, 3) + var(17851)
    assert client.until(5) == var(seq)


def edited_origin(save):
    directory = Path(str(save) + '.d')
    deadline = time.monotonic() + 6
    while not (directory / 'c.0.0.bce').exists() and time.monotonic() < deadline:
        time.sleep(.01)
    return read_edits(directory, 0, 0)


def run():
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as folder:
        save = Path(folder) / 'workshop.bcw'
        with server(folder, 4, "protocol.bcw") as address:
            exercise(address, None, True)
        with server(folder, 4, "travel.bcw") as address:
            check_travel(address)
        assert {p.name for p in (Path(folder) / "travel.bcw.d").iterdir()} == {"clock.bct", "players.bcp"}
        with server(folder, 4) as address:
            with closing(Client(address)) as a:
                a.join('Blue')
                a.send(54, struct.pack('>h', 8))
                place(a, 1, 100)
                # Confirm the first snapshot, then edit and stop within
                # the one-second save interval.
                first = edited_origin(save)
                assert first[129 * 256 + 49] == 17851
                assert 129 * 256 + 50 not in first
                place(a, 2, 101)
        cells = edited_origin(save)
        assert len(cells) == 2
        for x in (1, 2):
            assert cells[129 * 256 + 48 + x] == 17851
        with server(folder, 1) as address, closing(Client(address)) as b:
            serial = b.join('Orange')
        with server(folder, 4) as address, closing(Client(address)) as c:
            parallel = c.join('Green')
        assert serial == parallel
        # A transiently missing destination cannot be written. The writer
        # must recover without requiring a second edit or a disconnect.
        retry = Path(folder) / 'retry.bcw'
        with server(folder, 4, 'retry.bcw') as address, closing(Client(address)) as c:
            c.join('TestRetry')
            dest = Path(str(retry) + '.d')
            moved = dest.rename(Path(folder) / 'offline')
            c.send(54, struct.pack('>h', 8))
            place(c, 1, 1)
            time.sleep(.3)
            moved.rename(dest)
            assert edited_origin(retry)[129 * 256 + 49] == 17851
            print("PASS transient save failure recovered without another edit")
        print('PASS clean shutdown retained the newest edits and serial/parallel chunks match')


if __name__ == '__main__':
    run()
