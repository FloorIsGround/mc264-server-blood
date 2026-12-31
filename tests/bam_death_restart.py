#!/usr/bin/env python3
"""Kill a Survival guest, stop with drops on the floor, recover, then restart again."""
from argparse import ArgumentParser
from contextlib import closing
from time import monotonic

from bam_hardcore import Mortal, GUEST
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from protocol import var


SITE=(7.5,160.,3.5)
LOADOUT=[('weapon.mainhand','iron_pickaxe[damage=27]'),('armor.head','iron_helmet'),
         ('weapon.offhand','torch 11'),('inventory.0','coal 4'),('inventory.1','dirt 5'),
         ('hotbar.1','iron_sword[enchantments={"minecraft:vanishing_curse":1}]')]
EXPECTED=[['coal',4,0],['dirt',5,0],['iron_helmet',1,0],['iron_pickaxe',1,27],['torch',11,0]]


def snapshot(c):
    return [c.snapshot(),c.xp[2],c.health[:2],c.gamemode]


def exam(args):
    out={}
    def note(label,value):
        print(label,value,flush=True)
        out[label]=value
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Inspector(addr)) as op,closing(Mortal(addr)) as c:
            op.join(console,operator=True)
            op.setup()
            c.join()
            # Small enclosure bounds random scatter. Respawn outside XP attraction range.
            for cmd in ['difficulty normal','gamerule keep_inventory false',
                        'fill 6 160 2 8 163 4 glass','fill 7 160 3 7 162 3 air',
                        f'gamemode survival {GUEST}',f'spawnpoint {GUEST} -4 160 0',
                        f'tp {GUEST} 7.5 160 3.5',f'experience set {GUEST} 7 levels']:
                op.issue(cmd)
            for slot,item in LOADOUT:
                op.issue(f'item replace entity {GUEST} {slot} with {item}')
            op.settle(.5)
            c.phase('death site',(0,0),SITE)
            c.wait(lambda:c.xp[1]==7 and c.total('iron_sword')==1,'prepared inventory')
            assert not c.op and c.gamemode==0
            note('prepared',c.snapshot())
            c.inputs(9,1,10)
            note('crafting grid and cursor',[c.windows[0][1],c.cursor])
            op.issue('kill '+GUEST)
            c.wait(lambda:c.killed,'death')
            c.settle(.4)
            note('death',[c.killed,c.health[0]])
            n=len(c.teleports)
            c.send(12,var(0))
            c.wait(lambda:c.respawns and len(c.teleports)>n,'respawn')
            c.settle(.8)
            assert c.pos[0]<0 and c.pos[1]>=160,c.pos
            note('before restart',snapshot(c))
        with launch() as (addr,console),closing(Inspector(addr)) as op,closing(Mortal(addr)) as c:
            op.join(console,operator=True)
            op.issue('difficulty normal')
            c.join()
            assert c.pos[0]<0
            note('cold respawn',snapshot(c))
            note('loose items at rejoin',list(c.actors.values()).count('item'))
            note('XP present at rejoin','experience_orb' in c.actors.values())
            op.issue(f'tp {GUEST} 7.5 160 3.5')
            c.wait(lambda:c.pos==SITE,'return to dropped items')
            deadline=monotonic()+5
            while monotonic()<deadline and (c.snapshot()!=EXPECTED or c.xp[2]!=49):
                c.settle(.15)
            c.settle(.6)
            note('recovered',snapshot(c))
        with launch() as (addr,_),closing(Mortal(addr)) as c:
            c.join()
            c.settle(.8)
            note('saved recovery',snapshot(c))
            note('leftover entities',sorted(k for k in c.actors.values() if k in ('item','experience_orb')))
    if args.reference:
        assert out['crafting grid and cursor']==[['coal',4,0],['dirt',5,0]]
        assert out['before restart']==out['cold respawn']==[[],0,[20,20],0],out
        assert out['recovered']==out['saved recovery']==[EXPECTED,49,[20,20],0],out
        assert not out['leftover entities']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
