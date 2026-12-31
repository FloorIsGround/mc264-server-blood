"""Shared loopback worlds and packet client for paired protocol 779 tests."""
from contextlib import contextmanager
from hashlib import md5
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import UUID
import json
import os
import re
import struct
import subprocess

from anvil import _Nbt
from beichen import candidate, fixture
from beichen_data import FULL
from beichen_reference import write_test_operator
from protocol import read_var, string
from reference import BUNDLE_DIGEST, LOCAL, Observer, PROBE, ROOT, digest, vanilla_restarts


def network_tag(data):
    decoder = _Nbt(data)
    tag = decoder.value(decoder.number(1))
    return tag, data[decoder.pos:]


class Witness(Observer):
    """A stock protocol connection. No console commands on behalf of guests."""

    def __init__(self, addr, name=PROBE):
        super().__init__(addr)
        self.name = name
        self.changes = []
        self.feedback = []
        self.pings = 0
        self.pong = None
        self.age = -1
        self.op = 0

    def hello(self, unused):
        return super().hello(self.name)

    def recv(self):
        kind, raw = super().recv()
        if self.state!='play':
            return kind,raw
        if kind==51:
            src = BytesIO(raw)
            self.eid, = struct.unpack('>i',src.read(4))
            self.hardcore = bool(src.read(1)[0])
            for _ in range(read_var(src.read)):
                src.read(read_var(src.read))
            for _ in range(3):
                read_var(src.read)
            self.login_flags = list(src.read(3))
        elif kind==35:
            eid, event = struct.unpack('>iB',raw)
            if eid==self.eid:
                if 24<=event<=28:
                    self.op = event-24
                self.changes.append(['entity',event])
        elif kind==40:
            event,value = struct.unpack('>Bf',raw)
            self.changes.append(['game',event,value])
        elif kind==11:
            self.changes.append(['difficulty',*raw])
        elif kind==64:
            self.pong = raw
        elif kind==116:
            self.age = struct.unpack_from('>q',raw)[0]
        elif kind==125:
            self.feedback.append(network_tag(raw)[0])
        return kind,raw

    def fence(self):
        self.pings += 1
        tag = struct.pack('>q',self.pings)
        self.send(13)
        self.send(38,tag)
        end = monotonic()+12
        while self.pong!=tag:
            self.observe()
            assert monotonic()<end, 'Missing ping response'

    def wait(self, until, label, timeout=12):
        end = monotonic()+timeout
        while not until():
            sleep(.055)
            self.fence()
            assert monotonic()<end,(label,self.feedback[-2:])

    def settle(self,seconds=.2):
        end = monotonic()+seconds
        while monotonic()<end:
            sleep(.05)
            self.fence()

    def issue(self,cmd):
        self.send(7,string(cmd))

    def join(self,console=None,operator=False):
        self.login()
        self.phase('join')
        if operator:
            assert self.name==PROBE
            if console is not None and self.op<2:
                console('op '+PROBE)
            self.wait(lambda:self.op>=2,'operator grant')
        else:
            assert self.op==0
        self.feedback.clear()
        self.changes.clear()
        return self


@contextmanager
def desktop(exe,folder,distance,options=(),*,capacity=8,online=False):
    """Run the same primary binary on an ephemeral port with a fresh test directory."""
    if type(online) is not bool:
        raise ValueError('Choose a boolean online-mode setting')
    if type(capacity) is not int or not 1<=capacity<=8:
        raise ValueError('Use 1..8 test slots')
    eula = LOCAL/'eula.txt'
    assert 'eula=true' in eula.read_text().splitlines()
    (folder/'eula.txt').write_bytes(eula.read_bytes())
    args = [exe.resolve(strict=True),'--bind','127.0.0.1','--port','0','--work-dir','.',
            '--world-dir','world','--threads','4','--chunk-workers','4','--forwarding','none',
            '--online-mode',str(online).lower(),'--vanilla-data',FULL,'--generator','vanilla','--seed','34',
            '--difficulty','peaceful','--gamemode','creative','--compression','512',
            '--max-players',str(capacity),'--spawn-protection','0','--view-distance',str(distance),
            '--simulation-distance','3',*options]
    env = dict(os.environ,BLOOD_THREADS='4',MALLOC_ARENA_MAX='8',BAM_WORKER_SKY='1',
               BAM_SHARE_TERRAIN='3',BAM_STAGE_REGIONS='1',BAM_SAVE_BATCH_FRAMES='16',
               BAM_PACE_TICKS='1',BAM_BATCH_LIGHT='1',BAM_TERRAIN_LANES='8',
               BAM_FLIGHT_LEAD='2',BAM_SMOOTH_UNLOAD='1')
    log = folder/'native.log'
    with log.open('wb') as stream:
        proc = subprocess.Popen(['nice','-n','19',*args],cwd=folder,env=env,
                                stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.STDOUT)
        try:
            end = monotonic()+90
            while True:
                match = re.search(rb'^READY port=(\d+) rcon_port=0 forwarding=none vanilla_data=yes',
                                  log.read_bytes(),re.M)
                if match:
                    break
                if monotonic()>end or proc.poll() is not None:
                    raise RuntimeError(log.read_text(errors='replace')[-650:])
                sleep(.1)
            yield ('127.0.0.1',int(match[1])),None
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
            if proc.returncode or b'Clean shutdown, saved ' not in log.read_bytes():
                raise RuntimeError(log.read_text(errors='replace')[-650:])


def add_arguments(parser):
    parser.add_argument('output',type=Path)
    version = parser.add_mutually_exclusive_group(required=True)
    version.add_argument('--reference',action='store_true')
    version.add_argument('--exe',type=Path)
    parser.add_argument('--host',help='Use a staged ARM64 executable on this test machine')
    parser.add_argument('--against',type=Path,help='Java capture for comparison')
    parser.add_argument('--distance',type=int,default=3,choices=range(3,17))
    args = parser.parse_args()
    if not __debug__ or args.output.exists() or (args.reference and (args.host or args.against)):
        parser.error('Enable assertions and choose a new output and one server type')
    if args.host is not None and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.@-]*',args.host):
        parser.error('Invalid host')
    return args


@contextmanager
def worlds(args, *, operator=True, local_options=(), hardcore=False, tick_limit=7800, pause_seconds=None):
    """Yield a sequential launcher. Saved bytes are exposed after clean shutdown only."""
    if pause_seconds is not None and (type(pause_seconds) is not int or not -1<=pause_seconds<=60):
        raise ValueError('Invalid test pause interval')
    wrote_settings=pause_seconds is not None
    def settings(force):
        nonlocal wrote_settings
        wrote_settings=True
        if type(force) is not bool or type(hardcore) is not bool:
            raise ValueError('Use boolean game mode flags')
        idle='' if pause_seconds is None else f'pause-when-empty-seconds={pause_seconds}\n'
        return idle+f'hardcore={str(hardcore).lower()}\nforce-gamemode={str(force).lower()}\n'
    if args.reference:
        assert not local_options
        with vanilla_restarts(distance=args.distance,simulation=3,hardcore=hardcore,pause_seconds=pause_seconds) as launch:
            yield launch
    elif args.host:
        assert not local_options
        ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',args.host]
        with fixture(ssh,full=True) as work:
            from bam_spawn_fixture import OPTION,copy_spawn
            if not hardcore and os.environ.get(OPTION):
                if args.distance!=8:
                    raise ValueError('Prepared spawn is only for view 8')
                copy_spawn(ssh,work[0],args.exe,os.environ[OPTION])
            if operator:
                write_test_operator(ssh,work[0])
            @contextmanager
            def launch(on_saved=None,*,force_mode=False):
                if hardcore or force_mode or wrote_settings:
                    subprocess.run([*ssh,f'cd {work[0]} && test ! -L server.properties && cat > server.properties'],
                                   input=settings(force_mode).encode(),check=True,timeout=15)
                with candidate(args.host,'vanilla',4,args.distance,simulation=3,full=True,reuse=work,
                               workers=4,worker_sky=True,share_terrain=3,stage_regions=True,
                               save_batch_frames=16,terrain_lanes=8,flight_lead=2,batch_light=True,
                               smooth_unload=True,arenas=8,guard=True,executable=args.exe,
                               normal_survival=hardcore,tick_limit=tick_limit) as addr:
                    yield addr,None
                if on_saved is not None:
                    with TemporaryDirectory(dir=ROOT/'build') as tmp:
                        # Copy only the two small metadata files the rule tests read.
                        for name in ('level.dat','data/minecraft/game_rules.dat'):
                            data = subprocess.check_output([*ssh,f'cd {work[0]} && cat world/{name}'])
                            dest = Path(tmp)/name
                            dest.parent.mkdir(exist_ok=True,parents=True)
                            dest.write_bytes(data)
                        on_saved(Path(tmp))
            yield launch
    else:
        with TemporaryDirectory(dir=ROOT/'build',prefix='paired-779-') as tmp:
            folder = Path(tmp)
            if operator:
                uid = UUID(bytes=md5(('OfflinePlayer:'+PROBE).encode(),usedforsecurity=False).digest(),version=3)
                entry = dict(uuid=str(uid),name=PROBE,level=2,bypassesPlayerLimit=False)
                (folder/'ops.json').write_text(json.dumps([entry]))
            @contextmanager
            def launch(on_saved=None,*,force_mode=False):
                if hardcore or force_mode or wrote_settings:
                    (folder/'server.properties').write_text(settings(force_mode))
                profile=('--gamemode','survival','--difficulty','normal') if hardcore else ()
                with desktop(args.exe,folder,args.distance,(*profile,*local_options)) as server:
                    yield server
                if on_saved is not None:
                    on_saved(folder/'world')
            yield launch


def compare(args,exam):
    binary = BUNDLE_DIGEST if args.reference else digest(args.exe)
    print('Testing',binary[:12],flush=True)
    result = exam(args)
    if args.exe:
        assert digest(args.exe)==binary
    with args.output.open('x') as output:
        json.dump(dict(binary=binary,exam=exam.__module__,result=result),output,indent=2,sort_keys=True)
    if args.against:
        expected = json.loads(args.against.read_bytes())
        assert expected['binary']==BUNDLE_DIGEST
        assert set(result)==set(expected['result'])
        wrong = [key for key in result if result[key]!=expected['result'][key]]
        if wrong:
            for key in wrong[:12]:
                print('Difference',key,'Java',str(expected['result'][key])[:340],
                      'BAM',str(result[key])[:340])
            raise AssertionError(f'{len(wrong)} unmatched observations of {len(result)}')
        print('Matched',len(result),'observations')
    else:
        print('Recorded',len(result),'observations')
