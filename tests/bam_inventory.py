"""Inventory, grid and workstation observations from client packets on Java 26.4.1."""
from io import BytesIO
import struct

from bam_rule_behaviors import Lab
from protocol import block, read_var, var


class Player(Lab):
    def __init__(self, addr):
        super().__init__(addr)
        self.names = {i:key for key,i in self.items.items()}
        self.windows = {}
        self.revision = {}
        self.sync = {}
        self.props = {}
        self.cursor = None
        self.menu = 0
        self.held = 0
        self.health = None
        self.gamemode = None
        self.killed = 0
        self.book_add = self.book_remove = 0
        self.enchants = {}
        self.ack = set()
        self.xp = (0,0,0)

    def stack(self,buf):
        count = read_var(buf.read)
        if not count:
            return None
        item,added,removed = [read_var(buf.read) for _ in range(3)]
        assert 1<=count<=99 and not removed,(item,count,added,removed)
        damage = 0
        for _ in range(added):
            key = read_var(buf.read)
            if key==13:
                kinds=self.tables['minecraft:enchantment']
                entries={}
                for _ in range(read_var(buf.read)):
                    label=kinds[read_var(buf.read)]
                    entries[label]=read_var(buf.read)
                self.enchants[self.names[item]]=entries
                continue
            assert key in (1,2,3,12,19,21),('Unexpected component',self.names[item],key)
            value = read_var(buf.read)
            if key==3:
                damage=value
        return [self.names[item],count,damage]

    def recv(self):
        k,data = super().recv()
        if self.state!='play':
            return k,data
        src=BytesIO(data)
        if k==61:
            self.menu=read_var(src.read)
            self.screen=read_var(src.read)
            self.props={}
            self.windows.pop(self.menu,None)
        elif k==18:
            if read_var(src.read)==self.menu:
                self.menu=0
        elif k in (19,20,21):
            cid=read_var(src.read)
            if k==20:
                field,value=struct.unpack('>hh',src.read(4))
                if cid==self.menu:
                    self.props[field]=value
            else:
                self.revision[cid]=read_var(src.read)
                if k==19:
                    self.windows[cid]=[self.stack(src) for _ in range(read_var(src.read))]
                    self.cursor=self.stack(src)
                    self.sync[cid]=self.sync.get(cid,0)+1
                else:
                    slot,=struct.unpack('>h',src.read(2))
                    value=self.stack(src)
                    if cid in self.windows:
                        assert 0<=slot<len(self.windows[cid]),(cid,slot)
                        self.windows[cid][slot]=value
            assert not src.read(),('menu tail',k)
        elif k==99:
            self.cursor=self.stack(src)
            assert not src.read()
        elif k==111 and 0 in self.windows:
            i=read_var(src.read)
            slot=36+i if i<9 else (i if i<36 else 44-i if i<40 else 45)
            self.windows[0][slot]=self.stack(src)
        elif k==108:
            self.held=read_var(src.read)
        elif k==107:
            hp,=struct.unpack('>f',src.read(4))
            self.health=[round(hp,4),read_var(src.read),round(struct.unpack('>f',src.read(4))[0],4)]
        elif k==106:
            bar,=struct.unpack('>f',src.read(4))
            self.xp=(round(bar,5),read_var(src.read),read_var(src.read))
        elif k==70:
            self.killed+=1
        elif k==40 and data[0]==3:
            self.gamemode=int(struct.unpack('>f',data[1:])[0])
        elif k==76:
            self.book_add+=1
        elif k==77:
            self.book_remove+=1
        elif k==5:
            self.ack.add(read_var(src.read))
        return k,data

    def sparse(self):
        return dict(items=[[i,*stack] for i,stack in enumerate(self.windows[self.menu]) if stack],
                    cursor=self.cursor)

    def inputs(self,*clicks,force=True):
        """A stale last revision requests an authoritative view without client prediction."""
        cid=self.menu
        old=self.sync.get(cid,0)
        for n,step in enumerate(clicks):
            slot,button,mode=step if isinstance(step,tuple) else (step,0,0)
            assert slot==-999 or 0<=slot<len(self.windows[cid])
            revision=self.revision[cid]
            if force and n==len(clicks)-1:
                revision ^= 0x4000
            self.send(18,var(cid)+var(revision)+struct.pack('>hBB',slot,button,mode)+bytes(2))
        if force:
            self.wait(lambda:self.sync.get(cid,0)>old,('inventory ack',cid,clicks))
        self.settle(.1)

    def close_menu(self):
        if self.menu:
            # Preserve the last known common inventory slots until the next update.
            self.windows[0][9:45]=self.windows[self.menu][-36:]
        self.send(19,var(self.menu))
        self.menu=0
        self.settle(.2)

    def set_slot(self,slot,name,count=1,damage=0):
        assert 1<=slot<46 and count>=1
        value = var(damage)
        patch = var(1)+var(0)+var(3)+var(len(value))+value if damage else bytes(2)
        self.send(57,struct.pack('>h',slot)+var(count)+var(self.items[name])+patch)

    def choose(self,hotbar):
        assert 0<=hotbar<=8
        self.send(54,struct.pack('>h',hotbar))
        self.held=hotbar
        self.settle(.08)

    def use(self,hit,face=1,hand=0):
        self.seq+=1
        cursor=(.5,{0:0.,1:1.}.get(face,.5),.5)
        body=var(hand)+block(*hit)+var(face)+struct.pack('>fffBB',*cursor,0,0)+var(self.seq)
        self.send(66,body)
        self.wait(lambda:self.seq in self.ack,('use',hit,face))
        self.settle(.1)

    def open(self,hit):
        assert not self.menu
        self.use(hit)
        self.wait(lambda:self.menu and self.menu in self.windows,('open',hit))

    def action(self,action,hit,face=1):
        self.seq+=1
        self.send(41,var(action)+block(*hit)+bytes([face])+var(self.seq))
        self.wait(lambda:self.seq in self.ack,('break',action,hit))
