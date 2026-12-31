#!/usr/bin/env python3
"""Two non-operators interact with one barrel, including a stale click and a cold reopen."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from copy import deepcopy
import struct

from bam_inventory import Player
from bam_session import add_arguments,compare,worlds
from protocol import var
from reference import PROBE


STORE=(0,160,2)
ONE,TWO='StoreWriter','StoreReader'


class Customer(Player):
    def __init__(self,addr,name):
        super().__init__(addr)
        self.name=name
        self.sent=[]

    def recv(self):
        k,d=super().recv()
        if self.state=='play' and k in (18,19,21,99,111):
            self.sent.append(k)
        return k,d

    def bag(self):
        if self.menu:
            slots=self.windows[self.menu][27:]
        else:
            slots=self.windows[0][9:45]
        return deepcopy([[n,*v] for n,v in enumerate(slots,9) if v])

    def top(self):
        return deepcopy([[n,*v] for n,v in enumerate(self.windows[self.menu][:27]) if v])

    def queue(self,slot,button=0,mode=0):
        cid=self.menu
        old=self.sync.get(cid,0)
        self.send(18,var(cid)+var(self.revision[cid]^0x4000)+struct.pack('>hBB',slot,button,mode)+bytes(2))
        return old

    def wait_inventory(self,old):
        self.wait(lambda:self.sync.get(self.menu,0)>old,'authoritative inventory')

    def refresh(self):
        # Creative cloning has no effect in a Survival inventory.
        self.inputs((1,2,3))

    def force_close(self):
        if self.menu:
            self.close_menu()
        self.refresh()


def balance(a,b,top):
    total=Counter()
    for slots in (a.bag(),b.bag(),top):
        for _,name,count,_ in slots:
            total[name]+=count
    for c in (a,b):
        if c.cursor:
            total[c.cursor[0]]+=c.cursor[1]
    return dict(total)


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Player(addr)) as admin,closing(Customer(addr,ONE)) as a,closing(Customer(addr,TWO)) as b:
            admin.join(console,operator=True)
            admin.setup()
            for c,x in [(a,.5),(b,2.5)]:
                c.join()
                admin.issue(f'gamemode survival {c.name}')
                admin.issue(f'tp {c.name} {x} 160 0.5')
                c.phase(c.name,(0,0),(x,160.,.5))
                c.wait(lambda:c.gamemode==0,'survival')
                assert c.op==0
            for cmd in ['setblock 0 160 2 barrel[facing=north]',
                        'item replace block 0 160 2 container.0 with coal 11',
                        'item replace block 0 160 2 container.1 with stone 61',
                        'item replace block 0 160 2 container.2 with diamond 5',
                        'item replace block 0 160 2 container.3 with iron_ingot 9',
                        f'tp {PROBE} 6.5 160 6.5']:
                admin.issue(cmd)
            admin.settle(.45)
            for c in (a,b):
                c.open(STORE)
                assert len(c.windows[c.menu])==63

            def snap(key):
                for c in (a,b):
                    c.settle(.24)
                out[key]=[a.top(),b.top(),a.bag(),b.bag(),deepcopy(a.cursor),deepcopy(b.cursor)]
                out[key+' conserved']=balance(a,b,a.top())
                print(key,out[key],flush=True)
                if args.reference:
                    assert a.top()==b.top()
                    assert out[key+' conserved']==dict(coal=11,stone=61,diamond=5,iron_ingot=9)

            snap('opened')
            a.inputs((0,1,0))
            snap('split')
            a.inputs(54)
            b.inputs((0,0,1))
            snap('shift to inventory')
            b.inputs((62,0,1))
            snap('shift to storage')
            a.inputs((2,2,2))
            snap('hotbar swap')
            a.inputs((2,2,2))
            snap('swap back')
            # Both requests carry the previous state. Either connection can be
            # processed first. Only one may receive the stack.
            x=a.queue(2,mode=1)
            y=b.queue(2,mode=1)
            a.wait_inventory(x)
            b.wait_inventory(y)
            for c in (a,b):
                c.settle(.3)
            winnings=sorted(sum(n for _,name,n,_ in c.bag() if name=='diamond') for c in (a,b))
            out['race']=[winnings,a.top(),b.top(),balance(a,b,a.top())]
            print('race',out['race'],flush=True)
            if args.reference:
                assert winnings==[0,5] and a.top()==b.top()
            for c in (a,b):
                for slot,name,n,_ in c.bag():
                    if name=='diamond':
                        c.inputs(slot+18,2)
            snap('race reconciled')
            a.inputs(1)
            a.force_close()
            b.settle(.25)
            out['cursor on close']=[a.bag(),a.cursor,b.top()]
            print('close',out['cursor on close'],flush=True)
            a.open(STORE)
            a.inputs(3)
            a.close()
            b.settle(.9)
            out['observer after quit']=b.top()
            b.force_close()
            out['reader on close']=[b.bag(),b.cursor]
        with launch() as (addr,console),closing(Customer(addr,ONE)) as a,closing(Customer(addr,TWO)) as b:
            for c in (a,b):
                c.join()
                c.refresh()
            out['reconnected']=[a.bag(),a.cursor,b.bag(),b.cursor]
            for c in (a,b):
                c.open(STORE)
            out['cold barrel']=[a.top(),b.top()]
            out['cold balance']=balance(a,b,a.top())
            print('restarted',out['reconnected'],out['cold barrel'],out['cold balance'],flush=True)
            with closing(Player(addr)) as admin:
                admin.join(console,operator=True)
                admin.issue('setblock 0 160 2 air')
                for c in (a,b):
                    c.settle(.65)
                out['forced close']=[not a.menu,not b.menu]
    if args.reference:
        assert out['forced close']==[True,True]
        assert out['cold barrel'][0]==out['cold barrel'][1]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
