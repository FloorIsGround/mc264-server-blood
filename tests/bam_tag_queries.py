#!/usr/bin/env python3
"""Read operator-only protocol 779 tag responses without recording raw player data."""
from argparse import ArgumentParser
from contextlib import closing
import struct

from bam_inventory import Player
from bam_session import add_arguments, compare, network_tag, worlds
from protocol import block, unvar, var
from reference import PROBE


class Inspector(Player):
    def __init__(self,addr,name=PROBE):
        super().__init__(addr)
        self.name=name
        self.answers={}
        self.updates={}
        self.request=10000

    def recv(self):
        kind,data=super().recv()
        if self.state!='play':
            return kind,data
        if kind==127:
            key,raw=unvar(data)
            assert key not in self.answers,('duplicate transaction',key)
            if raw==bytes(1):
                self.answers[key]=None
            else:
                payload,rest=network_tag(raw)
                assert not rest and isinstance(payload,dict),key
                self.answers[key]=payload
        elif kind==7:
            pos=struct.unpack_from('>Q',data)[0]
            key,raw=unvar(data[8:])
            if key==23:
                self.updates[pos]=network_tag(raw)[0] if raw!=bytes(1) else None
        return kind,data

    def request_tag(self,target):
        self.request+=1
        if isinstance(target,tuple):
            self.send(2,var(self.request)+block(*target))
        else:
            self.send(25,var(self.request)+var(target))
        return self.request

    def query(self,target):
        key=self.request_tag(target)
        self.wait(lambda:key in self.answers,('tag response',target),4)
        return self.answers[key]


def block_record(comp):
    if comp is None:
        return None
    return dict(placement=sorted(set(comp).intersection({'id','x','y','z'})),
                items=sorted([[row.get('Slot'),row.get('id'),row.get('count',1)]
                              for row in comp.get('Items',[])]),components=comp.get('components')=={})


def entity_record(comp):
    if comp is None:
        return None
    return dict(id='id' in comp,uuid=len(comp.get('UUID',b''))==16,
                pos=len(comp.get('Pos',[])),motion=len(comp.get('Motion',[])),
                health=struct.unpack('>f',comp['Health'])[0] if 'Health' in comp else None,
                no_ai=bool(comp.get('NoAI')),tags=comp.get('Tags',[]))


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Inspector(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        chest=(2,160,0)
        c.issue('setblock 2 160 0 chest')
        c.issue('item replace block 2 160 0 container.0 with iron_ingot 3')
        c.issue('summon cow 3.5 160 2.5 {NoAI:1b,Health:6.0f,Tags:["inspected"]}')
        c.wait(lambda:'cow' in c.actors.values(),'tag target')
        cow=next(i for i,t in c.actors.items() if t=='cow')
        c.settle(.3)
        with closing(Inspector(addr,'GuestQuery')) as guest:
            guest.join()
            guest.request_tag(chest)
            guest.request_tag(cow)
            guest.request_tag(guest.eid)
            guest.settle(.6)
            out['guest']=len(guest.answers)
            assert out['guest']==0
        todo=[('chest',chest),('cow',cow),('player',c.eid),('stone',(0,159,0)),
              ('air',(0,170,2)),('unknown',2000000001)]
        keys={name:c.request_tag(target) for name,target in todo}
        c.wait(lambda:keys['air'] in c.answers,'batched tag query')
        c.settle(.4)
        for name,target in todo:
            key=keys[name]
            if key in c.answers:
                out[name]=(block_record if isinstance(target,tuple) else entity_record)(c.answers[key])
            else:
                out[name]='no reply'
            print(name,out[name],flush=True)
        assert len(c.answers)==sum(k in c.answers for k in keys.values())
        c.issue('item replace block 2 160 0 container.0 with apple 5')
        c.settle(.25)
        out['edited']=block_record(c.query(chest))
        c.issue('setblock 2 160 0 air')
        c.settle(.25)
        out['removed']=block_record(c.query(chest))
        print('After edit and removal',out['edited'],out['removed'],flush=True)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
