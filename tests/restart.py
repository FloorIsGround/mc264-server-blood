#!/usr/bin/env python3
"""Stop a fresh Blood & Metal server during simulation, then verify the saved result over TCP."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import re
import shlex
import socket
import struct
import subprocess

from commands import decode_clock
from entities import wait_for
from entities_animals import animal_snapshot
from entities_interact import health
from entities_persistence import Observer
from local import ROOT, server
from protocol import block, string, unvar, var
from reference import LOOPBACK, digest
from tile_restart import CHEST, SIGN, inventory, open_box, place
from travel import block_state, command


@contextmanager
def hardware(host, *, import_dir=None):
    if not host or host.startswith('-'):
        raise ValueError('Invalid SSH host')
    binary = digest(ROOT / 'build/workshop-arm64')
    with socket.socket() as listener:
        listener.bind((LOOPBACK, 0))
        port = listener.getsockname()[1]
    # Only accept a temporary directory created by transfer_fixture.
    preparation = ''
    if import_dir:
        if not re.fullmatch(r'/[^\n]+/bloodcraft/probes/region\.[a-zA-Z0-9]{8}', import_dir):
            raise ValueError('Expected the temporary region fixture')
        preparation = f'"$exe" --import-overworld {shlex.quote(import_dir)} world.bcw && sha256sum world.bcw world.bcw.d/terrain.bc? && echo Converted'
    # The same private tunnel remains open across process restarts.
    shell = f'''
set -eu
umask 077
exe="$HOME/bloodcraft/bin/server-{binary[:12]}"
echo "{binary}  $exe" | sha256sum --check --quiet
mkdir -p "$HOME/bloodcraft/probes"
tmp=$(mktemp -d "$HOME/bloodcraft/probes/restart.XXXXXXXX")
cd "$tmp"
child=
stop() {{
    if [ -n "$child" ]; then
        kill -TERM "$child" 2>/dev/null || :
        wait "$child"
        child=
    fi
}}
finish() {{
    trap - EXIT HUP INT TERM
    stop
    test "$PWD" = "$tmp"
    if [ -d world.bcw.d ]; then
        rm -f -- world.bcw.d/c.*.bce world.bcw.d/clock.bct world.bcw.d/animals.bca world.bcw.d/players.bcp
        rm -f -- world.bcw.d/terrain.bci world.bcw.d/terrain.bcr world.bcw.d/manifest.pending
        rmdir world.bcw.d
    fi
    rm -f -- world.bcw
    cd ..
    rmdir -- "$tmp"
}}
trap finish EXIT HUP INT TERM
export BLOOD_THREADS=4 BLOOD_SEED=34 BLOOD_VIEW_DISTANCE=8 BLOOD_ANVIL_REGION=
{preparation}
while read -r action; do
    case "$action" in
    start)
        test -z "$child"
        "$exe" 127.0.0.1:25979 world.bcw </dev/null &
        child=$!
        ;;
    stop)
        stop
        echo Stopped
        ;;
    *) exit 2 ;;
    esac
done
'''
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', '-o', 'ExitOnForwardFailure=yes',
           '-L', f'{LOOPBACK}:{port}:{LOOPBACK}:25979', host, shell]
    log = ROOT / 'build/restart-arm64.log'
    with log.open('w') as output, subprocess.Popen(ssh, stdin=subprocess.PIPE, stdout=output,
                                                 stderr=subprocess.STDOUT, text=True) as proc:
        def call(op, marker):
            before = log.read_text().splitlines().count(marker)
            proc.stdin.write(op + '\n')
            proc.stdin.flush()
            limit = monotonic() + 20
            while log.read_text().splitlines().count(marker) <= before:
                if monotonic() > limit or proc.poll() is not None:
                    raise RuntimeError(f'Missing {marker}. Check {log}')
                sleep(.05)

        @contextmanager
        def run():
            call('start', 'Ready')
            try:
                yield LOOPBACK, port
            finally:
                call('stop', 'Stopped')
                lines = log.read_text().splitlines()
                assert lines.count('Clean shutdown') == lines.count('Ready')

        try:
            if import_dir:
                limit = monotonic() + 150
                while 'Converted' not in log.read_text().splitlines():
                    if monotonic() > limit or proc.poll() is not None:
                        raise RuntimeError(f'ARM conversion failed. Check {log}')
                    sleep(.1)
            yield run
        finally:
            proc.stdin.close()
            proc.wait(timeout=20)
            assert proc.returncode == 0, log.read_text()[-400:]


@contextmanager
def software():
    with TemporaryDirectory(dir=ROOT / 'build') as folder:
        yield lambda: server(folder, 2)


class Witness(Observer):
    def __init__(self, address, trace):
        super().__init__(address)
        self.trace = trace
        self.signs = []
        self.clocks = []

    def recv(self):
        kind, raw = super().recv()
        if self.state == 'play':
            if kind == 7 and raw.startswith(block(*SIGN)):
                self.signs.append(raw)
            if kind == 116:
                self.clocks.append(decode_clock(raw))
        return kind, raw


def author(c, x, y, z, name):
    command(c, f'setblock {x} {y} {z} {name}')
    packet = wait_for(c, 9, lambda b: b[:8] == block(x, y, z))
    return unvar(packet[8:])[0]


def run(start, trace):
    with start() as address, closing(Witness(address, trace)) as a:
        a.join('Keeper')
        command(a, 'summon chicken')
        chicken, uid, _ = animal_snapshot(a, 'chicken')
        variant = a.snapshots[chicken][0][2]
        a.send(1, var(chicken))
        health(a, chicken, 2)
        place(a, SIGN, 1, 1125, 11)
        assert a.until(62) == block(*SIGN) + b'\x01'
        assert a.until(5) == var(11)
        a.send(62, block(*SIGN) + string('East wing') + string('Café') + string('') + string('') + b'\x01')
        saved = a.until(7)
        assert b'East wing' in saved
        place(a, CHEST, 2, 416, 12)
        assert a.until(5) == var(12)
        window, revision, slots = open_box(a, 13)
        assert slots[0] == 0 and slots[54] == 1
        a.send(18, var(window) + var(revision) + struct.pack('>hBBBB', 54, 0, 1, 0, 0))
        assert inventory(a, window)[1][0] == 1
        a.send(19, var(window))
        a.until(99)
        command(a, 'time set 41234')
        wait_for(a, 116, lambda b: decode_clock(b)[1] == 41234)
        stamp = a.clocks[-1]
        sand = author(a, 4, 315, -4, 'sand')
        lamp = author(a, -1, 65, -2, 'redstone_lamp')
        assert author(a, -4, 85, -4, 'lava') == 105
        pressed = author(a, -2, 65, -2, 'stone_button[face=floor,powered=true]')
        wait_for(a, 9, lambda b: b == block(-1, 65, -2) + var(11626))
        # No wait for the sand, lava or button to finish.
    with start() as address, closing(Witness(address, trace)) as c:
        chunks = c.join('Keeper')
        age, day = c.clocks[0]
        assert age > stamp[0] and day - stamp[1] == age - stamp[0] < 200
        c.restored(chicken, 1, uid, variant)
        if not c.signs:
            c.until(7)
        assert c.signs == [saved]
        for x, y, z, expected in [(4, 315, -4, 0), (4, 65, -4, sand),
                                   (-1, 65, -2, lamp), (-2, 65, -2, pressed + 1),
                                   (-4, 85, -4, 105), (-4, 65, -4, 113), (-4, 65, -3, 113)]:
            actual = block_state(chunks[x // 16, z // 16], x, y, z)
            assert actual == expected, (x, y, z, actual, expected)
        window, _, slots = open_box(c, 14)
        assert slots[:27] == [1] + [0] * 26
        c.send(19, var(window))
        c.until(99)
        print('PASS process restart with clock, sign, chest, damaged chicken, falling sand, lava, button and lamp')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--arm-host', help='TV box SSH destination. The default is a local AMD64 process.')
    parser.add_argument('--trace', type=Path, help='Optional clientbound packet log')
    args = parser.parse_args()
    with (hardware(args.arm_host) if args.arm_host else software()) as start:
        if args.trace:
            with args.trace.open('w') as f:
                run(start, f)
        else:
            run(start, None)
