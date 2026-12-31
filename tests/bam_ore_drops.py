#!/usr/bin/env python3
"""Check actual ore pickup, tool wear, XP and sculk drops using a Survival guest."""
from argparse import ArgumentParser
from contextlib import closing
from collections import Counter
import struct

from bam_inventory import Player
from bam_session import add_arguments,compare,worlds
from bam_tag_queries import Inspector
from protocol import unvar
from reference import PROBE


GUEST='QuarryDemo'
AT=(0,160,1)
PICK='diamond_pickaxe'
SILK=PICK+'[enchantments={"minecraft:silk_touch":1}]'
LUCK=PICK+'[enchantments={"minecraft:fortune":3}]'
MEND=PICK+'[damage=12,enchantments={"minecraft:mending":1}]'


class PickupTrace:
    def clear(self):
        super().clear()
        self.taken=[]

    def recv(self):
        k,d=super().recv()
        if k==128 and self.state=='play':
            target,raw=unvar(d)
            who,raw=unvar(raw)
            count,raw=unvar(raw)
            assert not raw
            self.taken.append((self.actors.get(target),who,count))
        return k,d

    def saw_pickup(self,who):
        return ('experience_orb',who,1) in self.taken


class Miner(PickupTrace,Player):
    pass


class Spectator(PickupTrace,Inspector):
    pass


def mine(op,c,block,item,drops,level,wear,enabled=True):
    op.issue('kill @e[type=item]')
    op.issue('kill @e[type=experience_orb]')
    op.issue('gamerule block_drops '+str(enabled).lower())
    op.issue('clear '+GUEST)
    op.issue('setblock 0 160 1 '+block)
    if item:
        op.issue('item replace entity '+GUEST+' weapon.mainhand with '+item)
    op.settle(.36)
    c.settle(.32)
    assert c.state_at(*AT)==op.state_at(*AT)!=0,block
    assert not c.op and c.gamemode==0
    name=item.split('[')[0]
    if item:
        assert c.windows[0][36] and c.windows[0][36][0]==name,(item,c.sparse(),op.feedback[-1:])
    before=c.xp[2]
    c.clear()
    op.clear()
    c.action(0,AT,2)
    c.settle(.56)
    if c.state_at(*AT)!=0:
        c.action(3,AT,2)
    c.settle(1.22)
    op.settle(.18)
    c.fence()
    # Capture the player's own resulting contents and experience bar.
    total=Counter()
    damage=0
    for i,row in enumerate(c.windows[0]):
        if not row:
            continue
        if i==36 and item and row[0]==name:
            damage=row[2]
        else:
            total[row[0]]+=row[1]
    gain=c.xp[2]-before
    exact=dict(total)
    got_orb='experience_orb' in c.actors.values()
    pickup=[c.saw_pickup(c.eid),op.saw_pickup(c.eid)]
    print(block,item,exact,damage,gain,got_orb,pickup,flush=True)
    # Java randomizes ore quantities and XP. Compare support bounds and
    # record individual outcomes in the log, independently of stack order.
    loot=(set(total)==set(drops) and all(lo<=total[k]<=hi for k,(lo,hi) in drops.items()))
    return [c.state_at(*AT),op.state_at(*AT),loot,level[0]<=gain<=level[1],got_orb,pickup,wear[0]<=damage<=wear[1]]


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Spectator(addr)) as op,closing(Miner(addr)) as c:
        op.join(console,operator=True)
        op.setup()
        c.name=GUEST
        c.join()
        op.issue('gamemode survival '+GUEST)
        # Keep randomized item motion inside pickup range on both servers.
        for ends in ['-1 160 -1 -1 162 2','1 160 -1 1 162 2','0 160 -1 0 162 -1','0 160 2 0 162 2']:
            op.issue('fill '+ends+' glass')
        op.issue('tp '+GUEST+' 0.5 160 0.68')
        c.phase('quarry',(0,0),(.5,160.,.68))
        c.send(54,bytes(2))
        c.send(31,struct.pack('>dddffB',.5,160.,.68,0.,47.,1))
        op.issue('effect give '+GUEST+' haste 600 99 true')
        op.issue('gamemode spectator '+PROBE)
        op.settle(.38)
        c.settle(.4)
        none=(0,0)
        one=(1,1)
        cases=[
            ('granite hand','polished_granite','',{},none,none),
            ('granite stick','polished_granite','stick',{},none,none),
            ('granite pick','polished_granite','wooden_pickaxe',{'polished_granite':one},none,one),
            ('stairs','white_wool_stairs','',{'white_wool_stairs':one},none,none),
            ('gold wood','gold_ore','wooden_pickaxe',{},none,one),
            ('gold iron','gold_ore','iron_pickaxe',{'raw_gold':one},none,one),
            ('gold copper','deepslate_gold_ore','copper_pickaxe',{},none,one),
            ('diamond wrong','diamond_ore','stone_pickaxe',{},none,one),
            ('diamond','diamond_ore',PICK,{'diamond':one},(3,7),one),
            ('emerald','deepslate_emerald_ore',PICK,{'emerald':one},(3,7),one),
            ('quartz','nether_quartz_ore',PICK,{'quartz':one},(2,5),one),
            ('lapis','lapis_ore',PICK,{'lapis_lazuli':(4,9)},(2,5),one),
            ('redstone','redstone_ore',PICK,{'redstone':(4,5)},(1,5),one),
            ('silk','diamond_ore',SILK,{'diamond_ore':one},none,one),
            ('fortune','diamond_ore',LUCK,{'diamond':(1,4)},(3,7),one),
            ('sculk','sculk','diamond_hoe',{},one,one),
            ('sculk silk','sculk',SILK,{'sculk':one},none,one),
            ('mending','sculk',MEND,{},none,(11,11)),
            ('spawner','spawner',PICK,{},(15,43),one),
            ('disabled','diamond_ore',PICK,{},none,one,False),
        ]
        for key,*case in cases:
            out[key]=mine(op,c,*case)
        if args.reference:
            for key,row in out.items():
                assert row[:4]==[0,0,True,True] and row[-1],(key,row)
            assert out['diamond'][4] and out['mending'][4] and not out['silk'][4]
            assert out['sculk'][5]==out['mending'][5]==[True,True]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
