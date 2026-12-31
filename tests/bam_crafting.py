#!/usr/bin/env python3
"""Test known and unknown recipes in both player crafting grids on two servers."""
from argparse import ArgumentParser
from contextlib import closing

from bam_inventory import Player
from bam_session import add_arguments, compare, worlds
from reference import PROBE


def trial(c,table,known,limited,quick):
    name=f"{3 if table else 2}x{3 if table else 2} known={known} limited={limited} quick={quick}"
    c.issue('clear '+PROBE)
    c.issue('gamemode creative '+PROBE)
    c.settle()
    c.set_slot(36,'oak_log',2)
    c.settle()
    c.issue('gamemode survival '+PROBE)
    c.issue('gamerule limited_crafting '+str(limited).lower())
    c.issue('recipe '+('give' if known else 'take')+' '+PROBE+' minecraft:oak_planks')
    c.settle(.3)
    if table:
        c.open((2,160,0))
        assert len(c.windows[c.menu])==46
    first=37 if table else 36
    c.inputs(first,1)
    before=c.sparse()
    assert c.windows[c.menu][1] and c.windows[c.menu][1][:2]==['oak_log',2],(name,before)
    c.inputs((0,0,1 if quick else 0))
    after=c.sparse()
    print(name,before,after,flush=True)
    c.close_menu()
    return name,dict(before=before,after=after)


def edge(c,table,case):
    name=f"{'3x3' if table else '2x2'} {case}"
    c.issue('clear '+PROBE)
    c.issue('gamemode creative '+PROBE)
    c.settle()
    if case=='repair':
        c.set_slot(36,'wooden_pickaxe',1,45)
        c.set_slot(37,'wooden_pickaxe',1,47)
    else:
        if case=='full':
            for i in range(9,45):
                if i!=36:
                    c.set_slot(i,'stone',64)
        c.set_slot(36,'oak_log',2)
    c.settle()
    c.issue('gamemode survival '+PROBE)
    c.issue('gamerule limited_crafting '+str(case=='repair').lower())
    c.settle()
    if table:
        c.open((2,160,0))
    first=37 if table else 36
    if case=='full':
        c.inputs(first,(1,1,0),first)
        assert sum(bool(v) for v in c.windows[c.menu][-36:] if v)>=35
    elif case=='repair':
        c.inputs(first,1,first+1,2)
    else:
        c.inputs(first,1)
    before=c.sparse()
    assert c.windows[c.menu][1],(name,before)
    button,mode={'full':(0,1),'repair':(0,0),'hotbar':(4,2),'offhand':(40,2),
                 'throw':(0,4),'throw all':(1,4)}[case]
    c.inputs((0,button,mode))
    after=c.sparse()
    if case=='full':
        for view in (before,after):
            assert sum(v[1]=='stone' and v[2]==64 for v in view['items'])==35
            view['items']=[v for v in view['items'] if v[1]!='stone']
    print(name,before,after,flush=True)
    c.close_menu()
    c.issue('kill @e[type=minecraft:item]')
    c.settle()
    return name,dict(before=before,after=after)


def exam(args):
    out={}
    with worlds(args) as launch, launch() as (addr,console),closing(Player(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('setblock 2 160 0 crafting_table')
        c.settle()
        for table in (False,True):
            for known,limited in [(False,True),(True,True),(False,False)]:
                for quick in (False,True):
                    name,result=trial(c,table,known,limited,quick)
                    out[name]=result
            for case in ('full','repair','hotbar','offhand','throw','throw all'):
                name,result=edge(c,table,case)
                out[name]=result
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
