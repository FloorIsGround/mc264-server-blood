#!/usr/bin/env python3
"""Measure slot corrections, cursor echoes and client-visible revision deltas."""
from argparse import ArgumentParser
from contextlib import closing
from copy import deepcopy
from io import BytesIO
import struct

from bam_inventory import Player
from bam_session import add_arguments,compare,worlds
from protocol import read_var,var
from reference import PROBE


class Predictor(Player):
    def __init__(self,addr):
        super().__init__(addr)
        self.receipts=[]
        self.start=0

    def recv(self):
        k,data=super().recv()
        if self.state=='play':
            src=BytesIO(data)
            if k in (19,21):
                cid,rev=read_var(src.read),read_var(src.read)
                if cid==self.menu:
                    step=(rev-self.start)&32767
                    if k==19:
                        self.receipts.append(['full',step,deepcopy(self.sparse())])
                    else:
                        i,=struct.unpack('>h',src.read(2))
                        self.receipts.append(['slot',step,i,deepcopy(self.windows[cid][i])])
            if k==99:
                self.receipts.append(['cursor',deepcopy(self.cursor)])
        return k,data

    def claim(self,n):
        return b'\1'+var(self.items['stone'])+var(n)+bytes(2) if n else b'\0'

    def predict(self,slot,changes,carried,button=0,mode=0,stale=False,wrong=False):
        cid=self.menu
        self.start=self.revision[cid]
        self.receipts=[]
        n=cid if not wrong else (cid+10)
        rev=self.start^(0x4000 if stale else 0)
        body=var(n)+var(rev)+struct.pack('>hBB',slot,button,mode)+var(len(changes))
        for i,count in changes.items():
            body+=struct.pack('>h',i)+self.claim(count)
            if not wrong:
                self.windows[cid][i]=['stone',count,0] if count else None
        if not wrong:
            self.cursor=['stone',carried,0] if carried else None
        self.send(18,body+self.claim(carried))
        self.settle(.22)
        return deepcopy([self.receipts,self.sparse()])


def course(c,out,label,first,bar):
    def step(name,*args,**kwargs):
        record=c.predict(*args,**kwargs)
        out[label+' '+name]=record
        print(label,name,record,flush=True)
    step('take',first,{first:0},12)
    step('store',first+1,{first+1:12},0)
    step('split correction',first+1,{first+1:1},6,button=1)
    step('missed slot',first+2,{},5,button=1)
    step('wrong cursor',first+3,{first+3:5},4)
    step('stale pickup',first+3,{},0,stale=True)
    step('stale store',first+4,{first+4:5},0,stale=True)
    step('bar swap',first+4,{},0,mode=2)
    step('incorrect extra',first+5,{first+6:12},0)
    step('other window',bar,{},0,wrong=True)
    step('authoritative',first+5,{},0,stale=True)


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Predictor(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.set_slot(9,'stone',12)
        c.settle(.18)
        c.issue('gamemode survival '+PROBE)
        c.wait(lambda:c.gamemode==0,'switch to survival')
        c.inputs((-999,0,0))
        assert c.sparse()['items']==[[9,'stone',12,0]]
        course(c,out,'personal',9,36)
        c.issue('clear '+PROBE)
        c.issue('setblock 0 160 2 barrel')
        c.issue('item replace block 0 160 2 container.0 with stone 12')
        c.settle(.3)
        c.open((0,160,2))
        assert c.sparse()['items']==[[0,'stone',12,0]]
        course(c,out,'barrel',0,54)
        c.close_menu()
        if args.reference:
            for label in ('personal','barrel'):
                assert not out[label+' take'][0] and not out[label+' store'][0]
                assert out[label+' stale pickup'][0][0][0]=='full'
                assert not out[label+' other window'][0]
                final=out[label+' authoritative'][1]
                assert not final['cursor'] and sum(i[2] for i in final['items'])==12
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
