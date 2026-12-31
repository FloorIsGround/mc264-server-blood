#!/usr/bin/env python3
"""Read the 26.4.1 catalog delivered to a client. Keep display IDs, components and requirements."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from io import BytesIO
import struct

from bam_session import Witness, add_arguments, compare, worlds
from protocol import read_var, var
from reference import PROBE


def vint(buf):
    return read_var(buf.read)


def vector(buf,read):
    n=vint(buf)
    assert n<=65536
    return [read(buf) for _ in range(n)]


def holder(buf):
    n=vint(buf)
    if n==0:
        size=vint(buf)
        assert 0<size<=32767
        key=buf.read(size)
        assert len(key)==size
        return key.decode()
    assert n<65537
    return [vint(buf) for _ in range(n-1)]


def addition(buf):
    kind=vint(buf)
    # All component-bearing results in the bundled 26.4.1 recipe data
    # specify suspicious stew effects. Fail loudly if a new kind is seen.
    if kind==56:
        return [kind,vector(buf,lambda src:[vint(src),vint(src)])]
    raise AssertionError(('unrecognized result component',kind,buf.tell()))


def slot(buf,depth=0):
    if depth>24:
        raise ValueError('Slot display too deep')
    k=vint(buf)
    def child(src=buf):
        return slot(src,depth+1)
    if k in (0,1):
        return [k]
    if k==2:
        return [k,child()]
    if k==3:
        return [k,child(),vint(buf)]
    if k==4:
        return [k,vint(buf)]
    if k==5:
        item,count,plus,minus=(vint(buf) for _ in range(4))
        assert plus+minus<=256
        return [k,item,count,[addition(buf) for _ in range(plus)],[vint(buf) for _ in range(minus)]]
    if k==6:
        return [k,holder(buf)]
    if k==7:
        return [k,child(),child()]
    if k==8:
        return [k,child(),child(),vint(buf)]
    if k==9:
        return [k,child(),child()]
    if k==10:
        return [k,vector(buf,child)]
    raise AssertionError(('unrecognized slot',k,buf.tell()))


def display(buf):
    k=vint(buf)
    if k==0:
        return [k,vector(buf,slot),slot(buf),slot(buf)]
    if k==1:
        w,h=vint(buf),vint(buf)
        cells=vector(buf,slot)
        assert w*h==len(cells)
        return [k,w,h,cells,slot(buf),slot(buf)]
    if k==2:
        return [k,*[slot(buf) for _ in range(4)],vint(buf),struct.unpack('>f',buf.read(4))[0]]
    if k==3:
        return [k,slot(buf),slot(buf),slot(buf)]
    if k==4:
        return [k,*[slot(buf) for _ in range(5)]]
    raise AssertionError(('unrecognized display',k,buf.tell()))


def catalog(packets,replace=False):
    entries={}
    for payload in packets:
        buf=BytesIO(payload)
        count=vint(buf)
        for index in range(count):
            offset=buf.tell()
            key=vint(buf)
            assert key not in entries,('repeated display id',key)
            try:
                row=display(buf)
                group,category=vint(buf),vint(buf)
                flag=buf.read(1)
                assert flag in (b'\0',b'\1')
                req=vector(buf,holder) if flag==b'\1' else None
                flags,=buf.read(1)
                assert flags<=3
            except Exception as error:
                raise ValueError((index,count,offset,key,buf.tell(),payload[offset:offset+36].hex())) from error
            entries[key]=[row,group,category,req,flags]
        assert buf.read()==bytes([int(replace)])
    print('Displays',len(entries),Counter(row[0][0] for row in entries.values()),flush=True)
    return entries


class Reader(Witness):
    def __init__(self,addr):
        super().__init__(addr)
        self.added=[]
        self.removed=[]
        self.prefs=[]
        self.ghost=[]

    def recv(self):
        k,raw=super().recv()
        if self.state=='play':
            if k==76:
                self.added.append(raw)
            elif k==77:
                src=BytesIO(raw)
                self.removed.extend(vector(src,vint))
                assert not src.read()
            elif k==78:
                self.prefs.append(list(raw))
            elif k==65:
                src=BytesIO(raw)
                self.ghost.append([vint(src),display(src)])
                assert not src.read()
        return k,raw


def exam(args):
    with worlds(args) as launch, launch() as (addr,console),closing(Reader(addr)) as c:
        c.join(console,operator=True)
        c.issue('recipe take '+PROBE+' *')
        c.settle(.5)
        c.added.clear()
        c.removed.clear()
        c.issue('recipe give '+PROBE+' *')
        c.wait(lambda:bool(c.added),'all recipes',40)
        c.settle(.55)
        print('Add packets',len(c.added),sum(map(len,c.added)),flush=True)
        for i,payload in enumerate(c.added):
            suffix='.add'+str(i)
            with args.output.with_suffix(suffix).open('xb') as output:
                output.write(payload)
            if args.against:
                assert args.against.with_suffix(suffix).read_bytes()==payload,'Recipe display order or wire payload changed'
        assert len(c.added)==1
        entries=catalog(c.added)
        result={f'display {key:04}':v for key,v in entries.items()}
        c.issue('recipe take '+PROBE+' *')
        c.wait(lambda:bool(c.removed),'clear book',40)
        c.settle(.35)
        result['removals']=sorted(c.removed)
        result['opening settings']=c.prefs
        assert len(c.removed)==len(set(c.removed))
        if args.reference:
            assert len(entries)==1798 and sorted(c.removed)==sorted(entries)
        return result


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
