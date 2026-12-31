#!/usr/bin/env python3
"""Compare real 26.4.1 dedicated-server output with a disposable native instance."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
import os
import shlex
import socket
import struct
import subprocess
import sys

from protocol import Client, join_info, read_var, signed, string, unvar, var, window
from light_compare import compare_edits, edit_light
from reference_blocks import compare_fixture, differences

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / '.tools/protocol/server.jar'
BUNDLE_DIGEST = 'ca9ff6a1b27e603d4abb3660eb00884019675471f8cfe99a4f4659d2c79ffa96'
LOCAL = ROOT / '.tools/reference'
LOOPBACK = '127.0.0.1'
PROBE = 'ParityProbe'


def digest(path):
    with path.open('rb') as src:
        return file_digest(src, 'sha256').hexdigest()


def message(*args):
    print(*args, file=sys.stderr, flush=True)


@contextmanager
def vanilla(*, seed=34, distance=10, on_saved=None, diagnostic=None, simulation=None, processors=2):
    """Use a fresh directory and require an existing, user-accepted EULA."""
    with vanilla_restarts(seed=seed, distance=distance, diagnostic=diagnostic,
                          simulation=simulation, processors=processors) as launch:
        with launch(on_saved=on_saved) as run:
            yield run


@contextmanager
def vanilla_restarts(*, seed=34, distance=10, diagnostic=None, simulation=None, processors=2, hardcore=False, pause_seconds=None):
    """Yield a sequential launcher scoped to one new temporary Java world."""
    if type(seed) is not int or not -(1 << 63) <= seed < 1 << 63:
        raise ValueError('Choose a signed 64-bit seed')
    if type(distance) is not int or distance not in range(2, 17):
        raise ValueError('View distance outside the reference test range')
    if simulation is None:
        simulation = min(5, distance)
    if type(simulation) is not int or not 2 <= simulation <= distance:
        raise ValueError('Invalid simulation distance')
    if type(processors) is not int or processors not in (2, 4):
        raise ValueError('Expected two or four Java processors')
    eula = LOCAL / 'eula.txt'
    if not eula.is_file() or 'eula=true' not in eula.read_text().splitlines():
        raise SystemExit('Missing accepted EULA in .tools/reference/eula.txt. See docs/reference.md.')
    if digest(BUNDLE) != BUNDLE_DIGEST:
        raise SystemExit('Expected the official 26.4.1 dedicated server bundle.')
    with TemporaryDirectory(prefix='run-', dir=LOCAL) as scratch:
        folder = Path(scratch)
        (folder / 'eula.txt').symlink_to(eula)
        running = False
        closed = False

        @contextmanager
        def launch(*, on_saved=None, force_mode=False):
            nonlocal running
            if closed or running:
                raise RuntimeError('Java reference world is closed or already running')
            running = True
            try:
                idle=None if pause_seconds is None else {'pause-when-empty-seconds':str(pause_seconds)}
                with _vanilla_run(folder, seed, distance, on_saved, diagnostic, simulation, processors,join_properties=idle,
                                  hardcore=hardcore,force_mode=force_mode) as run:
                    yield run
            finally:
                running = False

        try:
            yield launch
        finally:
            closed = True


@contextmanager
def _vanilla_run(folder, seed, distance, on_saved, diagnostic, simulation, processors,
                 *, capacity=8, enforce_list=False, join_properties=None, online=False, hardcore=False, force_mode=False, normal_survival=False):
    if type(online) is not bool:
        raise ValueError('Choose a boolean online-mode setting')
    if type(capacity) is not int or not 1<=capacity<=8 or type(enforce_list) is not bool:
        raise ValueError('Use a small loopback capacity and boolean whitelist policy')
    with socket.socket() as sock:
        sock.bind((LOOPBACK, 0))
        port = sock.getsockname()[1]
    properties = {
        'server-ip': LOOPBACK, 'server-port': port, 'level-seed': seed, 'level-name': f'seed{seed}',
        'gamemode': 'creative', 'difficulty': 'peaceful', 'max-players': capacity,
        'enforce-whitelist': str(enforce_list).lower(),
        'view-distance': distance, 'simulation-distance': simulation, 'spawn-protection': 0,
        'network-compression-threshold': 512, 'enforce-secure-profile': 'false',
        'white-list': 'false', 'online-mode': str(online).lower(), 'allow-flight': 'true', 'enable-query': 'false',
        'enable-rcon': 'false', 'sync-chunk-writes': 'false', 'motd': '26.4.1 local reference',
    }
    if type(hardcore) is not bool or type(force_mode) is not bool:
        raise ValueError('Hardcore and forced mode must be boolean')
    if type(normal_survival) is not bool:
        raise ValueError('Survival selection must be boolean')
    if normal_survival:
        properties.update(gamemode='survival',difficulty='normal')
        properties['allow-flight']='false'
    if hardcore:
        properties.update(hardcore='true',gamemode='survival',difficulty='normal')
    if force_mode:
        properties['force-gamemode']='true'
    if join_properties:
        allowed={'accepts-transfers','enable-code-of-conduct','resource-pack','resource-pack-id',
                 'resource-pack-sha1','resource-pack-prompt','require-resource-pack','bug-report-link',
                 'enable-status','hide-online-players','status-contact-details','pause-when-empty-seconds'}
        if set(join_properties)-allowed or any(c in v for v in join_properties.values() for c in '\r\n\\'):
            raise ValueError('Only single-line configuration test properties are supported')
        properties.update(join_properties)
    (folder / 'server.properties').write_text(''.join(f'{k}={v}\n' for k, v in properties.items()))
    log = ROOT / 'build/reference-server.log'
    cmd = ['nice', '-n', '18', 'ionice', '-c', '3', 'java', f'-XX:ActiveProcessorCount={processors}',
           '-XX:+UseSerialGC', '-Xms256m', '-Xmx1536m']
    cmd += diagnostic if diagnostic is not None else ['-jar', str(BUNDLE), 'nogui']
    with log.open('w') as output, subprocess.Popen(cmd, cwd=folder, stdin=subprocess.PIPE,
             stdout=output, stderr=subprocess.STDOUT, text=True) as proc:
        def console(command):
            proc.stdin.write(command + '\n')
            proc.stdin.flush()
        try:
            end = monotonic() + 120
            while 'Done (' not in log.read_text(errors='replace'):
                if proc.poll() is not None or monotonic() > end:
                    raise RuntimeError(f'Startup failed. Check {log}')
                sleep(.2)
            # The log's Done line precedes creation of the cached
            # status response on a fresh world. Retry a short greeting.
            # Status-disabled reference worlds intentionally close list queries.
            # The paired protocol client checks both rejection and a full login.
            ready_by = monotonic() + 45
            while properties.get('enable-status','true')!='false':
                try:
                    with closing(Client((LOOPBACK, port))) as check:
                        check.sock.sendall(check.handshake(1))
                        check.send(0)
                        assert check.recv()[0] == 0
                    break
                except (AssertionError, OSError):
                    if proc.poll() is not None or monotonic() >= ready_by:
                        raise
                    sleep(.3)
            yield (LOOPBACK, port), console
        finally:
            if proc.poll() is None:
                console('stop')
                try:
                    proc.wait(timeout=240)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    raise
            if proc.returncode:
                raise RuntimeError(f'Reference exit {proc.returncode}. Check {log}')
    # Only expose a fully closed scratch save. The temporary directory
    # and all unrelated files are still owned by this launcher.
    if on_saved is not None:
        on_saved(folder / f'seed{seed}')


@contextmanager
def native(region_path=None):
    exe = ROOT / 'build/workshop-amd64'
    env = dict(os.environ, BLOOD_SEED='34', BLOOD_THREADS='2', BLOOD_VIEW_DISTANCE='10',
               BLOOD_ANVIL_REGION=str(region_path or ''))
    with subprocess.Popen(['nice', '-n', '18', exe, '127.0.0.1:0'], env=env,
                          stderr=subprocess.PIPE, text=True) as proc:
        try:
            line = proc.stderr.readline()
            port = int(line.split('(port ')[1].split(')')[0])
            assert 'Seed 34, radius 10' in proc.stderr.readline()
            assert proc.stderr.readline().strip() == 'Ready'
            yield (LOOPBACK, port), None
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            assert proc.returncode == 0 and 'Clean shutdown' in proc.stderr.read()


@contextmanager
def arm64(host, binary_digest, region_path='', *, measurements=False):
    """Keep both ends local. This process has no access to a persistent world path."""
    if not host or host.startswith('-'):
        raise ValueError('Expected the SSH destination used to install the ARM64 build')
    with socket.socket() as sock:
        sock.bind((LOOPBACK, 0))
        port = sock.getsockname()[1]
    # The remote shell holds stdin open while we run the route. Closing
    # the SSH connection also closes stdin and triggers the cleanup trap.
    command = f'''
set -eu
cd "$HOME/bloodcraft/bin"
exe=./server-{binary_digest[:12]}
echo "{binary_digest}  $exe" | sha256sum --check --quiet
export BLOOD_THREADS=4 BLOOD_SEED=34 BLOOD_VIEW_DISTANCE=10
export BLOOD_ANVIL_REGION={shlex.quote(region_path)}
"$exe" 127.0.0.1:25978 </dev/null &
child=$!
finish() {{
    trap - EXIT HUP INT TERM
    kill -TERM "$child" 2>/dev/null || :
    wait "$child"
}}
trap finish EXIT HUP INT TERM
while read -r action; do
    [ "$action" = sample ] || break
    grep -E '^(VmHWM|VmRSS|Threads):' "/proc/$child/status"
    grep -E '^(Rss|Private_Dirty):' "/proc/$child/smaps_rollup"
    awk '{{print "cpu_ticks", $14 + $15}}' "/proc/$child/stat"
    echo clock_ticks "$(getconf CLK_TCK)"
    awk '{{print "uptime", $1}}' /proc/uptime
    echo sampled
done
'''
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', '-o', 'ExitOnForwardFailure=yes',
           '-L', f'{LOOPBACK}:{port}:{LOOPBACK}:25978', host, command]
    log = ROOT / 'build/reference-arm.log'
    with log.open('w') as output, subprocess.Popen(ssh, stdin=subprocess.PIPE, stdout=output,
                                                 stderr=subprocess.STDOUT, text=True) as proc:
        try:
            end = monotonic() + 20
            while 'Ready' not in log.read_text().splitlines():
                if proc.poll() is not None or monotonic() > end:
                    raise RuntimeError(f'ARM64 reference startup failed. Check {log}')
                sleep(.1)
            assert 'Seed 34, radius 10, 4 terrain workers' in log.read_text()
            def sample():
                previous = log.read_text().splitlines().count('sampled')
                proc.stdin.write('sample\n')
                proc.stdin.flush()
                deadline = monotonic() + 5
                while log.read_text().splitlines().count('sampled') == previous:
                    if proc.poll() is not None or monotonic() > deadline:
                        raise RuntimeError('Missing ARM64 memory reading')
                    sleep(.05)
                rows = log.read_text().splitlines()
                return {key: float(value) for key, value, *_ in (row.split() for row in rows if
                        row.startswith(('cpu_ticks ', 'clock_ticks ', 'uptime ', 'Rss:', 'VmHWM:')))}
            yield (LOOPBACK, port), sample if measurements else None
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.terminate()
                raise
            if proc.returncode == 0:
                assert 'Clean shutdown' in log.read_text().splitlines()
            else:
                raise RuntimeError(f'ARM64 session exit {proc.returncode}. Check {log}')


def text_field(buf):
    return buf.read(read_var(buf.read)).decode()


def read_table(data):
    buf = BytesIO(data)
    name = text_field(buf)
    keys = []
    for _ in range(read_var(buf.read)):
        keys.append(text_field(buf))
        assert buf.read(1) == b'\0', 'unexpected inline data after core negotiation'
    assert not buf.read()
    return name, keys


def read_tags(data):
    buf = BytesIO(data)
    tags = {}
    for _ in range(read_var(buf.read)):
        owner = text_field(buf)
        for _ in range(read_var(buf.read)):
            tag = text_field(buf)
            tags[(owner, tag)] = frozenset(read_var(buf.read) for _ in range(read_var(buf.read)))
    assert not buf.read()
    return tags


class Observer(Client):
    """Record what was actually sent, with no Blood-specific window assertions."""
    def login(self):
        self.sock.settimeout(15)
        self.tables, self.tags, self.config = {}, {}, []
        self.batch = None
        self.events = []
        self.initial = {}
        self.record = None
        assert self.hello(PROBE) == (3, var(512))
        kind, data = self.recv()
        assert kind == 2 and data.endswith(b'\2')
        self.send(3)
        self.compressed = True
        self.state = 'configuration'
        self.settings(2)
        while True:
            kind, data = self.recv()
            self.config.append(kind)
            if kind == 15:
                assert data == b'\1' + string('minecraft') + string('core') + string('26.4.1')
                self.send(7, data)
            elif kind == 7:
                name, keys = read_table(data)
                assert name not in self.tables
                self.tables[name] = keys
            elif kind == 14:
                self.tags = read_tags(data)
            elif kind == 3:
                self.send(3)
                break
        self.state = 'play'
        kind, data = self.recv()
        assert kind == 51
        self.info = join_info(data)
        self.limit = self.info['limit']

    def observe(self):
        kind, data = self.recv()
        self.packets.append(kind)
        if self.record is not None and kind in (5, 9, 50):
            self.record.append((kind, data))
        if kind == 74:
            token, p = unvar(data)
            assert len(p) == 60
            self.pos = struct.unpack('>ddd', p[:24])
            self.teleports.append(self.pos)
            self.send(0, var(token) + p[:24] + p[48:56])
            if len(self.teleports) == 1:
                self.send(44)
        elif kind == 97:
            x, rest = signed(data)
            z, tail = signed(rest)
            assert not tail
            self.center = (x, z)
            self.events.append('center')
        elif kind == 98:
            self.limit, tail = unvar(data)
            assert not tail
        elif kind == 39:
            z, x = struct.unpack('>ii', data)
            self.forgotten.append((x, z))
            assert self.loaded.pop((x, z), None) is not None, ('unknown unload', x, z)
            self.events.append('forget')
        elif kind == 13:
            assert self.batch is None
            self.batch = 0
        elif kind == 47:
            key = struct.unpack('>ii', data[:8])
            assert self.batch is not None and key not in self.loaded, ('duplicate chunk', key)
            self.received.append(key)
            self.loaded[key] = data
            self.batch += 1
            self.events.append('load')
        elif kind == 12:
            assert self.batch and data == var(self.batch)
            self.batches.append(self.batch)
            self.batch = None
            self.send(11, struct.pack('>f', 20.))
        elif kind == 46:
            self.send(28, data)
        elif kind == 33:
            raise AssertionError(('disconnect', data[:120]))
        if kind in (11, 17, 40, 45, 66, 100, 106, 107, 108, 116):
            self.initial.setdefault(kind, data)
        return kind

    def phase(self, name, center=None, warp=None):
        start = last_change = monotonic()
        sent, dropped, batches = len(self.received), len(self.forgotten), len(self.batches)
        events = len(self.events)
        clocks = 0
        while True:
            packet_id = self.observe()
            now = monotonic()
            if packet_id in (74, 97, 98, 39, 47, 12) or (self.record is not None and packet_id == 50):
                last_change = now
                clocks = 0
            if packet_id == 116:
                clocks += 1
            assert now - start < 65, (name, self.center, self.pos, len(self.loaded), clocks)
            # Wait for a quiet clock interval even after the expected set
            # arrives. Collect a differing footprint as evidence too.
            if self.batch is not None or self.center is None or not self.loaded or not clocks:
                continue
            if center is not None and self.center != center:
                continue
            if warp is not None and self.pos != warp:
                continue
            if now - last_change >= .35 and (clocks >= 5 or self.loaded.keys() == window(self.center, self.radius)):
                break
        summary = dict(name=name, center=self.center, radius=self.radius,
                       loaded=set(self.loaded), received=set(self.received[sent:]),
                       forgotten=set(self.forgotten[dropped:]), batches=self.batches[batches:],
                       order=list(dict.fromkeys(self.events[events:])))
        assert len(summary['received']) == len(self.received) - sent
        assert len(summary['forgotten']) == len(self.forgotten) - dropped
        message(name, self.center, len(self.loaded), '+', len(summary['received']), '-', len(summary['forgotten']))
        return summary


def capture(address, console, *, test_operator=False, trace=None):
    with closing(Client(address)) as probe:
        probe.sock.sendall(probe.handshake(1))
        probe.send(0)
        size, data = unvar(probe.until(0))
        assert len(data) == size
        status = json.loads(data)
        assert status['version'] == {'name': '26.4.1', 'protocol': 779}
        probe.send(1, b'12345678')
        assert probe.recv() == (1, b'12345678')
    with closing(Observer(address, trace)) as c:
        if test_operator:
            assert address[0] == LOOPBACK and console is None
            def send_command(text):
                c.send(7, string(text))
                c.send(13)
            console = send_command

        def teleport(x, z, y=160):
            if console:
                console(f'tp {PROBE} {x + .5} {y} {z + .5}')
            else:
                c.send(7, string(f'tp {x} {y} {z}'))
            return c.phase(f'teleport {x} {z}', (x // 16, z // 16), (x + .5, float(y), z + .5))

        c.login()
        initial = c.phase('login')
        spawn = c.teleports[0]
        # Natural spawn points vary. Normalize the first view and then
        # compare every subsequent arrival/removal coordinate for coordinate.
        origin = teleport(0, 0)
        samples = dict(c.loaded)
        steps = []
        for radius in (3, 4, 5, 6, 7, 8, 9, 10, 8):
            c.settings(radius)
            steps.append(c.phase(f'distance {radius}', (0, 0)))
        steps.append(teleport(15, 0))
        for x, z in ((16., .5), (15.99, .5), (15.99, -.01), (16., 0.)):
            c.move(x, 160, z)
            steps.append(c.phase(f'move {x} {z}', (int(x // 16), int(z // 16))))
        c.settings(2)
        steps.append(c.phase('distance 2', (1, 0)))
        steps.append(teleport(-113, -97))
        samples.update(c.loaded)
        steps.append(teleport(0, 0))
        edits = edit_light(c, teleport, console)
        fixture = compare_fixture(c, teleport, console)
        return dict(login=c.info, registries=c.tables, tags=c.tags, config=c.config,
                    spawn=spawn, first_batch=initial['batches'][0], center=origin['loaded'],
                    samples=samples, route=steps, packets=set(c.packets), initial=c.initial,
                    radius_updates=c.packets.count(98), edits=edits, fixture=fixture)


def compare(official, blood):
    from terrain_report import compare_terrain

    tables = [source['registries'] for source in (official, blood)]
    shared = tables[0].keys() & tables[1].keys()
    exact_tables = {name for name in shared if tables[0][name] == tables[1][name]}
    same_keys = {name for name in shared if set(tables[0][name]) == set(tables[1][name])}
    a_tags, b_tags = official['tags'], blood['tags']
    common_tags = a_tags.keys() & b_tags.keys()
    registries = dict(java=len(tables[0]), blood=len(tables[1]), common=len(shared),
                      identical_order=len(exact_tables), same_members=len(same_keys),
                      different_order=sorted(same_keys - exact_tables), different_keys=sorted(shared - same_keys),
                      only_java=sorted(tables[0].keys() - shared), only_blood=sorted(tables[1].keys() - shared))
    tags = dict(java=len(a_tags), blood=len(b_tags), common=len(common_tags),
                identical_numeric_members=sum(a_tags[k] == b_tags[k] for k in common_tags))
    route = []
    for a, b in zip(official['route'], blood['route'], strict=True):
        assert a['name'] == b['name']
        result = dict(step=a['name'], center=b['center'], radius=b['radius'],
                      center_matches=a['center'] == b['center'], radius_matches=a['radius'] == b['radius'],
                      java_batches=len(a['batches']), blood_batches=len(b['batches']),
                      java_order=a['order'], blood_order=b['order'])
        for field in ('loaded', 'received', 'forgotten'):
            result[field] = len(b[field])
            result[field + '_difference'] = len(a[field] ^ b[field])
        result['matches'] = (result['center_matches'] and result['radius_matches'] and
                             all(result[key + '_difference'] == 0 for key in ('loaded', 'received', 'forgotten')))
        route.append(result)
    native_hash = sha256()
    for coord, body in sorted(blood['samples'].items()):
        native_hash.update(struct.pack('>ii', *coord))
        native_hash.update(body)
    return dict(
        reference='26.4.1', protocol=779, seed=34,
        java_login=official['login'], blood_login=blood['login'],
        java_spawn=official['spawn'], blood_spawn=blood['spawn'],
        first_batches=[official['first_batch'], blood['first_batch']],
        server_radius_updates=[official['radius_updates'], blood['radius_updates']],
        initialization={name: kind in official['initial'] and
                        official['initial'][kind] == blood['initial'].get(kind)
                        for name, kind in (('difficulty', 11), ('world_border', 45), ("held_slot", 108), ("experience", 106), ("health", 107))},
        spawn_dimension_matches=official['initial'][100][:-16] == blood['initial'][100][:-16],
        command_bytes=[len(source['initial'][17]) for source in (official, blood)],
        abilities_match=official['initial'].get(66) == blood['initial'].get(66),
        loading_event_matches=official['initial'].get(40) == blood['initial'].get(40),
        registries=registries, tags=tags,
        config_java_only=sorted(set(official['config']) - set(blood['config'])),
        config_blood_only=sorted(set(blood['config']) - set(official['config'])),
        play_java_only_observed=sorted(official['packets'] - blood['packets']),
        play_blood_only_observed=sorted(blood['packets'] - official['packets']),
        origin_difference=len(official['center'] ^ blood['center']),
        steps_matching=sum(s['matches'] for s in route), steps_tested=len(route),
        blood_sample_sha256=native_hash.hexdigest(), terrain=compare_terrain(official, blood),
        edits=compare_edits(official['edits'], blood['edits']),
        fixture=differences(official['fixture'], blood['fixture']), route=route)


def validate_behavior(result):
    """Require the same gameplay checks for every compatible server."""
    assert result['steps_matching'] == result['steps_tested'] and result['origin_difference'] == 0
    assert result['server_radius_updates'] == [0, 0]
    for key in ('players', 'limit', 'simulation'):
        assert result['java_login'][key] == result['blood_login'][key]
    assert result['registries']['identical_order'] == result['registries']['java'] == result['registries']['blood']
    assert result['tags']['identical_numeric_members'] == result['tags']['java'] == result['tags']['blood']
    assert not result['config_java_only'] and not result['config_blood_only']
    assert all(result['initialization'].values()), result['initialization']
    assert result['spawn_dimension_matches'] and all(result['command_bytes'])
    assert result['abilities_match'] and result['loading_event_matches']
    assert result['fixture']['matched'] == result['fixture']['checks'], result['fixture']['mismatches']
    assert result['fixture']['java']['acknowledgements'] == result['fixture']['blood']['acknowledgements']
    assert result['terrain']['chunks'] == 98
    assert result['terrain']['java_heightmap_types'] == result['terrain']['blood_heightmap_types']
    for trial, state, sequence in zip(result['edits'], (9099, 0), (61, 62), strict=True):
        assert trial['sky_matched'] == trial['matched'] == trial['positions']
        for server in ('java', 'blood'):
            observation = trial[server]
            assert observation['states'][-1] == state
            assert observation['acknowledgements'] == [sequence]
            assert observation['explicit_block_sections'] == 4
            assert observation['analytic_matches'] == trial['positions']


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'build/reference.json')
    parser.add_argument('--arm-host', help='Test the installed ARM64 build through a loopback SSH tunnel')
    args = parser.parse_args()
    (ROOT / 'build').mkdir(exist_ok=True)
    arch = 'arm64' if args.arm_host else 'amd64'
    binary = ROOT / f'build/workshop-{arch}'
    binary_digest = digest(binary)
    message('Starting the isolated 26.4.1 reference')
    with vanilla() as server:
        java = capture(*server)
    message('Starting an in-memory native server')
    with arm64(args.arm_host, binary_digest) if args.arm_host else native() as server:
        candidate = capture(*server)
    result = compare(java, candidate)
    assert binary_digest == digest(binary)
    result['blood_arch'] = arch
    result['blood_binary_sha256'] = binary_digest
    result['java_bundle_sha256'] = BUNDLE_DIGEST
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'route'}, indent=2))
    validate_behavior(result)
    print(f'PASS tracking, limits, registries, tags, abilities, loading, heightmaps and corner light. See {args.output}')


if __name__ == '__main__':
    main()
