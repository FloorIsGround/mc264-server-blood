#!/usr/bin/env python3
"""Drive a stock 26.4.1 client through fresh Survival and cold restarts.

Use an isolated software display and the pinned local client files. No
commands, game packet injection, launcher data or live worlds are required.
The seed-5 route is an end-to-end smoke test, not a general survival bot.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha1
from io import BytesIO
from math import atan2,degrees,floor,hypot
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
from time import monotonic,sleep
import json
import os
import re
import secrets
import select
import shutil
import socket
import struct
import subprocess
import zlib

from anvil import _registries,_state
from bam_save_bridge import dat,items
from beichen_data import FULL
from bam_session import desktop
from beichen import candidate,fixture
from protocol import unvar
from reference import LOCAL,ROOT,digest
from reference_water import changes
from travel import block_state


def client_files(client):
    """Only use the pinned local files. No launcher, user settings, tokens or downloads."""
    def verify(path,expected):
        with path.open('rb') as stream:
            h=sha1()
            for part in iter(lambda:stream.read(1024*1024),b''):
                h.update(part)
        if h.hexdigest()!=expected:
            raise ValueError(f'Unexpected client file {path.name}')

    verify(client/'version.json','2e78ccd27d8b41f8450ba452a9d47689ee544578')
    info=json.loads((client/'version.json').read_bytes())
    verify(client/'client.jar',info['downloads']['client']['sha1'])
    verify(client/'assets/indexes/36.json',info['assetIndex']['sha1'])
    cp=[]
    for lib in info['libraries']:
        if 'rules' in lib and {'action':'allow','os':{'name':'linux'}} not in lib['rules']:
            continue
        if lib['name'].endswith(':linux-aarch_64'):
            continue
        rec=lib['downloads']['artifact']
        jar=client/'lib'/Path(rec['path']).name
        verify(jar,rec['sha1'])
        cp.append(jar)
    assert len(set(cp))==len(cp)
    return os.pathsep.join(map(str,[*cp,client/'client.jar']))


@contextmanager
def process(cmd,env,cwd,stream,**options):
    p=subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                       stderr=subprocess.STDOUT,stdout=stream,**options)
    try:
        yield p
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


@contextmanager
def screen(profile):
    for key in ('home','game','runtime','tmp','native/java','native/jna','native/lwjgl','native/netty'):
        (profile/key).mkdir(mode=0o700,parents=True)
    auth=profile/'authority'
    auth.touch(mode=0o600)
    env=dict(PATH='/usr/bin:/bin',LANG='C.UTF-8',HOME=str(profile/'home'),TMPDIR=str(profile/'tmp'),
             XDG_RUNTIME_DIR=str(profile/'runtime'),XAUTHORITY=str(auth),LIBGL_ALWAYS_SOFTWARE='1',
             GALLIUM_DRIVER='llvmpipe',LP_NUM_THREADS='2',OMP_NUM_THREADS='1',SDL_VIDEO_DRIVER='x11',
             ALSOFT_DRIVERS='null',SDL_AUDIO_DRIVER='dummy')
    secret=secrets.token_hex(16)
    def grant(display):
        subprocess.run(['xauth','source','-'],input=f'add :{display} . {secret}\n',env=env,
                       cwd=profile,text=True,check=True,timeout=5)
    grant(0)
    r,w=os.pipe()
    with os.fdopen(r,'rb') as reader,os.fdopen(w,'wb') as writer,(profile/'x.log').open('wb') as log:
        cmd=['Xvfb','-displayfd',str(w),'-auth',str(auth),'-nolisten','tcp','-screen','0',
             '800x480x24','+extension','GLX','-noreset']
        with process(cmd,env,profile,log,pass_fds=(w,)) as server:
            writer.close()
            assert select.select([reader],[],[],10)[0]
            display=int(reader.readline(10))
            assert display>0 and server.poll() is None
            grant(display)
            env['DISPLAY']=':'+str(display)
            renderer=subprocess.check_output(['glxinfo','-B'],cwd=profile,env=env,text=True,timeout=10)
            assert re.search('renderer string:.*llvmpipe',renderer,re.I)
            yield env


OPTIONS="""version:5141
onboardAccessibility:false
renderDistance:8
simulationDistance:3
maxFps:25
mipmapLevels:0
enableVsync:false
particles:2
entityShadows:false
soundCategory_master:0.0
soundCategory_music:0.0
rawMouseInput:false
mouseSensitivity:0.5
guiScale:2
tutorialStep:none
"""


@contextmanager
def stock(client,cp,port,output):
    with TemporaryDirectory(dir=LOCAL,prefix='stock-profile-') as tmp:
        profile=Path(tmp)
        with screen(profile) as env:
            game=profile/'game'
            (game/'options.txt').write_text(OPTIONS)
            cmd=['nice','-n','19','ionice','-c','3','taskset','--cpu-list',','.join(map(str,sorted(os.sched_getaffinity(0))[:2])),
                 'java','-XX:ActiveProcessorCount=2','-XX:+UseSerialGC','-Xms256m','-Xmx1536m',
                 '-XX:StackShadowPages=32','--enable-native-access=ALL-UNNAMED',
                 '--add-exports','java.base/jdk.internal.misc=ALL-UNNAMED',
                 '-Duser.home='+env['HOME'],'-Djava.io.tmpdir='+env['TMPDIR'],
                 '-Djava.library.path='+str(profile/'native/java'),'-Djna.tmpdir='+str(profile/'native/jna'),
                 '-Dorg.lwjgl.system.SharedLibraryExtractPath='+str(profile/'native/lwjgl'),
                 '-Dio.netty.native.workdir='+str(profile/'native/netty'),'-Dio.netty.eventLoopThreads=1',
                 '-cp',cp,'net.minecraft.client.main.Main','--version','26.4.1','--versionType','release',
                 '--gameDir',str(game),'--assetsDir',str(client/'assets'),'--assetIndex','36',
                 '--width','800','--height','480','--graphicsBackend','OPENGL','--offlineDeveloperMode',
                 '--username','BamFresh','--accessToken','','--quickPlayMultiplayer',f'127.0.0.1:{port}']
            with (output/'client.log').open('xb') as stream,process(cmd,env,game,stream) as proc:
                yield Controls(proc,env,game,output)


class Controls:
    def __init__(self,proc,env,cwd,out):
        self.proc,self.env,self.cwd,self.out=proc,env,cwd,out

    def run(self,*args):
        assert self.proc.poll() is None
        return subprocess.check_output(list(map(str,args)),env=self.env,cwd=self.cwd,timeout=8,text=True)

    def input(self,*args):
        self.run('xdotool',*args)

    def capture(self,name):
        sleep(.25)
        self.run('import','-window','root',self.out/(name+'.png'))

    def press(self,key,delay=.2):
        self.input('key','--delay','95',key)
        sleep(delay)

    def hold(self,key,seconds):
        mouse=isinstance(key,int)
        self.input('mousedown' if mouse else 'keydown',key)
        try:
            sleep(seconds)
        finally:
            self.input('mouseup' if mouse else 'keyup',key)
        sleep(.22)

    def point(self,x,y,button=1,shift=False):
        self.input('mousemove',x,y)
        sleep(.17)
        if shift:
            self.input('keydown','Shift_L')
        try:
            self.hold(button,.10)
        finally:
            if shift:
                self.input('keyup','Shift_L')

    def aim(self,state,yaw,pitch):
        for _ in range(20):
            a,b=state.angles
            dx=(yaw-a+180)%360-180
            dy=pitch-b
            if abs(dx)<.5 and abs(dy)<.5:
                sleep(.28)
                if state.angles==(a,b):
                    return
                continue
            def pixels(v):
                return max(-180,min(180,round(v/.15)))
            self.input('mousemove_relative','--',pixels(dx),pixels(dy))
            until=monotonic()+1.5
            while state.angles==(a,b) and monotonic()<until:
                sleep(.055)
            sleep(.22)
        raise RuntimeError(('Could not aim',state.angles,(yaw,pitch)))


class Observation:
    """Observe only this offline client's position, world updates and actions."""
    def __init__(self):
        self.chunks={}
        self.bar={}
        self.items={v['id']:v['name'].removeprefix('minecraft:') for v in json.loads((FULL/'data/items.json').read_bytes())['items']}
        self.edits={}
        self.pos=None
        self.angles=None
        self.actions=[]
        self.releases={}
        self.confirmed=[]
        self.pickups=[]
        self.clicks=[]
        self.active=0
        self.menus=[]
        self.health=[]
        self.cooked=None
        self.eid=None
        self.permission=0
        self.teleports=0
        self.updates=0
        self.packets=0
        self.spawn=None
        self.error=None
        self.loaded=Event()
        self.stopped=Event()

    def ingest(self,to_server,k,data):
        self.packets+=1
        if to_server:
            assert k not in (7,8,57),'Unexpected command or Creative inventory change'
            if k in (30,31):
                self.pos=struct.unpack_from('>ddd',data)
            if k in (31,32):
                self.angles=struct.unpack_from('>ff',data,24 if k==31 else 0)
            if k==41:
                mode,fields=unvar(data)
                x,y,z,_=next(changes(9,fields[:8]+b'\0'))
                self.actions.append((mode,(x,y,z)))
                if mode==3:
                    seq,tail=unvar(fields[9:])
                    assert not tail
                    self.releases[seq]=(x,y,z)
            if k==44:
                self.loaded.set()
            if k==18:
                menu,rest=unvar(data)
                state,rest=unvar(rest)
                self.clicks.append((menu,state,*struct.unpack_from('>hbB',rest)))
            if k==19:
                self.active=0
            return
        if k==5:
            # A later packet correcting a pop-back is too late. Sample exactly
            # what the client knows when it drops the cached prediction.
            seen,tail=unvar(data)
            assert not tail
            for seq in list(self.releases):
                if seq<=seen:
                    target=self.releases.pop(seq)
                    self.confirmed.append((target,self.state(target)))
        if k==128:
            target,tail=unvar(data)
            who,tail=unvar(tail)
            count,tail=unvar(tail)
            if who==self.eid:
                self.pickups.append((target,count))
        if k==51:
            self.eid=struct.unpack_from('>i',data)[0]
        if k==35:
            entity,code=struct.unpack('>iB',data)
            if entity==self.eid and 24<=code<=28:
                self.permission=code-24
                assert self.permission==0,'The Survival guest has operator permissions'
        if k==74:
            _,data=unvar(data)
            self.pos=struct.unpack_from('>ddd',data)
            self.angles=struct.unpack_from('>ff',data,48)
            self.teleports+=1
        if k==47:
            key=struct.unpack_from('>ii',data)
            self.chunks[key]=data
        if k in (9,87):
            for x,y,z,state in changes(k,data):
                self.edits[x,y,z]=state
        if k==107:
            food,tail=unvar(data[4:])
            self.health.append([struct.unpack_from('>f',data)[0],food,struct.unpack_from('>f',tail)[0]])
        if k==100:
            self.spawn=next(changes(9,data[-16:-8]+bytes(1)))[:3]
        if k==21 and self.active and self.menus[-1]==15:
            cid,packet=unvar(data)
            _,packet=unvar(packet)
            if cid==self.active and struct.unpack_from('>h',packet)[0]==2:
                count,tail=unvar(packet[2:])
                if count:
                    item,_=unvar(tail)
                    self.cooked=[self.items[item],count]
        if k in (21,111):
            cid,tail=unvar(data)
            if k==21 and not cid:
                _,tail=unvar(tail)
                hot=struct.unpack_from('>h',tail)[0]-36
                tail=tail[2:]
            else:
                hot=cid if k==111 else -1
            if 0<=hot<9:
                n,tail=unvar(tail)
                if n:
                    item,_=unvar(tail)
                    self.bar[hot]=(self.items.get(item),n)
                else:
                    self.bar.pop(hot,None)
        if k in (19,21,111):
            self.updates+=1
        if k==61:
            self.active,data=unvar(data)
            screen,_=unvar(data)
            self.menus.append(screen)
        if k==18:
            self.active=0
        if k==33:
            raise AssertionError('Client disconnected during gameplay')

    def state(self,pos):
        x,y,z=pos
        if pos in self.edits:
            return self.edits[pos]
        return block_state(self.chunks[x//16,z//16],x,y,z)

    def wait(self,fn,label,seconds=10):
        until=monotonic()+seconds
        while not fn():
            if self.error:
                raise self.error
            if self.stopped.is_set() or monotonic()>until:
                raise RuntimeError((label,self.pos,self.angles,len(self.chunks),self.packets))
            sleep(.08)


def next_frame(b):
    n=0
    for i,v in enumerate(b[:3]):
        n|=(v&127)<<(7*i)
        if v<128:
            stop=i+1+n
            if len(b)<stop:
                return None
            assert n
            data=bytes(b[i+1:stop])
            del b[:stop]
            return data
    if len(b)>=3:
        raise ValueError('Invalid length')


def observe(client,server,state):
    phase='handshake'
    compressed=False
    buffers={client:bytearray(),server:bytearray()}
    while True:
        incoming=select.select(list(buffers),[],[],1)[0]
        for source in incoming:
            to_server=source is client
            part=source.recv(65536)
            if not part:
                return phase
            buf=buffers[source]
            buf.extend(part)
            while (frame:=next_frame(buf)) is not None:
                if compressed:
                    n,frame=unvar(frame)
                    if n:
                        assert 512<=n<=2**21
                        frame=zlib.decompressobj().decompress(frame,n+1)
                        assert len(frame)==n
                k,data=unvar(frame)
                if phase=='handshake':
                    assert to_server and k==0 and unvar(data)[0]==779
                    phase='status' if data[-1]==1 else 'login'
                elif phase=='login':
                    if not to_server:
                        assert k!=1,'The isolated server must use offline mode'
                    if to_server and k==3:
                        phase='configuration'
                        compressed=True
                elif phase=='configuration':
                    if to_server and k==3:
                        phase='play'
                elif phase=='play':
                    state.ingest(to_server,k,data)
            # Pass through the original bytes without synthesizing a game action.
            (server if to_server else client).sendall(part)


@contextmanager
def instrument(addr,observer=Observation):
    if addr[0]!='127.0.0.1':
        raise ValueError('Only a private loopback fixture is allowed')
    state=observer()
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        listener.listen(2)
        listener.settimeout(1)
        finish=Event()
        def run():
            try:
                while not finish.is_set():
                    try:
                        conn,_=listener.accept()
                    except TimeoutError:
                        continue
                    with conn,socket.create_connection(addr,timeout=8) as server:
                        server.settimeout(8)
                        conn.settimeout(8)
                        if observe(conn,server,state)!='status':
                            return
            except Exception as exc:
                state.error=exc
            finally:
                state.stopped.set()
        relay=Thread(target=run,daemon=True)
        relay.start()
        try:
            yield listener.getsockname()[1],state
        finally:
            finish.set()
            relay.join(12)
            assert not relay.is_alive()


def surroundings(state):
    x,y,z=map(floor,state.pos)
    kinds={}
    for name,(base,default,fields) in _registries()[0].items():
        if name.endswith('_log'):
            for id_ in (base,default,base+1,base+2):
                kinds[id_]=name[10:]
    logs=[]
    for a in range(x-5,x+6):
        for c in range(z-5,z+6):
            if (a//16,c//16) not in state.chunks:
                continue
            for b in range(y-1,y+5):
                kind=kinds.get(state.state((a,b,c)))
                if kind:
                    logs.append((round(hypot(a+.5-state.pos[0],c+.5-state.pos[2]),2),a,b,c,kind))
    return sorted(logs)


def store_work(ui,s):
    # A naturally generated tree, chosen after inspecting a fresh seed.
    x,y,z=s.pos
    y=floor(y)
    logs=surroundings(s)
    first=next((r for r in logs if 1<=r[0]<=3.6 and r[2]==y and
                all(any(q[1]==r[1] and q[3]==r[3] and q[2]==y+h and q[4]==r[4]
                        for q in logs) for h in (1,2))),None)
    assert first,logs[:3]
    _,a,_,c,name=first
    if first[0]>1.65:
        ui.aim(s,-degrees(atan2(a+.5-x,c+.5-z)),0.)
        sleep(.35)
        ui.hold('w',min(.68,(first[0]-.85)/4.0))
        sleep(.45)
        print('approach',first,s.pos,s.angles,flush=True)
    targets=[(a,y+offset,c) for offset in (1,0,2)]
    for i,target in enumerate(targets):
        sx,sy,sz=s.pos
        azimuth=-degrees(atan2(a+.5-sx,c+.5-sz))
        pitch=degrees(atan2(sy+1.62-target[1]-.5,hypot(a+.5-sx,c+.5-sz)))
        print('aim',target,s.pos,azimuth,pitch,flush=True)
        ui.aim(s,azimuth,pitch)
        sleep(.3)
        ui.aim(s,azimuth,pitch)
        ui.capture('wood'+str(i))
        print('aimed',s.angles,flush=True)
        assert s.state(target)
        at=len(s.actions)
        ui.input('mousedown',1)
        try:
            s.wait(lambda:any(k==3 and pos==target for k,pos in s.actions[at:]),'break log',8)
        finally:
            ui.input('mouseup',1)
            print('actions',s.actions[at:at+8],s.pos,s.angles,flush=True)
        s.wait(lambda:s.state(target)==0,'log removal')
        s.wait(lambda:(target,0) in s.confirmed,'air before log acknowledgment')
        sleep(.35)
        print('got wood',target,s.actions[at:],s.updates,flush=True)
    sleep(1.)
    # Item motion can carry a log past the stationary player's pickup box.
    # Walk over the felled trunk and back before using it as a table site.
    def collected():
        return sum(n for _,n in s.pickups)
    print('trunk pickups in place',collected(),s.bar,flush=True)
    if collected()<len(targets):
        sx,_,sz=s.pos
        ui.aim(s,-degrees(atan2(a+.5-sx,c+.5-sz)),20.)
        duration=min(.5,max(.18,hypot(a+.5-sx,c+.5-sz)/4.0))
        ui.hold('w',duration)
        sleep(.45)
        ui.hold('s',duration)
        sleep(.45)
    s.wait(lambda:collected()>=len(targets),'all trunk pickups',4)
    print('trunk pickups before crafting',collected(),s.bar,flush=True)
    ui.press('e',.45)
    ui.capture('raw')
    # 800 x 480 display with GUI scale 2. Pick up the stack, put one log
    # in the top left cell and set the others down before taking the result.
    ui.point(256,372)
    ui.point(436,128,3)
    ui.point(256,372)
    ui.capture('planks')
    ui.point(548,144)
    for xx,yy in [(436,128),(472,128),(436,164),(472,164)]:
        ui.point(xx,yy,3)
    ui.capture('table')
    ui.point(548,144)
    ui.point(292,372)
    ui.capture('crafted')
    ui.press('e')
    print('clicks',s.clicks,flush=True)
    return {'trunk':targets,'wood':name,'clicks':s.clicks}


def tool_course(ui,s,old):
    assert tuple(s.pos)==tuple(old['last'])
    assert all(s.state(tuple(p))==0 for p in old['trunk'])
    x,y,z=old['trunk'][1]
    # Use the spare logs to make planks. Craft four sticks and
    # retain the rest in the first hotbar position.
    ui.press('e',.5)
    ui.capture('returned')
    for point in [(256,372),(436,128)]+[(548,144)]*(len(old['trunk'])-1)+[(256,372)]:
        ui.point(*point)
    ui.capture('eight')
    for point in [(256,372),(436,128,3),(436,164,3),(256,372),(548,144),(328,372)]:
        ui.point(*point)
    ui.capture('sticks')
    ui.press('e',.45)
    ui.press('2',.32)
    ax,ay,az=s.pos
    yaw=-degrees(atan2(x+.5-ax,z+.5-az))
    pitch=degrees(atan2(ay+1.62-y,hypot(x+.5-ax,z+.5-az)))
    ui.aim(s,yaw,pitch)
    ui.capture('ground')
    ui.hold(3,.1)
    pos=(x,y,z)
    s.wait(lambda:s.state(pos)==_state('minecraft:crafting_table'),'place table',5)
    ui.capture('placed')
    ui.hold(3,.1)
    s.wait(lambda:s.active,'open table')
    ui.capture('bench')
    for point in [(256,372),(300,124,3),(336,124,3),(372,124,3),(256,372),
                  (328,372),(336,160,3),(336,196,3),(328,372)]:
        ui.point(*point)
    ui.capture('pick')
    ui.point(488,160)
    ui.point(364,372)
    ui.capture('made')
    ui.press('e',.5)
    ui.press('4',.38)
    ui.capture('held')
    bx,by,bz=map(floor,s.pos)
    terrain=[s.state((bx,by-j,bz)) for j in range(1,21)]
    print('down',terrain,flush=True)
    return dict(table=pos,workstation=s.menus,below=terrain,clicks=s.clicks)



def aim_at(ui,state,xyz,top=False):
    x,y,z=xyz
    u,v,w=state.pos
    yaw=-degrees(atan2(x+.5-u,z+.5-w))
    pitch=degrees(atan2(v+1.62-y-(1 if top else .5),hypot(x+.5-u,z+.5-w)))
    ui.aim(state,yaw,pitch)


def break_at(ui,s,cell,below=False,*,landing=None):
    old=s.state(cell)
    assert old,cell
    if below:
        ui.aim(s,s.angles[0],90)
    else:
        aim_at(ui,s,cell)
    start=len(s.actions)
    ui.input('mousedown',1)
    try:
        s.wait(lambda:any(k==3 and pos==cell for k,pos in s.actions[start:]),('finish',cell,s.actions[-3:]),8)
    finally:
        ui.input('mouseup',1)
    s.wait(lambda:s.state(cell)==0,('change',cell),5)
    if below:
        y=cell[1] if landing is None else landing
        s.wait(lambda:abs(s.pos[1]-y)<.01,('land',cell,y))
    sleep(.52)
    print('mined',cell,old,s.pos,s.bar,flush=True)


def digging(ui,s,table):
    # This course is deliberately specific to the natural seed-5 terrain.
    # Keep the bench, stop above the copper, then mine the shaft walls.
    ui.press('2',.3)
    break_at(ui,s,table)
    sleep(.5)
    ui.capture('carried')
    x,y,z=map(floor,s.pos)
    stone=_state('minecraft:stone')
    loose={_state('minecraft:dirt'),_state('minecraft:grass_block')}
    for depth in range(1,11):
        at=(x,y-depth,z)
        value=s.state(at)
        assert value==stone or value in loose,('Unexpected geology',at,value)
        ui.press('4' if value==stone else '3',.23)
        break_at(ui,s,at,True)
    ui.capture('landing')
    x,y,z=map(floor,s.pos)
    walls=[]
    for dx,dz in [(-1,0),(0,-1),(0,1),(1,0)]:
        foot=(x+dx,y,z+dz)
        head=(x+dx,y+1,z+dz)
        if s.state(head)==s.state(foot)==stone:
            walls.append((foot,head))
    assert len(walls)>=2,('Insufficient nearby stone',walls)
    print('shaft',walls,flush=True)
    ui.press('4',.35)
    for foot,head in walls[:2]:
        break_at(ui,s,head)
        break_at(ui,s,foot)
    sleep(.6)
    ui.press('e',.5)
    ui.capture('stone')
    ui.press('e',.5)
    # The final slot updates are checked again in the cold player file.
    amount,slot=max((n,i) for i,(item,n) in s.bar.items() if item=='cobblestone')
    assert 8<=amount<=10,(s.bar,walls)
    pos=walls[0][0]
    ui.press('2',.4)
    aim_at(ui,s,(pos[0],pos[1]-1,pos[2]),True)
    ui.hold(3,.1)
    s.wait(lambda:s.state(pos)==_state('minecraft:crafting_table'),'set table in mine',5)
    ui.hold(3,.1)
    s.wait(lambda:s.active,'open table in mine')
    ui.capture('underground')
    ui.point(256+36*slot,372)
    for row in range(3):
        for column in range(3):
            if row==column==1:
                continue
            ui.point(300+36*column,124+36*row,3)
    if amount>8:
        ui.point(256+36*slot,372)
    ui.capture('furnace')
    ui.point(488,160)
    ui.point(292,372)
    ui.capture('crafted_furnace')
    ui.press('e',.5)
    return {'dug':14,'bench':pos,'stone_collected':amount,'stone_slot':slot,'second_wall':walls[1][0]}


def refine(ui,s,record):
    # Seed 5 has a copper vein directly below the landing. Use a stone
    # pickaxe, put one ore in the furnace and wait for the server result.
    pos=tuple(record['bench'])
    spare=tuple(record['second_wall'])
    u,v,w=map(floor,s.pos)
    # A predicted menu transfer is not guaranteed to send a hotbar update.
    slot=record['stone_slot']
    ui.press('4',.36)
    candidates=[]
    for dx,dz in [(-1,0),(0,-1),(0,1),(1,0)]:
        at=(u+dx,v,w+dz)
        if at in (pos,spare):
            continue
        if s.state(at)==s.state((at[0],v+1,at[2]))==_state('minecraft:stone'):
            candidates.append(at)
    assert candidates
    x,y,z=candidates[0]
    for target in [(x,y+1,z),(x,y,z)]:
        break_at(ui,s,target)
    sleep(.5)
    stones=s.bar[slot]
    assert stones[0]=='cobblestone' and stones[1]>=3,(s.bar,record)
    aim_at(ui,s,pos)
    ui.hold(3,.1)
    s.wait(lambda:s.active and s.menus[-1]==13,'workbench for stone tools')
    ui.capture('stone_tools')
    ui.point(256+36*slot,372)
    for x in (300,336,372):
        ui.point(x,124,3)
    if stones[1]>3:
        ui.point(256+36*slot,372)
    ui.point(328,372)
    ui.point(336,160,3)
    ui.point(336,196,3)
    ui.capture('pick_stone')
    ui.point(488,160)
    ui.point(328,372)
    ui.press('e',.55)
    ui.press('2',.38)
    aim_at(ui,s,(spare[0],spare[1]-1,spare[2]),True)
    ui.hold(3,.1)
    s.wait(lambda:s.state(spare)!=0,'place furnace',5)
    ui.capture('installed')
    ui.press('3',.36)
    assert s.state((u,v-1,w))==_state('minecraft:copper_ore')
    break_at(ui,s,(u,v-1,w),True)
    s.wait(lambda:any(item=='raw_copper' for item,_ in s.bar.copy().values()),'raw copper',5)
    ore=next(i for i,(item,_) in s.bar.copy().items() if item=='raw_copper')
    amount=s.bar[ore][1]
    assert 2<=amount<=5
    aim_at(ui,s,spare)
    ui.capture('copper')
    ui.hold(3,.1)
    s.wait(lambda:s.active and s.menus[-1]==15,'open furnace',5)
    ui.capture('cold')
    for i,target in [(ore,124),(0,196)]:
        ui.point(256+36*i,372)
        ui.point(352,target,3)
        ui.point(256+36*i,372)
    ui.capture('lit')
    s.wait(lambda:s.cooked,'first copper ingot',19)
    ui.capture('output')
    ui.point(472,160,1,True)
    ui.capture('metal')
    ui.press('e',.46)
    return dict(ore=amount,furnace=spare,output=s.cooked,extra_stone=stones[1])


def iron_course(ui,s,record):
    # Stow the copper and old tools. Keep two open slots for the furnace
    # and workbench, then take a second batch of sticks into the shaft.
    ui.press('e',.5)
    for column,index in enumerate((1,3,4)):
        ui.point(256+36*index,372)
        ui.point(256+36*column,258)
    ui.capture('packed')
    ui.press('e',.45)
    ui.press('3',.35)
    break_at(ui,s,tuple(record['furnace']))
    s.wait(lambda:s.bar.get(1)==('furnace',1),'recover furnace')
    ui.press('4',.35)
    break_at(ui,s,tuple(record['bench']))
    s.wait(lambda:s.bar.get(3)==('crafting_table',1),'recover workbench')
    ui.press('e',.46)
    ui.point(364,372)
    ui.point(400,372)
    for point in [(256,372),(436,128,3),(436,164,3),(548,144),(364,372)]:
        ui.point(*point)
    ui.capture('more_sticks')
    ui.press('e',.4)
    ui.press('3',.35)
    x,y,z=map(floor,s.pos)
    assert (x,y,z)==(-2,54,0)
    # The next vein supplies the first coal. Mine within ordinary reach
    # from the foot of the shaft, then collect it and return to the shaft.
    for dz in range(1,5):
        for dy in [1,0]:
            at=(x,y+dy,z-dz)
            if s.state(at):
                break_at(ui,s,at)
    ui.aim(s,180.,0.)
    ui.hold('w',1.18)
    sleep(.35)
    print('coal',s.pos,s.bar,flush=True)
    s.wait(lambda:any(v==('coal',1) for v in s.bar.copy().values()),'coal for iron',6)
    coal_slot=next(i for i,v in s.bar.copy().items() if v==('coal',1))
    ui.capture('coal')
    ui.press('e',.45)
    # Make room for the raw iron. Drops can enter several hotbar positions.
    for i in (5,8):
        if coal_slot!=i:
            ui.point(256+36*i,372,1,True)
    ui.capture('room')
    ui.press('e',.45)
    ui.hold('s',1.25)
    sleep(.4)
    assert tuple(map(floor,s.pos))==(x,y,z),s.pos
    iron=_state('minecraft:iron_ore')
    for j in range(y-1,40,-1):
        at=(x,j,z)
        expected=iron if j<43 else _state('minecraft:copper_ore' if j==53 else 'minecraft:stone')
        assert s.state(at)==expected,('shaft',at,s.state(at),expected)
        if j==42:
            ui.capture('vein')
        break_at(ui,s,at,True)
    sides=[(-3,41,0),(-2,41,1)]
    for cell in sides:
        bx,by,bz=cell
        at=(bx,by+1,bz)
        assert s.state(at)==iron and s.state(cell)==_state('minecraft:stone')
        break_at(ui,s,at)
        break_at(ui,s,cell)
    s.wait(lambda:any(v==('raw_iron',4) for v in s.bar.copy().values()),'four raw iron')
    iron_slot=next(i for i,pair in s.bar.copy().items() if pair==('raw_iron',4))
    ui.press('e',.45)
    ui.capture('four_iron')
    ui.press('e',.45)
    table,kiln=sides
    for key,pos in [('5',table),('2',kiln)]:
        ui.press(key,.3)
        aim_at(ui,s,(pos[0],pos[1]-1,pos[2]),True)
        ui.hold(3,.1)
        s.wait(lambda:s.state(pos)!=0,('install',pos),4)
    aim_at(ui,s,kiln)
    ui.hold(3,.1)
    s.wait(lambda:s.active and s.menus[-1]==15,'iron furnace')
    ui.point(256+36*iron_slot,372,1,True)
    ui.point(256+36*coal_slot,372,1,True)
    ui.capture('refining')
    s.wait(lambda:s.cooked==['iron_ingot',4],'four iron ingots',52)
    ui.capture('iron')
    ui.point(472,160)
    ui.point(292,372)
    ui.press('e',.5)
    aim_at(ui,s,table)
    ui.hold(3,.1)
    s.wait(lambda:s.active and s.menus[-1]==13,'iron workbench')
    for point in [(292,372),(300,124,3),(336,124,3),(372,124,3),(292,372),
                  (364,372),(336,160,3),(336,196,3),(364,372)]:
        ui.point(*point)
    ui.capture('iron_pick')
    ui.point(488,160)
    ui.point(400,372)
    ui.press('e',.46)
    ui.press('5',.4)
    ui.capture('iron_held')
    return dict(iron=s.cooked[1],iron_table=table,iron_kiln=kiln)


def diamond_course(ui,s,record):
    """Continue from the iron save. This vein and the open cavern are specific to seed 5."""
    x,y,z=map(floor,s.pos)
    assert (x,y,z)==(-2,41,0) and s.health and s.health[-1][0]==20
    # Leave the furnace at the old landing. Take the bench and the last
    # two sticks. Make room for three kinds of stone, deepslate and ore.
    ui.press('e',.5)
    for index in (0,1,5,6):
        ui.point(256+36*index,372,1,True)
    ui.capture('packed')
    ui.press('e',.45)
    ui.press('1',.32)
    break_at(ui,s,tuple(record['iron_table']))
    s.wait(lambda:s.bar.get(0)==('crafting_table',1),'collect table')
    ui.press('3',.32)
    stone={_state('minecraft:'+kind) for kind in ('stone','andesite','diorite')}
    slate=_state('minecraft:deepslate')
    ore=_state('minecraft:deepslate_diamond_ore')
    for h in range(y-1,13,-1):
        at=(x,h,z)
        assert s.state(at) in stone,('shaft',at,s.state(at))
        break_at(ui,s,at,True)
    # At full health the landing leaves a small margin. Record the actual
    # health packets, including any natural regeneration afterwards.
    assert s.health[-1][0]>=19 and s.state((x,13,z)) in stone
    assert not any(s.state((x,h,z)) for h in range(-3,13))
    assert s.state((x,-4,z))==slate
    ui.capture('edge')
    before=len(s.health)
    break_at(ui,s,(x,13,z),True,landing=-3)
    s.wait(lambda:len(s.health)>before,'fall result',2)
    print('landed',s.pos,s.health[before:],flush=True)
    ui.capture('cave')
    for h in range(-4,-16,-1):
        at=(x,h,z)
        assert s.state(at)==slate,(at,s.state(at))
        break_at(ui,s,at,True)
    # Break both blocks of each section within normal reach, then walk
    # against the next wall before aiming for the following section.
    for dz in range(1,12):
        for h in (-14,-15):
            at=(x,h,z-dz)
            assert s.state(at)==slate,(at,s.state(at))
            break_at(ui,s,at)
        if dz in (3,6,9,11):
            ui.aim(s,180.,0.)
            ui.hold('w',1.)
            assert tuple(map(floor,s.pos))==(x,-15,z-dz),s.pos
    assert s.health[-1][0]>0
    for dx in (-3,-4):
        for dz in (-11,-10):
            at=(dx,-14,dz)
            assert s.state(at)==slate and s.state((dx,-15,dz))==ore
            break_at(ui,s,at)
    ui.press('5',.4)
    aim_at(ui,s,(-3,-15,-11))
    ui.capture('diamonds')
    for dx in (-3,-4):
        for dz in (-11,-10):
            break_at(ui,s,(dx,-15,dz))
    ui.aim(s,90.,0.)
    ui.hold('w',.8)
    s.wait(lambda:('diamond',4) in s.bar.copy().values(),'collect diamonds',5)
    slot,amount=next((i,value[1]) for i,value in s.bar.copy().items() if value==('diamond',4))
    assert slot not in (0,2,3,4)
    ui.press('e',.45)
    ui.capture('four_diamonds')
    ui.press('e',.45)
    assert tuple(map(floor,s.pos))==(-4,-15,-11),s.pos
    table=(-2,-15,-11)
    ui.press('1',.35)
    aim_at(ui,s,(-2,-16,-11),True)
    ui.hold(3,.1)
    s.wait(lambda:s.state(table)==_state('minecraft:crafting_table'),'install table')
    aim_at(ui,s,table)
    ui.hold(3,.1)
    s.wait(lambda:s.active and s.menus[-1]==13,'open table by diamonds')
    p=256+36*slot
    for point in [(p,372),(300,124,3),(336,124,3),(372,124,3),(p,372),
                  (364,372),(336,160,3),(336,196,3)]:
        ui.point(*point)
    ui.capture('diamond_pick')
    ui.point(488,160)
    ui.point(256,372)
    ui.press('e',.46)
    ui.press('1',.32)
    ui.capture('diamond_held')
    return dict(diamonds=amount,diamond_table=table,health=s.health)


def exercise(ui,s,round_id,wood,previous=None,mine=False,smelt=False):
    s.wait(lambda:s.loaded.is_set() and s.pos and len(s.chunks)>8,'Stock client did not reach Play',170)
    sleep(3)
    ui.capture('start')
    print('arrived',s.pos,'world spawn',s.spawn,s.angles,len(s.chunks),s.updates,flush=True)
    assert s.pos and s.angles
    before=list(s.pos)
    found=surroundings(s)
    print('near logs',found[:15],flush=True)
    course={'world_spawn':s.spawn,'spawn':before,'view':list(s.angles),'logs':found,'observed':len(s.chunks)}
    if round_id==4:
        assert tuple(s.pos)==tuple(previous['last'])
        course.update(diamond_course(ui,s,previous))
        course.update(workstation=s.menus,clicks=s.clicks)
    elif round_id==3:
        assert tuple(s.pos)==tuple(previous['last'])
        course.update(iron_course(ui,s,previous))
        course.update(workstation=s.menus,clicks=s.clicks)
    elif previous is not None:
        course.update(tool_course(ui,s,previous))
        if mine:
            course.update(digging(ui,s,course['table']))
            if smelt:
                course.update(refine(ui,s,course))
    elif wood and round_id==1:
        course.update(store_work(ui,s))
    elif round_id==1:
        x,y,z=map(floor,before)
        target=(x,y-1,z)
        initial=s.state(target)
        print('floor',target,initial,flush=True)
        ui.aim(s,s.angles[0],90)
        ui.capture('target')
        ui.input('mousedown',1)
        try:
            s.wait(lambda:any(k==3 and cell==target for k,cell in s.actions),'complete mining',6)
        finally:
            ui.input('mouseup',1)
        sleep(1)
        ui.capture('excavated')
        assert (target,0) in s.confirmed,('floor state at acknowledgment',s.confirmed)
        print('dig',s.actions,s.pos,s.state(target),s.updates,flush=True)
        course.update(target=target,initial=initial,after=s.state(target))
    ui.press('e',.45)
    ui.capture('inventory')
    ui.press('e')
    if s.error:
        raise s.error
    assert s.eid is not None and s.permission==0
    assert s.teleports==1,('Unexpected position correction',s.teleports)
    course.update(pickup_counts=[n for _,n in s.pickups])
    course.update(last=s.pos,actions=s.actions,confirmed=s.confirmed,teleports=s.teleports,updates=s.updates,operator=s.permission)
    return course


@contextmanager
def visits(args,base):
    if not args.host:
        @contextmanager
        def launch():
            opts=('--gamemode','survival','--difficulty','normal','--seed',str(args.seed))
            with desktop(args.exe,base,8,opts) as (addr,_):
                yield addr
        def saved():
            player,=(base/'world/players/data').glob('*.dat')
            return dat(player)
        yield launch,saved
        return
    ssh=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',args.host]
    with fixture(ssh,full=True) as work:
        @contextmanager
        def launch():
            with candidate(args.host,'vanilla',4,8,reuse=work,full=True,simulation=3,workers=4,worker_sky=True,
                           stage_regions=True,save_batch_frames=16,batch_light=True,smooth_unload=True,
                           arenas=8,flight_lead=2,share_terrain=3,terrain_lanes=8,guard=True,seed=args.seed,
                           normal_survival=True,executable=args.exe) as addr:
                yield addr
        def saved():
            path=base/'player.dat'
            command=f'cd {work[0]}/world/players/data && set -- *.dat && test "$#" = 1 && test -f "$1" && test ! -L "$1" && cat -- "$1"'
            path.write_bytes(subprocess.check_output([*ssh,command],timeout=20))
            return dat(path)
        yield launch,saved


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--exe',type=Path,required=True)
    p.add_argument('--seed',type=int,default=34)
    p.add_argument('--host',help='Use a disposable instance on the ARM64 test device')
    p.add_argument('--checkpoints',action='store_true',help='Keep desktop-only copies of intermediate saves')
    p.add_argument('--wood',action='store_true')
    p.add_argument('--tools',action='store_true')
    p.add_argument('--mine',action='store_true')
    p.add_argument('--smelt',action='store_true')
    p.add_argument('--iron',action='store_true')
    p.add_argument('--diamonds',action='store_true')
    p.add_argument('--visits',type=int,default=1,choices=(1,2,3,4))
    a=p.parse_args()
    if a.checkpoints and a.host:
        p.error('Intermediate saves are available only on the desktop')
    if a.diamonds!=(a.visits==4):
        p.error('Use --diamonds with --iron and --visits 4')
    if a.iron!=(a.visits>=3) or (a.iron and not a.smelt):
        p.error('Use --iron with --smelt and at least three visits')
    if a.smelt and not a.mine:
        p.error('Use --smelt with --mine')
    if a.mine and (not a.tools or a.seed!=5):
        p.error('Use --mine with --tools --seed 5')
    if a.tools and (not a.wood or a.visits<2):
        p.error('Use --tools with --wood and at least two visits')
    if a.host and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.@-]*',a.host):
        p.error('Invalid host')
    if not __debug__ or not -(1<<63)<=a.seed<1<<63:
        raise ValueError('Enable Python assertions and use a signed seed')
    os.umask(0o077)
    result=a.output.resolve()
    if not result.is_relative_to((ROOT/'build').resolve()):
        p.error('Use a fresh output path under build')
    result.mkdir(mode=0o700)
    client=ROOT/'.tools/client'
    cp=client_files(client)
    binary=digest(a.exe)
    records=[]
    print('local client and all libraries verified',flush=True)
    with TemporaryDirectory(dir=LOCAL,prefix='stock-exam-') as temp,visits(a,Path(temp)) as (launch,saved):
        for visit in range(1,a.visits+1):
            folder=result/str(visit)
            folder.mkdir()
            with launch() as addr:
                with instrument(addr) as (port,state),stock(client,cp,port,folder) as ui:
                    try:
                        previous=records[-1] if a.tools and visit>1 else None
                        obs=exercise(ui,state,visit,a.wood,previous,a.mine,a.smelt)
                    except Exception:
                        if ui.proc.poll() is None:
                            ui.capture('failure')
                        raise
            data=saved()
            if a.checkpoints and not a.host and visit<a.visits:
                shutil.copytree(Path(temp)/'world',folder/'checkpoint',symlinks=True)
            obs['saved']={k:data.get(k) for k in ('Pos','playerGameType','Health','SelectedItemSlot')}
            obs['bag']=items(data.get('Inventory',[]))
            print('save',obs['saved'],obs['bag'],flush=True)
            records.append(obs)
            (folder/'state.json').write_text(json.dumps(obs,indent=2))
        first=records[0]
        assert all(r['saved']['playerGameType']==0 for r in records)
        for earlier,later in zip(records,records[1:]):
            assert earlier['saved']['Pos']==later['spawn']
        if a.wood:
            assert first['bag']==[(0,'minecraft:'+first['wood'],len(first['trunk'])-1),(1,'minecraft:crafting_table',1)]
            assert len(first['clicks'])==10
        else:
            assert first['initial'] and first['after']==0 and first['bag']
        if a.smelt:
            last=records[1]
            assert last['workstation']==[13,13,13,15] and last['dug']==14
            assert last['output']==['copper_ingot',1]
            ids={item:n for _,item,n in last['bag']}
            assert ids['minecraft:copper_ingot']==ids['minecraft:stone_pickaxe']==1
            assert ids['minecraft:raw_copper']==last['ore']-1 and ids['minecraft:oak_planks']==2
        elif a.mine:
            last=records[1]
            assert last['workstation']==[13,13] and last['dug']==14
            assert (1,'minecraft:furnace',1) in last['bag'] and (3,'minecraft:wooden_pickaxe',1) in last['bag']
            assert sum(n for _,item,n in last['bag'] if item=='minecraft:cobblestone')==last['stone_collected']-8
        elif a.tools:
            last=records[1]
            assert last['workstation']==[13]
            assert last['bag']==[(0,'minecraft:oak_planks',3),(2,'minecraft:stick',2),(3,'minecraft:wooden_pickaxe',1)]
        elif len(records)==2:
            assert records[1]['bag']==first['bag'] and records[1]['saved']['Pos']==first['saved']['Pos']
        if a.iron:
            iron=records[2]
            assert iron['workstation']==[15,13]
            ids={item:n for _,item,n in iron['bag']}
            assert ids['minecraft:iron_ingot']==ids['minecraft:iron_pickaxe']==1
            assert ids['minecraft:copper_ingot']==ids['minecraft:stone_pickaxe']==1
            assert iron['saved']['SelectedItemSlot']==4
        if a.diamonds:
            last=records[3]
            assert last['workstation']==[13] and last['saved']['Health']>0
            ids={item:n for _,item,n in last['bag']}
            assert ids['minecraft:diamond']==ids['minecraft:diamond_pickaxe']==1
            assert ids['minecraft:iron_ingot']==ids['minecraft:iron_pickaxe']==1
            assert 'minecraft:stick' not in ids
        assert digest(a.exe)==binary
        report=dict(binary=binary,seed=a.seed,version='26.4.1',renderer='llvmpipe',visits=records)
        (result/'report.json').write_text(json.dumps(report,indent=2))
        print('Verified',len(records),'cold starts, final health',records[-1]['saved']['Health'])


if __name__=='__main__':
    main()
