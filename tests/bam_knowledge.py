#!/usr/bin/env python3
"""Use knowledge books and inspect consumption, recipe unlocks, statistics and reconnect."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import json
import struct

from bam_inventory import Player
from bam_session import add_arguments,compare,network_tag,worlds
from protocol import read_var,var
from reference import PROBE


class Scholar(Player):
    def __init__(self,addr):
        super().__init__(addr)
        self.stats=0
        self.uses=0
        self.counts=[]

    def stack(self,buf):
        start=buf.tell()
        count=read_var(buf.read)
        if count:
            item,added,removed=[read_var(buf.read) for _ in range(3)]
            if item==self.items['knowledge_book'] and added==1 and not removed:
                key=read_var(buf.read)
                assert key==69
                values=buf.read()
                self.titles,rest=network_tag(values)
                assert isinstance(self.titles,list) and all(isinstance(x,str) for x in self.titles)
                buf.seek(-len(rest),2)
                return ['knowledge_book',count,0]
        buf.seek(start)
        return super().stack(buf)

    def recv(self):
        kind,raw=super().recv()
        if self.state=='play':
            src=BytesIO(raw)
            if kind==4:
                for _ in range(read_var(src.read)):
                    key,item,value=(read_var(src.read) for _ in range(3))
                    if key==2 and item==self.items['knowledge_book']:
                        self.uses=value
                assert not src.read()
                self.stats+=1
            elif kind==76:
                self.counts.append(read_var(src.read))
        return kind,raw

    def read_stat(self):
        before=self.stats
        self.send(12,var(1))
        self.wait(lambda:self.stats>before,'item usage')
        return self.uses

    def trial(self,ids,mode,clear):
        self.issue('clear '+PROBE)
        self.issue('gamemode '+mode+' '+PROBE)
        if clear:
            self.issue('recipe take '+PROBE+' *')
        self.send(54,bytes(2))
        self.settle(.25)
        self.titles=[]
        spec='knowledge_book'
        if ids is not None:
            spec+='[minecraft:recipes='+json.dumps(ids,separators=(',',':'))+']'
        self.issue('item replace entity '+PROBE+' hotbar.0 with '+spec)
        self.settle(.35)
        stack=self.windows[0][36]
        assert stack and stack[:2]==['knowledge_book',1],(spec,stack,str(self.feedback[-1:])[:220])
        self.assert_titles=list(self.titles)
        before=self.read_stat()
        self.counts.clear()
        self.seq+=1
        self.send(67,bytes(1)+var(self.seq)+struct.pack('>ff',0.,0.))
        self.settle(.52)
        self.inputs((-999,0,0))
        return [self.windows[0][36],list(self.counts),self.read_stat()-before]


def exam(args):
    out={}
    a='minecraft:diamond_sword'
    b='minecraft:diamond_axe'
    wrong='minecraft:nonexistent_fixture'
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Scholar(addr)) as c:
            c.join(console,operator=True)
            c.setup()
            for label,keys in [('missing',None),('empty',[]),('unknown',[wrong]),('mixed',[a,wrong]),
                               ('reversed',[wrong,a]),('single',[a]),('known',[a]),('repeat',[a,a]),
                               ('pair',[a,b]),('short',['diamond_axe']),('creative',[a]),('persist',[a,b])]:
                out[label]=c.trial(keys,'creative' if label=='creative' else 'survival',label!='known')
                out[label+' titles']=c.assert_titles
                print(label,out[label],c.assert_titles,flush=True)
            out['total uses']=c.read_stat()
        with launch() as (addr,console),closing(Scholar(addr)) as c:
            c.join(console,operator=True)
            c.settle()
            out['restart']=[sum(c.counts),c.read_stat()]
    if args.reference:
        assert out['missing']==out['empty']==out['mixed']==out['unknown']==[None,[],0]
        assert out['single']==[None,[1],1] and out['known']==[None,[],1]
        assert out['creative'][0] and out['pair']==[None,[2],1]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
