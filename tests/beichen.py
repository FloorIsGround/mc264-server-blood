#!/usr/bin/env python3
"""Run the isolated Blood & Metal candidate over a private SSH tunnel."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager, nullcontext
from time import monotonic, sleep
import fcntl
import json
import re
import shlex
import socket
import subprocess

from protocol import Client
from reference import LOCAL, LOOPBACK, ROOT, Observer, digest


FIXTURE = LOCAL / 'beichen-779'
REPORT = ROOT / 'build/beichen'
FILES = ['meta.json'] + ['data/' + s + '.json' for s in (
    'meta', 'blocks', 'items', 'entities', 'entity_data', 'entity_events',
    'packets', 'registries', 'tags', 'synced_registries')]


@contextmanager
def probe_slot():
    # One port and one set of live console files serve every test mode.
    # Wait locally before truncating a running test's log. The independent
    # host-side lock still protects against a second workstation.
    with (REPORT / 'probe.lock').open('a') as slot:
        fcntl.flock(slot, fcntl.LOCK_EX)
        yield


@contextmanager
def fixture(ssh, region=False, full=False):
    files = [] if full else FILES
    for name in files:
        src = FIXTURE / name
        if src.is_symlink() or not src.is_file() or src.stat().st_size > 16 * 1024 * 1024:
            raise ValueError(f'Unexpected fixture {name}')
    manifest = ''.join(f'{digest(FIXTURE / f)}  {f}\n' for f in files)
    create = '''set -eu; umask 077; cd "$HOME/bloodcraft"; mkdir -p probes
mktemp -d "$PWD/probes/beichen.XXXXXXXX"'''
    path = subprocess.check_output(ssh + [create], text=True).strip()
    if not re.fullmatch(r'/[^\n]+/bloodcraft/probes/beichen\.[a-zA-Z0-9]{8}', path):
        raise RuntimeError('Unexpected scratch path')
    folder = shlex.quote(path)
    try:
        if full:
            from beichen_data import install
            data = f'"$HOME/bloodcraft/beichen/data/{install(ssh)}"'
        else:
            data = 'registry'
            unpack = f'cd {folder} && mkdir -p registry/data && cd registry && tar xzf - --no-same-owner'
            with subprocess.Popen(['tar', '-C', FIXTURE, '-czf', '-', *files], stdout=subprocess.PIPE) as tar:
                subprocess.run(ssh + [unpack], stdin=tar.stdout, check=True)
                assert tar.wait() == 0
            subprocess.run(ssh + [f'cd {folder}/registry && sha256sum --quiet -c -'],
                           input=manifest, text=True, check=True)
        if region:
            from region_transport import DEFAULT
            names = [f'r.{x}.{z}.mca' for x in (-1, 0) for z in (-1, 0)]
            for name in names:
                source = DEFAULT / name
                if not source.is_file() or source.is_symlink() or source.stat().st_size > 16 * 1024 * 1024:
                    raise ValueError(f'Unexpected test region {name}')
            # Give this process a disposable copy. Anvil backends can rewrite their inputs.
            base = f'{folder}/world/dimensions/minecraft/overworld/region'
            copy = f'mkdir -p {base} && cd {base} && tar xf - --no-same-owner'
            manifest = ''.join(f'{digest(DEFAULT / n)}  {n}\n' for n in names)
            with subprocess.Popen(['tar', '-C', DEFAULT, '-cf', '-', *names], stdout=subprocess.PIPE) as tar:
                subprocess.run(ssh + [copy], stdin=tar.stdout, check=True)
                assert tar.wait() == 0
            subprocess.run(ssh + [f'cd {base} && sha256sum --quiet -c -'], input=manifest, text=True, check=True)
        yield folder, data
    finally:
        # Delete only this invocation's private, randomly named test tree.
        cleanup = f'''set -eu; cd "$HOME/bloodcraft/probes"
test {folder} = "$PWD/{path.rsplit('/', 1)[1]}"
test ! -L {folder}
rm -rf -- {folder}'''
        subprocess.run(ssh + [cleanup], check=True)


@contextmanager
def candidate(host, mode='flat', threads=4, distance=2, region=False, full=False, reuse=None, simulation=2,
              metrics=None, workers=None, workshop=False, seed=34, serial_light=False, monitoring=False,
              worker_sky=None, share_terrain=0, stage_regions=None, save_batch_frames=0, pace_ticks=True, flight_lead=0, terrain_lanes=4,
              batch_light=False, smooth_unload=False, trace_flight=False, executable=None, arenas=None, guard=False, capacity=8, online=False,
              normal_survival=False, tick_limit=7800):
    if type(tick_limit) is not int or not 1<=tick_limit<=54000 or (tick_limit>7800 and guard is not True):
        raise ValueError('Long runs require the TV resource guard and a limit of at most 54,000 ticks')
    if type(normal_survival) is not bool:
        raise ValueError('Select a boolean Survival profile')
    if type(online) is not bool:
        raise ValueError('Choose a boolean online-mode setting')
    if type(capacity) is not int or not 1<=capacity<=8:
        raise ValueError('Use 1..8 test slots')
    if not all(type(flag) is bool for flag in (guard, smooth_unload, trace_flight)):
        raise ValueError('Use boolean flags for resource monitoring, unloading and tracing')
    if arenas is not None and (type(arenas) is not int or arenas not in (4, 8)):
        raise ValueError('Choose 4 or 8 allocator arenas')
    if type(seed) is not int or not -(1 << 63) <= seed < 1 << 63 or (region and seed != 34):
        raise ValueError('Choose a signed 64-bit seed, or seed 34 with the saved region')
    if not host or host.startswith('-') or mode not in ('flat', 'vanilla'):
        raise ValueError('Invalid host or worldgen mode')
    if threads not in range(1, 5) or distance not in range(2, 17) or simulation not in range(2, 6):
        raise ValueError('Use 1..4 workers, 2..16 distance and 2..5 simulation')
    if workers is not None and (type(workers) is not int or workers not in range(1, threads + 1)):
        raise ValueError('Chunk worker count must be inside the thread budget')
    if type(share_terrain) is not int or share_terrain not in range(4):
        raise ValueError('Choose a terrain sharing mode from 0 to 3')
    if worker_sky is not None and type(worker_sky) is not bool:
        raise ValueError('Worker sky override must be a boolean')
    if stage_regions is not None and type(stage_regions) is not bool:
        raise ValueError('Save staging override must be a boolean')
    if type(save_batch_frames) is not int or save_batch_frames not in (0, 8, 16):
        raise ValueError('Choose a region batch window of 0, 8 or 16 frames')
    if type(flight_lead) is not int or flight_lead not in range(4):
        raise ValueError('Choose a generation lead from 0 to 3')
    if type(terrain_lanes) is not int or terrain_lanes not in (4, 6, 8):
        raise ValueError('Choose 4, 6 or 8 terrain fibers')
    if type(batch_light) is not bool:
        raise ValueError('Batch lighting override must be a boolean')
    if type(pace_ticks) is not bool:
        raise ValueError('Tick pacing override must be a boolean')
    if worker_sky and serial_light:
        raise ValueError('Worker sky light requires worker block light')
    options = f'--chunk-workers {workers}' if workers else ''
    if workshop:
        options += ' --workshop-tools'
    # Only use this short-lived reference instance with an existing acceptance.
    eula = LOCAL / 'eula.txt'
    if not eula.is_file() or 'eula=true' not in eula.read_text().splitlines():
        raise SystemExit('A previously accepted Minecraft EULA is required')
    binary = digest(executable or REPORT.parent / 'bam-arm64')
    with socket.socket() as sock:
        sock.bind((LOOPBACK, 0))
        port = sock.getsockname()[1]
    base = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8']
    forward = ['-o', 'ExitOnForwardFailure=yes', '-L', f'{LOOPBACK}:{port}:{LOOPBACK}:25980']
    label = ('full-' if full else '') + ('region' if region else mode)
    log = REPORT / f'console-{label}.log'
    with (fixture([*base, host], region, full) if reuse is None else nullcontext(reuse)) as (folder, data):
        shell = f'''
set -eu
umask 077
bin="$HOME/bloodcraft/beichen/bin/{binary[:12]}"
exe="$bin/bam-arm64"
if [ ! -x "$exe" ]; then exe="$bin/bloody-arm-mc-arm64"; fi
if [ ! -x "$exe" ]; then exe="$bin/xbeichen-arm64"; fi
echo "{binary}  $exe" | sha256sum --check --quiet
cd {folder}
exec 7>"$HOME/bloodcraft/beichen/probe.lock"
flock -n 7
test -z "$(ss -H -lnt 'sport = :25980')"
cat >server.toml <<'TOML'
max_connections = 8
motd = "mc264-server-blood | LAN preview"
brand = "mc264-server-blood"
[rcon]
enabled = false
[native_plugins]
enabled = false
TOML
ulimit -c 0
ulimit -v 1250000
{"export MALLOC_ARENA_MAX=" + str(arenas) if arenas else "unset MALLOC_ARENA_MAX"}
export BLOOD_THREADS={threads}
export BAM_SERIAL_LIGHT={1 if serial_light else 0}
{"unset BAM_WORKER_SKY" if worker_sky is None else "export BAM_WORKER_SKY=" + str(int(worker_sky))}
export BAM_SHARE_TERRAIN={share_terrain}
export BAM_BATCH_LIGHT={int(batch_light)}
export BAM_SMOOTH_UNLOAD={int(smooth_unload)} BAM_TRACE_FLIGHT={int(trace_flight)}
export BAM_FLIGHT_LEAD={flight_lead} BAM_TERRAIN_LANES={terrain_lanes}
export BAM_SAVE_BATCH_FRAMES={save_batch_frames} BAM_PACE_TICKS={int(pace_ticks)}
{"unset BAM_STAGE_REGIONS" if stage_regions is None else "export BAM_STAGE_REGIONS=" + str(int(stage_regions))}
nice -n 15 "$exe" --threads {threads} --accept-eula --work-dir . --world-dir world \\
    --bind 127.0.0.1 --port 25980 --seed {seed} --forwarding none --online-mode {str(online).lower()} \\
    --view-distance {distance} --simulation-distance {simulation} --difficulty {'normal' if normal_survival else 'peaceful'} \\
    --gamemode {'survival' if normal_survival else 'creative'} --spawn-protection 0 --compression 512 --max-players {capacity} \\
    --worldgen {mode} --vanilla-data {data} {options} --max-ticks {tick_limit} </dev/null &
child=$!
watcher=
if [ {int(guard)} = 1 ]; then
    (
        while kill -0 "$child" 2>/dev/null; do
            high=0
            for file in /sys/class/thermal/thermal_zone*/temp; do
                if [ -r "$file" ]; then
                    read -r temp <"$file" || temp=0
                    if [ "$temp" -gt "$high" ]; then high=$temp; fi
                fi
            done
            available=$(awk '/^MemAvailable:/ {{print $2}}' /proc/meminfo)
            echo "health millidegrees=$high available_kib=$available"
            if [ "$high" -ge 80000 ] || [ "${{available:-0}}" -lt 524288 ]; then
                echo 'Stopping isolated probe at resource cutoff'
                kill -TERM "$child" 2>/dev/null || :
                exit 0
            fi
            sleep 2
        done
    ) </dev/null &
    watcher=$!
fi
cpu_report() {{
    test -r "/proc/$child/stat" || return 0
    awk -v hz="$(getconf CLK_TCK)" -v boot="$(cut -d ' ' -f 1 /proc/uptime)" '
        {{print "cpu used=" ($14+$15) " elapsed=" int(boot*hz)-$22 " hz=" hz}}
    ' "/proc/$child/stat" || :
    # Separate process parallelism from whole-machine activity. Sample at
    # the same boundaries as cpu used, without a profiler on the hot path.
    awk '/^cpu[0-9]+ / {{print "core", $1, $2+$3+$4+$7+$8+$9, $5+$6}}' /proc/stat
    awk '{{print "task", $1, $14+$15}}' "/proc/$child/task/"*/stat 2>/dev/null || :
}}
finish() {{
    trap - EXIT HUP INT TERM
    if [ -n "$watcher" ]; then
        kill -TERM "$watcher" 2>/dev/null || :
        wait "$watcher" 2>/dev/null || :
    fi
    if kill -0 "$child" 2>/dev/null; then
        grep -E '^(VmRSS|VmHWM|VmSize|VmPeak|Threads):' "/proc/$child/status" || :
        cpu_report
        kill -TERM "$child" 2>/dev/null || :
        wait "$child"
    else
        wait "$child"
    fi
    test -s world/level.dat
    test -z "$(find world -name 'r.*.mca.bam-*.pending' -print -quit)"
    echo 'Shutdown and level.dat verified'
}}
trap finish EXIT HUP INT TERM
while read -r msg; do
    case "$msg" in
        check)
            kill -0 "$child"
            ss -H -lnt 'sport = :25980' | grep -F '127.0.0.1:25980'
            grep -E '^(VmRSS|VmHWM|VmSize|VmPeak|Threads):' "/proc/$child/status"
            cpu_report
            echo checked ;;
        ping) kill -0 "$child" ;;
        *) exit 2 ;;
    esac
done
'''
        with probe_slot(), log.open('w') as output, subprocess.Popen([*base, *forward, host, shell],
                stdin=subprocess.PIPE, text=True, stdout=output, stderr=subprocess.STDOUT) as proc:
            def send(value):
                proc.stdin.write(value + '\n')
                proc.stdin.flush()

            try:
                start = monotonic()
                while 'READY port=25980 rcon_port=0 ' not in log.read_text():
                    if proc.poll() is not None or monotonic() > start + 100:
                        raise RuntimeError(log.read_text()[-700:])
                    send('ping')
                    sleep(.25)
                send('check')
                while 'checked' not in log.read_text().splitlines():
                    if proc.poll() is not None or monotonic() > start + 102:
                        raise RuntimeError(log.read_text()[-700:])
                    sleep(.1)
                ready = monotonic() - start
                if metrics is not None:
                    metrics['ready_ms'] = round(ready * 1000, 2)
                print('ARM64', binary[:12], label, threads, f'{ready:.2f}s to ready',
                      'TCP', port, flush=True)
                source = 'flat' if mode == 'flat' else 'data' if full else 'numeric'
                assert f'terrain={source} dimension=overworld seed={seed}' in log.read_text().splitlines()
                def sample():
                    before = log.stat().st_size
                    send('check')
                    until = monotonic() + 8
                    while proc.poll() is None and monotonic() < until:
                        with log.open('rb') as saved:
                            saved.seek(before)
                            report = saved.read().decode(errors='replace')
                        if 'checked' in report.splitlines():
                            points = dict((k, int(v)) for k, v in re.findall(
                                r'^(VmHWM|VmRSS|Threads):\s*(\d+)', report, re.M))
                            match = re.search(r'^cpu used=(\d+) elapsed=(\d+) hz=(\d+)$', report, re.M)
                            if match and 'VmRSS' in points and 'VmHWM' in points:
                                points.update(zip(('used', 'elapsed', 'hz'), map(int, match.groups()), strict=True))
                                return points
                            raise RuntimeError('Incomplete process sample')
                        sleep(.025)
                    raise RuntimeError('Timed out reading the isolated instance')

                endpoint = (LOOPBACK, port)
                yield (endpoint, sample) if monitoring else endpoint
            finally:
                if proc.poll() is None:
                    proc.stdin.close()
                proc.wait(timeout=60)
                print(log.read_text()[-500:], flush=True)
                if proc.returncode:
                    raise RuntimeError(f'Candidate exited with {proc.returncode}')
                text = log.read_text()
                if 'Stopping isolated probe at resource cutoff' in text:
                    raise RuntimeError('Isolated probe reached its temperature or memory cutoff')
                assert 'Clean shutdown, saved ' in text
                if metrics is not None:
                    # Copy the flags before releasing probe_slot. The next
                    # isolated process will reuse the same console path.
                    for key, value in re.findall(r'^(block_light_workers|sky_light_workers)=(true|false)$',
                                                 text, re.MULTILINE):
                        metrics[key] = value == 'true'
                    for field in ['stream', 'tick_us', 'all_ticks', 'first_us', 'worst_us', 'period_us', 'cadence_us', 'saving_us', 'game_us', 'light_groups',
                                  'dimensions', 'overworld_us', 'secondary_us',
                                  'install_us', 'slow_chunk_us', 'terrain_work', 'save_images']:
                        line = re.findall(rf'^{field} ((?:[a-z0-9_]+=-?\d+ *)+)$', text, re.MULTILINE)
                        if line:
                            metrics[field] = {k: int(v) for k, v in (pair.split('=') for pair in line[-1].split())}
                    if guard:
                        health = [(int(t), int(k)) for t, k in re.findall(
                            r'^health millidegrees=(\d+) available_kib=(\d+)$', text, re.M)]
                        assert health
                        metrics['max_temp_c'] = max(t for t, _ in health)/1000 or None
                        metrics['min_available_kib'] = min(k for _, k in health)
                    if trace_flight:
                        metrics['flight_ns'] = [tuple(map(int, row)) for row in re.findall(
                            r'^flight_ns age=(-?\d+) start=(\d+) work=(\d+)$', text, re.M)]
                    times = [tuple(map(int, point)) for point in re.findall(
                        r'^cpu used=(\d+) elapsed=(\d+) hz=(\d+)$', text, re.MULTILINE)]
                    if len(times) >= 2:
                        (a, b, hz), (c, d, clock) = times[0], times[-1]
                        assert clock == hz and clock > 0
                        metrics['cpu_seconds'] = round(c / hz, 3)
                        if b > 0:
                            metrics['startup_cpu_cores'] = round(a / b, 3)
                        if d > b:
                            metrics['travel_cpu_cores'] = round((c - a) / (d - b), 3)
                            windows = text.split('cpu used=')
                            def activity(part):
                                tasks = {k: int(t) for k, t in re.findall(r'^task (\d+) (\d+)$', part, re.M)}
                                cores = {k: (int(x), int(y)) for k, x, y in re.findall(
                                    r'^core (cpu\d+) (\d+) (\d+)$', part, re.M)}
                                return tasks, cores
                            initial, idle = activity(windows[1])
                            final, busy = activity(windows[-1])
                            metrics['task_cores'] = sorted((round((t - initial.get(k, 0)) / (d - b), 3)
                                                            for k, t in final.items()), reverse=True)
                            metrics['device_busy_percent'] = {
                                k: round(100 * (x - idle[k][0]) / (x + y - sum(idle[k])), 1)
                                for k, (x, y) in busy.items() if k in idle and x + y > sum(idle[k])}
                    for field in ['VmHWM', 'VmRSS', 'VmSize', 'VmPeak']:
                        points = re.findall(rf'^{field}:\s*(\d+) kB$', text, re.MULTILINE)
                        if points:
                            metrics[field + '_KiB'] = int(points[-1])


def smoke(address, mode):
    trace = REPORT / f'trace-{mode}.txt'
    with trace.open('w') as out:
        with closing(Client(address, out)) as client:
            assert client.status() == 0
            assert client.description == {'text': 'mc264-server-blood | LAN preview'}
            print('26.4.1 status, ping OK')
        with closing(Observer(address, out)) as player:
            player.login()
            print('Play', player.info, len(player.tables), 'registries', len(player.tags), 'tags')
            player.phase('login')
            report = dict(columns=len(player.loaded), spawn=player.pos, registries=len(player.tables),
                          tags=len(player.tags), info=player.info, batches=player.batches)
            print(report)
            (REPORT / f'join-{mode}.json').write_text(json.dumps(report, indent=2) + '\n')
            assert len(player.tables) == 34 and len(player.tags) == 807 and player.pos and player.loaded


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('--mode', choices=['flat', 'vanilla'], default='flat')
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--distance', type=int, default=2)
    parser.add_argument('--workers', type=int, choices=range(1, 5))
    parser.add_argument('--workshop', action='store_true', help='Enable preview player shortcuts')
    parser.add_argument('--interactive', action='store_true')
    parser.add_argument('--region', action='store_true', help='Use a copy of the four saved Java test regions')
    parser.add_argument('--full', action='store_true', help='Use the private operator-supplied runtime')
    args = parser.parse_args()
    with candidate(args.host, args.mode, args.threads, args.distance, args.region, args.full, workers=args.workers,
                   workshop=args.workshop) as endpoint:
        if args.interactive:
            input('Press enter to stop the private test.\n')
        else:
            smoke(endpoint, ('full-' if args.full else '') + ('region' if args.region else args.mode))
