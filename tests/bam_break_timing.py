#!/usr/bin/env python3
"""Measure destruction packets, active effects and release timing for a Survival miner."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
import struct

from bam_adventure import GUEST, TARGET, Visitor, prep, stable
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from protocol import block, read_var, var


NEIGHBOR=(2,160,1)
DIA='diamond_pickaxe'
EFF=DIA+'[enchantments={"minecraft:efficiency":5}]'


class Miner(Visitor):
    def __init__(self,addr):
        super().__init__(addr)
        self.attributes={7:[1.,[]],24:[0.,[]],34:[.2,[]]}

    def recv(self):
        k,data=super().recv()
        if k==135 and self.state=='play':
            r=BytesIO(data)
            def number():
                return read_var(r.read)
            if number()==self.eid:
                for _ in range(number()):
                    attr=number()
                    base=struct.unpack('>d',r.read(8))[0]
                    mods=[]
                    for _ in range(number()):
                        name=r.read(number()).decode()
                        mods.append([name,struct.unpack('>d',r.read(8))[0],number()])
                    if attr in self.attributes:
                        self.attributes[attr]=[base,sorted(mods)]
                assert not r.read()
        return k,data

    def picture(self):
        return [self.attributes[i] for i in (7,24,34)]


class Lookout(Inspector):
    def __init__(self,addr):
        super().__init__(addr)
        self.history=[]
        self.hits=[]

    def recv(self):
        k,data=super().recv()
        if self.state=='play':
            if k==6:
                r=BytesIO(data)
                who=read_var(r.read)
                pos=r.read(8)
                stage=r.read(1)[0]
                if pos==block(*TARGET):
                    self.history.append((who,stage))
            if k==48:
                event,pos,face,_=struct.unpack('>i8siB',data)
                if event in (2019,2020) and pos==block(*TARGET):
                    self.hits.append((event,face))
        return k,data


def batch(c,*actions):
    for action,pos in actions:
        c.seq+=1
        c.send(41,var(action)+block(*pos)+bytes([4])+var(c.seq))
    c.wait(lambda:c.seq in c.ack,'last acknowledgement')


def position(c,ground=True):
    c.send(31,struct.pack('>dddffB',.5,160.,.5,-90.,20.,int(ground)))


def reset(op,c,item=DIA,extra=(),state='stone'):
    op.issue('effect clear '+GUEST)
    op.issue('setblock 0 161 0 air')
    prep(op,c,state,item,'survival')
    for cmd in extra:
        op.issue(cmd.replace('@p',GUEST))
    if extra:
        op.settle(.32)
    position(c)
    c.settle(.14)
    op.fence()
    op.history.clear()
    op.hits.clear()


def pulse(op,c,steps=3,air=False):
    if air:
        position(c,False)
    c.action(0,TARGET,4)
    c.settle(.48)
    c.action(2,TARGET,4)
    end=stable(op,c,TARGET)
    stages=[s for key,s in op.history if key==c.eid and s<10]
    return [end,stages[:steps],bool(op.history and op.history[-1][1]==255)]


def exam(args):
    out={}
    def record(label,value):
        print(label,value,flush=True)
        out[label]=value
    with worlds(args) as launch,launch() as (addr,console),closing(Lookout(addr)) as op,closing(Miner(addr)) as c:
        op.join(console,operator=True)
        op.setup()
        c.join()
        op.issue('tp '+GUEST+' 0.5 160 0.5')
        c.phase('guest',(0,0),(.5,160.,.5))
        c.send(54,bytes(2))
        position(c)
        c.settle()
        haste='effect give @p haste 60 1 true'
        fatigue='effect give @p mining_fatigue 60 0 true'
        conduit='effect give @p conduit_power 60 0 true'
        wet='setblock 0 161 0 water'
        aqua='item replace entity @p armor.head with diamond_helmet[enchantments={"minecraft:aqua_affinity":1}]'
        custom='stick[tool={rules:[{blocks:"minecraft:stone",speed:600.0f,correct_for_drops:1b}]}]'
        for label,tool,count,commands in [
            ('hand','',1,[]),
            ('wrong tool','diamond_axe',1,[]),
            ('wood','wooden_pickaxe',3,[]),
            ('stone','stone_pickaxe',3,[]),
            ('iron','iron_pickaxe',3,[]),
            ('copper','copper_pickaxe',3,[]),
            ('gold','golden_pickaxe',3,[]),
            ('diamond',DIA,3,[]),
            ('netherite','netherite_pickaxe',3,[]),
            ('efficiency',EFF,1,[]),
            ('haste',DIA,3,[haste]),
            ('conduit',DIA,3,[conduit]),
            ('stronger only',DIA,3,[haste,conduit]),
            ('instant',EFF,1,[haste]),
            ('fatigue',DIA,3,[fatigue]),
            ('both',DIA,3,[haste,fatigue]),
            ('fatigue III',custom,2,['effect give @p mining_fatigue 60 2 true']),
            ('fatigue IV',custom,3,['effect give @p mining_fatigue 60 3 true']),
            ('airborne',DIA,1,[]),
            ('underwater',DIA,3,[wet]),
            ('affinity',DIA,3,[wet,aqua]),
        ]:
            reset(op,c,tool,commands)
            if label in ('efficiency','haste','affinity'):
                record('equipment '+label,c.picture())
            record('pulse '+label,pulse(op,c,count,label=='airborne'))

        for label,attribute,value,tool,env in [
            ('bonus','mining_efficiency','8',DIA,[]),
            ('bonus with enchant','mining_efficiency','6',EFF,[]),
            ('no bonus on hand','mining_efficiency','32','',[]),
            ('speed','block_break_speed','2',DIA,[]),
            ('submerged','submerged_mining_speed','0.75',DIA,[wet]),
        ]:
            reset(op,c,tool,env+['attribute @p minecraft:'+attribute+' base set '+value])
            record('client '+label,c.picture())
            record('attribute '+label,pulse(op,c,1 if not tool else 2))
            default={'mining_efficiency':'0','block_break_speed':'1','submerged_mining_speed':'0.2'}[attribute]
            op.issue('attribute '+GUEST+' minecraft:'+attribute+' base set '+default)
            op.settle(.2)
        op.issue('fill -5 160 -5 5 161 5 air replace water')
        speed='attribute @p minecraft:block_break_speed modifier'
        reset(op,c,DIA,[speed+' add minecraft:boost 0.5 add_multiplied_total'])
        record('client modifier',c.picture())
        record('pulse modifier',pulse(op,c))
        op.issue(speed.replace('@p',GUEST)+' remove minecraft:boost')
        op.settle(.24)
        reset(op,c,'wooden_pickaxe')
        record('client cleared',c.picture())
        batch(c,(0,TARGET),(3,TARGET))
        record('early before full',stable(op,c,TARGET))
        c.settle(1.2)
        record('early after full',stable(op,c,TARGET))
        record('early stages',[s for key,s in op.history if key==c.eid and s<10])
        reset(op,c)
        batch(c,(0,TARGET),(2,TARGET))
        c.settle(.6)
        record('cancel',stable(op,c,TARGET))
        reset(op,c)
        op.issue('setblock 2 160 1 stone')
        op.settle(.2)
        c.action(0,TARGET,4)
        c.settle(.42)
        c.action(3,NEIGHBOR,4)
        record('other stop',stable(op,c,NEIGHBOR))
        c.action(3,TARGET,4)
        record('own stop',stable(op,c,TARGET))
        reset(op,c,'wooden_pickaxe')
        c.action(0,TARGET,4)
        c.settle(.2)
        c.action(1,TARGET,3)
        c.settle(.32)
        c.action(2,TARGET,3)
        record('change face',stable(op,c,TARGET)+[sorted({face for _,face in op.hits})])
        reset(op,c,'wooden_pickaxe')
        c.action(0,TARGET,4)
        op.wait(lambda:any(5<=s<10 for key,s in op.history if key==c.eid),'halfway',3)
        c.action(3,TARGET,4)
        op.settle(.09)
        record('partial stop',op.state_at(*TARGET))
        c.settle(.84)
        record('partial eventual',stable(op,c,TARGET))
        reset(op,c,'wooden_pickaxe')
        c.action(0,TARGET,4)
        op.issue('effect give '+GUEST+' haste 30 4 true')
        c.settle(.49)
        c.action(3,TARGET,4)
        record('haste during',stable(op,c,TARGET))
        for item in ('diamond_sword','mace','trident','diamond_pickaxe','stick',
                     'stick[tool={rules:[],can_destroy_blocks_in_creative:false}]'):
            prep(op,c,'stone',item,'creative')
            c.action(0,TARGET,4)
            record('creative '+item,stable(op,c,TARGET))
        prep(op,c,'command_block','diamond_pickaxe','creative')
        c.action(0,TARGET,4)
        record('creative protected',stable(op,c,TARGET))
        for mode in ('creative','survival'):
            op.issue('gamemode '+mode+' '+GUEST)
            op.issue('effect give '+GUEST+' haste 60 9 true')
            op.issue('item replace entity '+GUEST+' weapon.mainhand with '+EFF)
            op.settle(.42)
            c.settle(.24)
            for x in (7,6,5):
                p=(x,161,0)
                op.issue(f'setblock {x} 161 0 stone')
                op.settle(.24)
                c.settle(.13)
                assert c.state_at(*p)==op.state_at(*p)==1
                c.action(0,p,4)
                record(f'reach {mode} {x}',stable(op,c,p))
        if args.reference:
            assert out['creative diamond_sword']==out['creative mace']==out['creative trident']==[1,1]
            assert out['creative diamond_pickaxe']==out['creative stick']==[0,0]
            assert out['pulse instant'][0]==[0,0]
            assert out['pulse diamond']==out['pulse affinity']
            assert out['pulse stronger only']==out['pulse haste']
            assert out['early before full']==out['cancel']==out['other stop']!=[0,0]
            assert out['early after full']==out['own stop']==[0,0]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
