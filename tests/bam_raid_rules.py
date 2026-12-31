#!/usr/bin/env python3
"""Measure bad omen, occupied village sites, expiry and raid cancellation on the wire."""
from argparse import ArgumentParser
from contextlib import closing
import struct

from bam_session import add_arguments, compare, network_tag, worlds
from bam_tag_queries import Inspector
from protocol import unvar
from reference import PROBE


class Lookout(Inspector):
    def __init__(self,addr):
        super().__init__(addr)
        self.bars={}
        self.began=[]
        self.advanced=False
        self.finished=0

    def recv(self):
        kind,raw=super().recv()
        if self.state=='play' and kind==10:
            key=raw[:16]
            action,body=unvar(raw[16:])
            if action==0:
                title,body=network_tag(body)
                ratio,=struct.unpack_from('>f',body)
                color,body=unvar(body[4:])
                style,body=unvar(body)
                assert len(body)==1
                self.began.append([title.get('translate') if isinstance(title,dict) else title,color,style,body[0]])
                self.bars[key]=ratio
            elif action==1 and key in self.bars:
                del self.bars[key]
                self.finished+=1
            elif action==2 and key in self.bars:
                ratio,=struct.unpack('>f',body)
                if ratio>self.bars[key]:
                    self.advanced=True
                self.bars[key]=ratio
        return kind,raw

    def omens(self):
        tag=self.query(self.eid)
        effects=sorted([e['id'].split(':')[-1],e.get('amplifier',0)]
                       for e in tag.get('active_effects',[]) if e['id'].endswith('omen'))
        pos=tag.get('raid_omen_position')
        if isinstance(pos,bytes):
            pos=list(struct.unpack('>iii',pos))
        return [effects,pos]

    def give(self):
        self.issue(f'effect give {PROBE} bad_omen 120 1 true')
        self.settle(.83)


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Lookout(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('difficulty normal')
        c.issue('time set midnight')
        c.issue('gamerule raids true')
        c.issue('summon villager 4.5 160 1.5 {PersistenceRequired:1b}')
        c.wait(lambda:'villager' in c.actors.values(),'villager')
        c.give()
        out['villager alone']=c.omens()
        print('no claim',out['villager alone'],flush=True)
        c.issue('effect clear '+PROBE)
        c.issue('fill 0 160 4 6 161 4 glass')
        c.issue('fill 6 160 -3 6 161 4 glass')
        c.set_slot(36,'red_bed')
        c.choose(0)
        c.use((2,159,1))
        assert c.state_at(2,160,1)!=0,'missing bed'
        c.settle(7)
        c.issue('difficulty peaceful')
        c.give()
        out['peaceful']=c.omens()
        c.issue('effect clear '+PROBE)
        c.issue('difficulty normal')
        c.settle(.3)
        c.give()
        out['occupied site']=c.omens()
        print('occupied',out['occupied site'],flush=True)
        c.issue('effect clear '+PROBE)
        c.settle(2)
        out['cleared before expiry']=[len(c.bars),list(c.began)]
        for active in (False,True):
            c.issue('gamerule raids '+str(active).lower())
            c.settle(.25)
            c.give()
            out[f'active={active}']=c.omens()
            print('trigger',active,c.omens(),flush=True)
            c.settle(32)
            out[f'expired={active}']=[c.omens(),len(c.bars),list(c.began),c.advanced]
            print('after expiry',active,out[f'expired={active}'],flush=True)
            c.issue('effect clear '+PROBE)
        c.issue('gamerule raids false')
        c.settle(1.3)
        out['stopped']=[len(c.bars),c.finished]
        c.issue('gamerule raids true')
        c.settle(1)
        out['not resumed']=len(c.bars)
        print(out,flush=True)
    if args.reference:
        assert out['villager alone'][0]==[['bad_omen',1]]
        assert out['occupied site'][0]==[['raid_omen',1]]
        assert out['expired=False'][1]==0 and out['expired=True'][1]==1
        assert out['stopped']==[0,1]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
