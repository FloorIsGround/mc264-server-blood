#!/usr/bin/env python3
"""A non-operator interacts with a controlled wall as a second client checks the result."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import struct

from anvil import _state
from bam_inventory import Player
from bam_rule_behaviors import Lab
from bam_session import add_arguments,compare,worlds
from bam_tag_queries import Inspector
from protocol import read_var, var


TARGET=(2,160,0)
ABOVE=(2,161,0)
GUEST='MapVisitor'


class Visitor(Lab):
    action=Player.action
    use=Player.use

    def __init__(self,addr):
        super().__init__(addr)
        self.name=GUEST
        self.ack=set()
        self.menu=0
        self.opened=None
        self.revision=0
        self.mode=1
        self.chest=[]
        self.slots={}
        self.updates=0

    def recv(self):
        k,data=super().recv()
        if self.state!='play':
            return k,data
        r=BytesIO(data)
        def num():
            return read_var(r.read)
        if k==5:
            self.ack.add(num())
        if k==40 and data[0]==3:
            self.mode=int(struct.unpack('>f',data[1:])[0])
        if k==61:
            self.menu,self.opened=num(),num()
        if k==18:
            self.menu=0
        if k==19:
            cid=num()
            rev=num()
            if cid and cid==self.menu:
                self.revision=rev
                n=num()
                count=num()
                item=num() if count else None
                self.chest=[n,count,item]
                self.updates+=1
        if k==21:
            cid=num()
            _rev=num()
            idx=struct.unpack('>h',r.read(2))[0]
            if cid==0:
                n=num()
                self.slots[idx]=[n,num() if n else None]
        if k==111:
            idx=num()
            n=num()
            self.slots[36 if idx==0 else 45 if idx==40 else idx]=[n,num() if n else None]
        return k,data

    def try_menu_click(self):
        start=self.updates
        self.send(18,var(self.menu)+var(self.revision)+struct.pack('>hBB',0,0,1)+bytes(2))
        self.settle(.45)
        return self.updates-start


def prep(op,c,block,item,mode='adventure',offhand=False):
    op.feedback.clear()
    op.issue('gamemode '+mode+' '+GUEST)
    op.issue('clear '+GUEST)
    op.issue('setblock 2 161 0 air')
    op.issue('setblock 2 160 0 '+block)
    if item:
        op.issue('item replace entity '+GUEST+' weapon.'+('offhand' if offhand else 'mainhand')+' with '+item)
    op.settle(.28)
    c.settle(.24)
    assert c.mode=={'adventure':2,'survival':0,'spectator':3,'creative':1}[mode],(mode,c.mode)
    assert not c.op and c.state_at(*TARGET)==op.state_at(*TARGET)!=0
    if item:
        assert c.slots.get(45 if offhand else 36,[0])[0]==1,(item,c.slots,op.feedback[-1:])
    assert c.state_at(*ABOVE)==0


def stable(op,c,pos):
    c.settle(.22)
    op.settle(.14)
    return [c.state_at(*pos),op.state_at(*pos)]


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Inspector(addr)) as op,closing(Visitor(addr)) as c:
        op.join(console,operator=True)
        op.setup()
        c.join()
        op.issue('tp '+GUEST+' 0.5 160 0.5')
        c.phase('guest',(0,0),(.5,160.,.5))
        c.send(54,bytes(2))
        c.send(31,struct.pack('>dddffB',.5,160.,.5,-90.,20.,1))
        c.settle()
        cases=[
            ('no permit','stone',''),
            ('name','stone','{blocks:"minecraft:stone"}'),
            ('wrong','stone','{blocks:"minecraft:dirt"}'),
            ('tag','stone','{blocks:"#minecraft:mineable/pickaxe"}'),
            ('wrong tag','stone','{blocks:"#minecraft:logs"}'),
            ('one of','stone','{blocks:["minecraft:dirt","minecraft:stone"]}'),
            ('alternatives','stone','[{blocks:"minecraft:oak_log"},{blocks:"minecraft:stone"}]'),
            ('state','oak_log[axis=x]','{blocks:"minecraft:oak_log",state:{axis:"x"}}'),
            ('wrong state','oak_log[axis=y]','{blocks:"minecraft:oak_log",state:{axis:"x"}}'),
            ('range','water_cauldron[level=2]','{state:{level:{min:"2",max:"3"}}}'),
            ('wrong range','water_cauldron[level=1]','{state:{level:{min:"2",max:"3"}}}'),
            ('wildcard','stone','{}'),
        ]
        for task in ('mine','place'):
            for label,block,cond in cases:
                tool='diamond_axe' if 'oak_log' in block else 'diamond_pickaxe'
                if task=='place':
                    tool='dirt'
                if cond:
                    tool+='[minecraft:'+('can_break' if task=='mine' else 'can_place_on')+'='+cond+']'
                prep(op,c,block,tool)
                if task=='mine':
                    c.action(0,TARGET,4)
                    c.settle(.78)
                    c.action(3,TARGET,4)
                    result=stable(op,c,TARGET)
                else:
                    c.use(TARGET)
                    result=stable(op,c,ABOVE)
                out[task+' '+label]=result
                print(task,label,result,flush=True)
        for mode in ['adventure','survival','creative','spectator']:
            prep(op,c,'stone','dirt',mode)
            c.use(TARGET)
            out[mode+' default place']=stable(op,c,ABOVE)
            prep(op,c,'stone','diamond_pickaxe',mode)
            c.action(0,TARGET,4)
            if mode!='creative':
                c.settle(.75)
                c.action(3,TARGET,4)
            out[mode+' default mine']=stable(op,c,TARGET)
        for label,spec in [('plain','dirt'),('authorized','dirt[minecraft:can_place_on={blocks:"minecraft:stone"}]')]:
            prep(op,c,'stone',spec,offhand=True)
            c.use(TARGET,hand=1)
            out['offhand '+label]=stable(op,c,ABOVE)
        for mode in ('adventure','spectator'):
            prep(op,c,'lever[face=floor,powered=false]',None,mode)
            before=c.state_at(*TARGET)
            c.use(TARGET)
            out[mode+' lever']=[v!=before for v in stable(op,c,TARGET)]
            for target in ('barrel','chest','hopper','furnace','crafting_table'):
                prep(op,c,target,None,mode)
                if target!='crafting_table':
                    op.issue('item replace block 2 160 0 container.0 with iron_ingot 7')
                    op.settle(.22)
                c.opened=None
                c.chest=[]
                c.use(TARGET)
                c.settle(.24)
                data=[c.opened,c.chest]
                if c.menu and mode=='spectator' and target=='barrel':
                    data+=[c.try_menu_click(),c.chest]
                    comp=op.query(TARGET)
                    data.append([v.get('count',1) for v in comp['Items']])
                if c.menu:
                    c.send(19,var(c.menu))
                    c.menu=0
                    c.settle(.24)
                out[mode+' '+target]=data
                print(mode,target,data,flush=True)
        if args.reference:
            assert out['mine no permit']==out['mine wrong']==[_state('minecraft:stone')]*2
            assert out['mine name']==out['mine tag']==[0,0]
            assert out['place wrong']==[0,0] and out['place name']==[_state('minecraft:dirt')]*2
            assert out['adventure lever']==[True,True]
            assert out['spectator lever']==[False,False]
            assert out['spectator barrel'][-1]==[7]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
