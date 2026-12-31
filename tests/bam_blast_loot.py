#!/usr/bin/env python3
"""Compare blast loot against the actual count of destroyed blocks for each source."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import json

from anvil import _state
from bam_inventory import Player
from bam_rules import query
from bam_session import add_arguments, compare, worlds
from beichen_data import FULL
from protocol import read_var, var


class Collector(Player):
    def __init__(self,addr):
        super().__init__(addr)
        data=json.loads((FULL/'data/entity_data.json').read_text())
        self.serial=data['serializers']
        fields=data['accessors']['net.minecraft.world.entity.item.ItemEntity']
        self.field,=[f['id'] for f in fields if f['serializer']==self.serial['ITEM_STACK']]
        self.piles={}

    def recv(self):
        kind,data=super().recv()
        if self.state!='play' or kind!=102:
            return kind,data
        src=BytesIO(data)
        eid=read_var(src.read)
        if self.actors.get(eid)!='item' or eid in self.piles:
            return kind,data
        while True:
            idx,=src.read(1)
            if idx==255:
                break
            codec=read_var(src.read)
            if idx==self.field:
                assert codec==self.serial['ITEM_STACK']
                self.piles[eid]=self.stack(src)
                break
            if codec in (self.serial['BYTE'],self.serial['BOOLEAN']):
                src.read(1)
            elif codec in (self.serial['INT'],self.serial['POSE']):
                read_var(src.read)
            else:
                raise ValueError(('item metadata',idx,codec))
        return kind,data


KEYS=['tnt_explosion_drop_decay','mob_explosion_drop_decay','block_explosion_drop_decay']
SOURCES=['tnt','creeper','end_crystal']
BOX=[(x,y,z) for x in range(1,8) for y in range(160,162) for z in range(-3,4)
     if z or x>4]


def trial(c,source,decay):
    key=KEYS[SOURCES.index(source)]
    for rule in KEYS:
        c.issue('gamerule '+rule+' '+str(decay if rule==key else not decay).lower())
    c.issue('kill @e[type=item]')
    c.issue('fill 1 160 -3 7 161 3 white_wool')
    c.issue('fill 1 160 0 4 161 0 air')
    c.settle(.6)
    wool=_state('minecraft:white_wool')
    assert all(c.state_at(*pos)==wool for pos in BOX)
    c.piles.clear()
    c.clear()
    data={'tnt':'{fuse:25}', 'creeper':'{ignited:1b,Fuse:25s,PersistenceRequired:1b}',
          'end_crystal':'{ShowBottom:0b}'}[source]
    c.issue(f'summon {source} 3.5 160 0.5 {data}')
    c.wait(lambda:source in c.actors.values(),source)
    if source=='end_crystal':
        target=next(k for k,v in c.actors.items() if v==source)
        c.settle(.15)
        c.send(1,var(target))
    c.wait(lambda:c.blasts>0,source+' explosion',8)
    c.settle(.6)
    broken=sum(c.state_at(*pos)!=wool for pos in BOX)
    piles=[v[1] for v in c.piles.values() if v and v[0]=='white_wool']
    count=sum(piles)
    print(source,'decay',decay,'destroyed',broken,'dropped',count,'piles',piles,flush=True)
    assert c.blasts==1 and broken>=8 and count<=broken,(source,broken,count,c.blasts)
    return broken,count


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Collector(addr)) as c:
            c.join(console,operator=True)
            for key,enabled in zip(KEYS,(True,False,True)):
                c.issue('gamerule '+key+' '+str(enabled).lower())
            c.settle(.4)
        with launch() as (addr,console),closing(Collector(addr)) as c:
            c.join(console,operator=True)
            out['saved']=query(c,KEYS)
            c.setup()
            c.issue('difficulty normal')
            c.issue('gamerule mob_griefing true')
            c.settle(.35)
            for source in SOURCES:
                for decay in (False,True):
                    # Compare loss versus preservation, never the random blast footprint.
                    broken,count=trial(c,source,decay)
                    out[f'{source} decay={decay}']='all' if broken==count else 'reduced'
                    if args.reference:
                        assert (broken!=count)==decay
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
