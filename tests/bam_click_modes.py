#!/usr/bin/env python3
"""Run every vanilla inventory click family through the server's authoritative inventory."""
from argparse import ArgumentParser
from contextlib import closing
from copy import deepcopy
from collections import Counter

from bam_inventory import Player
from bam_session import add_arguments,compare,worlds
from reference import PROBE


def inventory(c):
    view=deepcopy(c.sparse())
    counts=Counter()
    for i,name,n,damage in view['items']:
        if i!=0:
            counts[name,damage]+=n
    if c.cursor:
        name,n,damage=c.cursor
        counts[name,damage]+=n
    view['counts']=[[name,n,d] for (name,d),n in sorted(counts.items())]
    return view


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Player(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('gamerule random_tick_speed 0')
        def observe(key,*steps):
            c.inputs(*steps)
            view=inventory(c)
            out[key]=view
            print(key,view,flush=True)
            return view
        def reset(key,*slots,creative=False):
            if c.cursor:
                c.inputs(35)
            c.issue('gamemode creative '+PROBE)
            c.issue('clear '+PROBE)
            c.issue('kill @e[type=minecraft:item]')
            c.wait(lambda:c.gamemode==1 or c.gamemode is None,'creative')
            c.settle(.2)
            for slot,kind,count,*damage in slots:
                c.set_slot(slot,kind,count,*damage)
            c.settle(.16)
            if not creative:
                c.issue('gamemode survival '+PROBE)
                c.wait(lambda:c.gamemode==0,'survival')
            setup=observe(key+' setup',(-999,0,0))
            if args.reference:
                assert setup['items']==[[i,k,n,d[0] if d else 0] for i,k,n,*d in slots],(key,slots,setup)
            return setup['counts']
        def conserved(key,base,*steps):
            view=observe(key,*steps)
            if args.reference:
                assert view['counts']==base,(key,view,base)
        source=reset('split',(9,'stone',17),(10,'stone',61),(11,'coal',7))
        for label,click in [
            ('right half',(9,1,0)),('right add one',(10,1,0)),('overflow',10),('swap cursor',11),
            ('right empty',(12,1,0)),('store',13),('shift main',(9,0,1)),('shift bar',(36,0,1)),
            ('bar swap',(12,5,2)),('offhand send',(13,40,2)),('offhand swap',(11,40,2)),
        ]:
            conserved(label,source,click)
        source=reset('drag',(9,'stone',17),(10,'stone',62))
        conserved('left drag',source,9,(-999,0,5),(10,1,5),(11,1,5),(12,1,5),(-999,2,5))
        conserved('store rest',source,13)
        conserved('right drag',source,11,(-999,4,5),(14,5,5),(15,5,5),(16,5,5),(-999,6,5))
        conserved('finish right',source,17)
        conserved('single drag',source,12,(-999,0,5),(18,1,5),(-999,2,5))
        source=reset('collect',(9,'stone',30),(10,'stone',40),(11,'stone',64),(12,'coal',15))
        conserved('double forward',source,9,(9,0,6))
        conserved('stash collected',source,13)
        conserved('double reverse',source,10,(10,1,6))
        source=reset('gear',(9,'iron_helmet',1,7),(10,'iron_pickaxe',1,37),(11,'stone',8))
        conserved('equip armor',source,(9,0,1))
        conserved('nonarmor denied',source,11,5)
        conserved('put back',source,11)
        conserved('armor back',source,(5,0,1))
        conserved('survival clone denied',source,(10,2,3))
        conserved('tool offhand',source,(10,40,2))
        reset('creative',(9,'dirt',3),(10,'iron_pickaxe',1,12),creative=True)
        observe('creative clone',(9,2,3))
        observe('creative drag',(-999,8,5),(11,9,5),(12,9,5),(-999,10,5))
        observe('discard clone',13)
        observe('clone tool',(10,2,3))
        reset('throw',(9,'coal',12),(10,'dirt',4))
        observe('drop one',(9,0,4))
        observe('drop stack',(10,1,4))
        observe('cursor drop one',9,(-999,1,0))
        observe('cursor drop all',(-999,0,0))
        if args.reference:
            assert out['right half']['cursor'][1]==9
            assert out['double forward']['cursor'][1]==64
            assert out['creative clone']['cursor'][1]==64
            assert out['drop one']['counts']==[['coal',11,0],['dirt',4,0]]
            assert not out['cursor drop all']['counts']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
