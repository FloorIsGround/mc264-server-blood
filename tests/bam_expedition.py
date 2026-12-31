#!/usr/bin/env python3
"""Continue the seed-5 Survival save in an isolated ARM64 instance. No operator profile."""
from argparse import ArgumentParser
from array import array
from collections import Counter
from contextlib import closing,contextmanager
from hashlib import md5
from io import BytesIO
from math import atan2,ceil,degrees,dist,floor,hypot
from pathlib import Path
from time import monotonic,sleep
from uuid import UUID
import json,os,re,struct,subprocess,tarfile,traceback

from bam_journey import Traveller
from bam_inventory import Player
from beichen_arrival import Arrival
from bam_save_bridge import dat,items
from bam_stock_survival import client_files,stock,instrument
from beichen import candidate,fixture
from beichen_dimension_columns import block_names
from protocol import block,read_var,unvar,var
from reference import ROOT,LOCAL,digest,_vanilla_run,BUNDLE,BUNDLE_DIGEST
from tempfile import TemporaryDirectory
from shutil import copytree
from terrain_report import palette

LAB=ROOT/'build/expedition-779'
BASE=ROOT/'build/overnight-779/stock-779/diamond1/4/checkpoint'
PLAYER='BamFresh'
UID=UUID(bytes=md5(('OfflinePlayer:'+PLAYER).encode(),usedforsecurity=False).digest(),version=3)
AIR={'air','cave_air','void_air'}
DIR=((0,-1,0),(0,1,0),(0,0,-1),(0,0,1),(-1,0,0),(1,0,0))
name=block_names()
def add(p,d):
    return tuple(a+b for a,b in zip(p,d))
def center(p):
    return add(p,(.5,.5,.5))
def decode(raw,count):
    r=BytesIO(raw[8:])
    for _ in range(read_var(r.read)):
        read_var(r.read)
        r.seek(8*read_var(r.read),1)
    data=BytesIO(r.read(read_var(r.read)))
    states=array('H')
    for _ in range(count):
        data.seek(4,1)
        states.extend(palette(data,False))
        bits=data.read(1)[0]
        if bits==0:
            read_var(data.read)
        else:
            if bits<=8:
                for _ in range(read_var(data.read)):
                    read_var(data.read)
            per=64//bits
            data.seek(8*((4096+per-1)//per),1)
    assert data.tell()==len(data.getbuffer())
    return states


class Hiker(Traveller):
    def __init__(self,addr,out):
        super().__init__(addr)
        self.name=PLAYER
        self.out=out
        self.dimension=''
        self.sent=Counter()
        self.tracked={}
        self.drops={}
        self.enraged=set()
        self.attacks=Counter()
        self.defeated=Counter()
        self.columns={}
        self.moves=0
        self.mined=Counter()
        self.missed=[]
        self.travelled=0
        self.start=monotonic()
        self.last_swing=0.
        self.credits=0
        self.dragon_hp={}
        self.yaw,self.pitch=0.,0.
        self.milestones=[]
        self.onfloor=True
        self.loading=False
        self.sock.settimeout(70)
        self.ready=Arrival()
        self.clock=[]

    def send(self,k,payload=b''):
        if self.state=='play':
            # Position acknowledgements are responses to the server.
            assert k in (0,1,11,12,13,14,18,19,28,31,32,38,41,43,44,54,66,67),k
            if k==12:assert payload==var(0)  # Request respawn after death or credits.
            self.sent[k]+=1
        return super().send(k,payload)

    def observe(self):
        k=super().observe()
        if self.loading and self.ready.pending is None and self.batch is None and self.center in self.loaded:
            self.send(44)
            self.loading=False
        return k

    def recv(self):
        # A dimension change must wait for its new terrain before reporting ready.
        k,b=Player.recv(self)
        if self.state!='play':
            return k,b
        if k==85:
            self.loading=True
            self.respawns+=1
        if self.loading:self.ready.packet(k,b)
        if k==40 and b[:1]==bytes([4]):
            assert self.dimension=='minecraft:the_end' and b==bytes((4,0,0,0,0))
            self.credits+=1
            print('credits',self.credits,flush=True)
            self.send(12,var(0))
        if k==116:
            self.clock.append((monotonic(),struct.unpack_from('>q',b)[0]))
        if k in (51,85):
            src=BytesIO(b)
            num=lambda:read_var(src.read)
            if k==51:
                src.read(5)
                for _ in range(num()):src.read(num())
                for _ in range(3):num()
                src.read(3)
            num()
            world=src.read(num()).decode()
            self.gamemode=num()
            assert self.gamemode==0 and not self.op,(world,self.gamemode)
            if world!=self.dimension:
                self.clock.clear()
                self.loaded.clear()
                self.columns.clear()
                self.blocks.clear()
                self.actors.clear()
                self.tracked.clear()
                self.drops.clear()
                self.reissue.clear()
                self.center=None
                self.dimension=world
                print('dimension',world,flush=True)
        elif k in (47,39):
            x,z=struct.unpack_from('>ii',b)
            self.columns.pop((x,z) if k==47 else (z,x),None)
        elif k==1:
            src=BytesIO(b)
            eid=read_var(src.read)
            src.read(16)
            who=self.types[read_var(src.read)]
            p=struct.unpack('>ddd',src.read(24))
            self.tracked[eid]=[who,p]
        elif k==79:
            src=BytesIO(b)
            for _ in range(read_var(src.read)):
                eid=read_var(src.read)
                self.tracked.pop(eid,None)
                self.drops.pop(eid,None)
                self.enraged.discard(eid)
        elif k==35 and b[-1]==3:
            eid=struct.unpack_from('>i',b)[0]
            if eid in self.tracked and eid in self.attacks:
                self.defeated[self.tracked[eid][0]]+=1
        elif k==102:
            src=BytesIO(b)
            eid=read_var(src.read)
            if eid in self.tracked and self.tracked[eid][0]=='ender_dragon':
                idx=b.find(bytes([9,3]),src.tell())
                if idx>=0 and idx+6<len(b):
                    hp=struct.unpack_from('>f',b,idx+2)[0]
                    if self.dragon_hp.get(eid)!=hp:
                        print('dragon hp',eid,hp,flush=True)
                        self.dragon_hp[eid]=hp
            if eid in self.tracked and self.tracked[eid][0]=='enderman':
                if bytes((17,8,1)) in b[src.tell():]:self.enraged.add(eid)
                if bytes((17,8,0)) in b[src.tell():]:self.enraged.discard(eid)
            if eid in self.tracked and self.tracked[eid][0]=='item':
                while (idx:=src.read(1)) and idx!=b'\xff':
                    typ=read_var(src.read)
                    if idx==b'\x08' and typ==7:
                        count=read_var(src.read)
                        if count:self.drops[eid]=(self.names[read_var(src.read)],count)
                        break
                    if typ in (0,8):src.read(1)
                    elif typ in (1,20):read_var(src.read)
                    else:break
        elif k in (36,55,56,129):
            eid,tail=unvar(b)
            if eid in self.tracked:
                buf=BytesIO(tail)
                p=self.tracked[eid][1]
                if k in (55,56):
                    steps=read_var(buf.read)>>1
                    if steps:buf.read(1)
                    for _ in range(steps or 1):
                        if steps:read_var(buf.read)
                        p=add(p,tuple(v/4096 for v in struct.unpack('>hhh',buf.read(6))))
                elif k==36 and read_var(buf.read)==1:
                    for _ in range(read_var(buf.read)):
                        p=struct.unpack('>ddd',buf.read(24))
                        read_var(buf.read)
                else:
                    p=struct.unpack('>ddd',buf.read(24))
                self.tracked[eid][1]=p
        elif k==74:
            _,tail=unvar(b)
            self.yaw,self.pitch=struct.unpack_from('>ff',tail,48)
            print('server position',struct.unpack_from('>ddd',tail),flush=True)
        elif k in (26,70):
            if k==70 or unvar(b)[0]==self.eid:print("hit",k,b[:100],self.here(),flush=True)
        elif k==107 and self.health[0]<10:
            print('health',self.health,flush=True)
        return k,b

    def report(self,stage):
        mobs=sorted((round(dist(p,self.pos),1),i,n,tuple(round(a,1) for a in p)) for i,(n,p) in self.tracked.items() if dist(p,self.pos)<40)
        info=dict(stage=stage,time=round(monotonic()-self.start,2),world=self.dimension,pos=self.pos,health=self.health,xp=self.xp,
                  bag=self.sparse(),credits=self.credits,mobs=mobs[:25],defeated=dict(self.defeated),sent=dict(self.sent),mined=dict(self.mined),retries=list(self.missed),moves=self.moves,distance=self.travelled,deaths=self.killed)
        if len(self.clock)>1:
            (t0,a),(t1,b)=self.clock[0],self.clock[-1]
            if t1>t0:info['ticks']=[a,b,round(t1-t0,3),round((b-a)/(t1-t0),3)]
        info['dragon_hp']=dict(self.dragon_hp)
        info['sightings']=dict(Counter(n for n,p in self.tracked.values()))
        info['drops']=[(eid,self.drops.get(eid),pos) for _,eid,n,pos in self.near({'item'},8)]
        self.milestones.append(info)
        (self.out/'route.json').write_text(json.dumps(self.milestones,indent=2))
        print(stage,self.pos,self.health,'held',self.held,'mined',dict(self.mined),'near',mobs[:3],flush=True)

    def at(self,p):
        if p in self.blocks:return name(self.blocks[p])
        x,y,z=p
        cp=x//16,z//16
        ov=self.dimension=='minecraft:overworld'
        height=384 if ov else 256
        iy=y+64 if ov else y
        if not 0<=iy<height:return 'boundary'
        if cp not in self.columns:
            if cp not in self.loaded:return '?'
            self.columns[cp]=decode(self.loaded[cp],height//16)
        return name(self.columns[cp][iy*256+(z%16)*16+x%16])

    def near(self,kinds,radius=12):
        return sorted((dist(p,self.pos),i,n,p) for i,(n,p) in self.tracked.items() if n in kinds and dist(p,self.pos)<radius)
    def here(self):
        return tuple(map(floor,self.pos))
    def eye(self):
        return add(self.pos,(0,1.27 if getattr(self,"crouched",False) else 1.62,0))
    def look(self,p):
        x,y,z=(b-a for a,b in zip(self.eye(),p))
        self.yaw,self.pitch=-degrees(atan2(x,z)),-degrees(atan2(y,hypot(x,z)))
        self.send(32,struct.pack('>ffB',self.yaw,self.pitch,self.onfloor))
    def move(self,p,ground=True):
        assert not self.killed and not self.op and self.gamemode==0
        dx,dy,dz=(b-a for a,b in zip(self.pos,p))
        assert hypot(dx,dz)<=.29 and -3.93<=dy<=.43,(self.pos,p)
        self.travelled+=dist(p,self.pos)
        self.pos=p
        self.onfloor=ground
        self.moves+=1
        self.send(31,struct.pack('>dddffB',*p,self.yaw,self.pitch,ground))
        self.send(13)
        sleep(.05)
    def go(self,x,z,step=.205):
        a,y,b=self.pos
        count=max(1,ceil(hypot(x-a,z-b)/step))
        self.yaw=-degrees(atan2(x-a,z-b))
        n=len(self.teleports)
        for i in range(1,count+1):
            px,pz=a+(x-a)*i/count,b+(z-b)*i/count
            self.move((px,y,pz))
            if i%5==0 or i==count:
                self.fence()
                assert len(self.teleports)==n,('corrected',self.pos,(px,y,pz))
    def fall(self,level):
        x,y,z=self.pos
        v=0.
        assert y-5<=level<y
        n=len(self.teleports)
        while y>level:
            v=(v-.08)*.98
            y=max(level,y+v)
            self.move((x,y,z),y==level)
        self.fence()
        assert len(self.teleports)==n

    def action(self,action,hit,face=1):
        self.seq+=1
        self.send(41,var(action)+block(*hit)+bytes([face])+var(self.seq))
        self.fence()
        if self.seq not in self.ack:self.wait(lambda:self.seq in self.ack,("action",action,hit))

    def equip(self,kind):
        row=self.windows[0]
        if row[36+self.held] and row[36+self.held][0]==kind:return
        idx=self.index(kind)
        if idx<36:
            self.inputs((idx,3,2))
            idx=39
        self.choose(idx-36)
        assert self.windows[0][36+self.held][0]==kind,self.sparse()
    def dig(self,p,tool='diamond_pickaxe',duration=None):
        what=self.at(p)
        if what in AIR:return
        assert not self.killed and not self.op and self.onfloor
        assert what not in {'?','bedrock','boundary','lava','water','end_portal_frame'},(p,what)
        assert dist(self.eye(),center(p))<4.95,(self.pos,p)
        if getattr(self,"conserve",False) and tool=="diamond_pickaxe" and what=="netherrack":
            if self.total("stone_pickaxe"):tool="stone_pickaxe"
            elif self.total("iron_pickaxe"):tool="iron_pickaxe"
        if tool:self.equip(tool)
        v=[a-b for a,b in zip(self.eye(),center(p))]
        axis=max(range(3),key=lambda i:abs(v[i]))
        face=(4,0,2)[axis]+int(v[axis]>0)
        self.look(add(center(p),tuple(x*.49 for x in DIR[face])))
        if duration is None:
            duration={'obsidian':9.55,'gravel':.96,'dirt':.81,'sand':.81,'crafting_table':3.81,
                      'end_stone':.61,'basalt':.25,'blackstone':.33,
                      'warped_stem':3.1,'warped_planks':3.1,'warped_nylium':.12,
                      'red_mushroom':.04,'brown_mushroom':.04,'netherrack':.16,'stone':.34,'deepslate':.60,'tuff':.31,'cobbled_deepslate':.76,
                      'cobblestone':.43,'diorite':.34,'andesite':.34,'granite':.34,'nether_bricks':.43,
                      'deepslate_diamond_ore':.91,'deepslate_redstone_ore':.91}.get(what,.9)
        t=monotonic()
        self.action(0,p,face)
        while self.at(p)==what and monotonic()-t<duration:
            sleep(min(.18,max(.0,duration-(monotonic()-t))))
            self.fence()
        if self.at(p)==what:
            self.action(3,p,face)
            try:
                self.wait(lambda:self.at(p)!=what,('break',p,what),max(1.,duration*2))
            except AssertionError:
                if what!='netherrack' or self.killed or self.at(p)!=what:raise
                self.missed.append([self.pos,p,what,self.age,self.seq])
                print('retry',self.missed[-1],flush=True)
                self.action(2,p,face)
                self.settle(.26)
                self.action(0,p,face)
                self.settle(.36)
                if self.at(p)==what:self.action(3,p,face)
                self.wait(lambda:self.at(p)!=what,('retry break',p),2)
        self.mined[what]+=1
        sleep(.15)
    def useon(self,p,face,cursor=None):
        assert not self.killed and not self.op
        delta=DIR[face]
        cursor=cursor or tuple(.5+.5*n for n in delta)
        hit=add(p,cursor)
        assert dist(self.eye(),hit)<4.6,(self.pos,p,face)
        self.look(hit)
        self.seq+=1
        self.send(66,var(0)+block(*p)+var(face)+struct.pack('>fffBB',*cursor,0,0)+var(self.seq))
        self.wait(lambda:self.seq in self.ack,'interaction')
        self.settle(.13)
    def put(self,p,kind,face=1):
        self.equip(kind)
        support=add(p,DIR[face^1])
        assert self.at(support) not in AIR|{'?','water','lava'},(support,self.at(support))
        self.useon(support,face)
        self.wait(lambda:self.at(p)==kind,('place',p,kind,self.at(p)),1.5)

def loot_state(save):
    path=save/'data/minecraft/random_sequences.dat'
    if not path.exists():return {}
    rows=dat(path)['data']['sequences']
    return {name:row['source'].hex() for name,row in rows.items()
            if name in ('minecraft:entities/blaze','minecraft:entities/enderman')}

def fight_state(save,out):
    state={}
    for path in save.rglob('ender_dragon_fight.dat'):
        state[str(path.relative_to(save))]=dat(path)['data']
    (out/'fight.json').write_text(json.dumps(state,indent=2,default=lambda b:b.hex()))

def player(save):
    p=dat(save/'players/data'/f'{UID}.dat')
    assert p['playerGameType']==0 and not p.get('abilities',{}).get('flying')
    return {k:p.get(k) for k in ('Pos','Health','foodLevel','XpLevel','XpTotal','Dimension','Inventory','SelectedItemSlot','seenCredits')}

@contextmanager
def trial(host,exe,source,out):
    assert not source.is_symlink() and not any(p.is_symlink() for p in source.rglob('*'))
    assert dat(source/'data/minecraft/world_gen_settings.dat')['data']['seed']==5
    first=player(source)
    ssh=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',host]
    with fixture(ssh,full=True) as work:
        folder=work[0]
        unpack=f'cd {folder} && test ! -e ops.json && mkdir world && cd world && tar xzf - --no-same-owner'
        with subprocess.Popen(['tar','-C',source,'-czf','-','.'],stdout=subprocess.PIPE) as writer:
            subprocess.run(ssh+[unpack],stdin=writer.stdout,check=True)
            assert writer.wait()==0
        (out/'before.json').write_text(json.dumps(dict(binary=digest(exe),source=source.parent.name,state=first),indent=2))
        with candidate(host,'vanilla',4,8,simulation=3,full=True,reuse=work,
                workers=4,worker_sky=True,share_terrain=3,stage_regions=True,
                save_batch_frames=16,terrain_lanes=8,flight_lead=2,batch_light=True,
                smooth_unload=True,arenas=8,guard=True,executable=exe,normal_survival=True,
                seed=5,tick_limit=54000) as addr:
            yield addr,first
        dest=out/'world'
        dest.mkdir()
        with subprocess.Popen(ssh+[f'cd {folder}/world && tar czf - .'],stdout=subprocess.PIPE) as reader:
            with tarfile.open(fileobj=reader.stdout,mode='r|gz') as archive:
                for item in archive:
                    assert item.isfile() or item.isdir()
                    archive.extract(item,dest,filter='data')
            assert reader.wait()==0
        (out/'draws.json').write_text(json.dumps([loot_state(source),loot_state(dest)],indent=2))
        fight_state(dest,out)
        last=player(dest)
        (out/'after.json').write_text(json.dumps(last,indent=2))
        print('saved',last['Dimension'],last['Pos'],last['Health'],items(last['Inventory']),flush=True)

@contextmanager
def compare(source,out):
    """Replay only on a disposable copy. Never use Java output on the TV route."""
    assert digest(BUNDLE)==BUNDLE_DIGEST
    eula=LOCAL/'eula.txt'
    assert 'eula=true' in eula.read_text().splitlines()
    assert not source.is_symlink() and not any(p.is_symlink() for p in source.rglob('*'))
    with TemporaryDirectory(dir=LOCAL,prefix='survival-replay-') as tmp:
        base=Path(tmp)
        (base/'eula.txt').symlink_to(eula)
        copytree(source,base/'seed5')
        first=player(source)
        (out/'before.json').write_text(json.dumps(dict(binary=BUNDLE_DIGEST,source=source.parent.name,state=first),indent=2))
        with _vanilla_run(base,5,8,None,None,3,2,normal_survival=True) as (addr,_):
            yield addr,first
        (out/'draws.json').write_text(json.dumps([loot_state(source),loot_state(base/'seed5')],indent=2))
        fight_state(base/'seed5',out)
        (out/'after.json').write_text(json.dumps(player(base/'seed5'),indent=2))

def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('start')
    parser.add_argument('dest')
    parser.add_argument('leg')
    parser.add_argument('--exe',type=Path,default=ROOT/'build/bam-arm64')
    parser.add_argument('--java',action='store_true')
    a=parser.parse_args()
    assert __debug__ and all(re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]*',s) for s in [a.host,a.start,a.dest,a.leg])
    os.umask(0o077)
    out=LAB/a.dest
    out.mkdir()
    source=BASE if a.start=='diamond' else LAB/a.start/'world'
    error=None
    with (compare(source,out) if a.java else trial(a.host,a.exe,source,out)) as (addr,first):
        try:
            assert first['Health']>0, 'This checkpoint ended in death'
            if a.leg=='stock':
                client=ROOT/'.tools/client'
                with instrument(addr) as (port,s),stock(client,client_files(client),port,out) as ui:
                    s.wait(lambda:s.loaded.is_set() and s.pos and len(s.chunks)>6,'stock join',150)
                    sleep(3)
                    ui.capture('arrival')
                    ui.press('e',.65)
                    ui.capture('inventory')
                    ui.press('e')
                    assert s.permission==0 and not s.error and dist(s.pos,first['Pos'])<.2
                    (out/'stock.json').write_text(json.dumps(dict(pos=s.pos,health=s.health,bar=s.bar,
                        chunks=len(s.chunks),permission=s.permission,actions=s.actions),indent=2))
            else:
                import bam_expedition_legs as legs
                with closing(Hiker(addr,out)) as c:
                    try:
                        c.join()
                        assert c.dimension==first['Dimension'] and dist(c.pos,first['Pos'])<.1
                        c.report('join')
                        print('inventory',c.sparse(),flush=True)
                        legs.run(a.leg,c)
                        if a.leg!="client_frames":c.settle(.7)
                        c.report('finish')
                        assert not c.op and not c.killed
                    finally:
                        if c.pos:c.report('exit')
        except Exception as e:
            traceback.print_exc()
            error=e
    if error:raise error

if __name__=='__main__':
    main()
