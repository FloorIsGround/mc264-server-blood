#!/usr/bin/env python3
"""Record where a Survival guest receives items from the ground and the give command."""
from argparse import ArgumentParser
from contextlib import closing
import struct

from bam_inventory import Player
from bam_session import add_arguments,compare,worlds
from bam_tag_queries import Inspector
from reference import PROBE


GUEST='CarryDemo'
ORE='raw_copper'


def slot(i):
    if i==45:
        return 'weapon.offhand'
    if 36<=i<45:
        return 'hotbar.'+str(i-36)
    assert 9<=i<=35
    return 'inventory.'+str(i-9)


def record(c):
    return [[i,*v] for i,v in enumerate(c.windows[0]) if v]


def run(op,c,kind,held,initial,count,path):
    op.issue('clear '+GUEST)
    for i,n in initial.items():
        name=kind if n>0 else 'stone'
        op.issue(f'item replace entity {GUEST} {slot(i)} with {name} {abs(n)}')
    op.settle(.28)
    c.choose(held)
    c.settle(.21)
    expected=sorted([i,kind if n>0 else 'stone',abs(n),0] for i,n in initial.items())
    assert record(c)==expected,(record(c),expected,op.feedback[-2:])
    if path=='floor':
        op.issue('summon item 0.5 160.2 0.5 {PickupDelay:0s,Item:{id:"minecraft:'+kind+'",count:'+str(count)+'}}')
    else:
        op.issue(f'give {GUEST} {kind} {count}')
    target=sum(abs(n) for n in initial.values())+count
    c.wait(lambda:sum(row[2] for row in record(c))>=target,'pickup',5)
    c.settle(.18)
    values=record(c)
    assert sum(row[2] for row in values)==target,(values,target)
    return values


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Inspector(addr)) as op:
            op.join(console,operator=True)
            op.setup()
            op.issue(f'tp {PROBE} 5.5 160 0.5')
            op.settle(.3)
            with closing(Player(addr)) as c:
                c.name=GUEST
                c.join()
                op.issue('gamemode survival '+GUEST)
                op.issue('tp '+GUEST+' 0.5 160 0.5')
                c.phase('bag',(0,0),(.5,160.,.5))
                c.send(31,struct.pack('>dddffB',.5,160.,.5,-90.,0.,1))
                c.settle(.38)
                assert c.gamemode==0 and c.op==0
                for path in ('give','floor'):
                    for key,held,stacks,amount in [
                        ('empty',7,{},3),
                        ('empty first',1,{36:-1,38:-1},2),
                        ('main',2,{9:2},3),
                        ('last',5,{35:63},1),
                        ('later hotbar',0,{42:4},6),
                        ('offhand only',4,{45:5},2),
                        ('prefer held',5,{9:1,36:2,41:2,45:1},4),
                        ('prefer offhand',5,{9:1,36:2,45:1},4),
                        ('prefer bar',7,{10:4,42:10},8),
                        ('spread',5,{9:63,36:62,41:63,45:63},10),
                        ('whole bar',8,{i:-1 for i in range(36,45)},1),
                        ('blocked held',3,{9:62,39:-1,41:64,45:64},2),
                        ('small stacks',6,{9:13,42:13,45:15},16),
                    ]:
                        item='egg' if key=='small stacks' else ORE
                        label=path+' '+key
                        out[label]=run(op,c,item,held,stacks,amount,path)
                        print(label,out[label],flush=True)
                out['before close']=record(c)
            op.settle(.5)
        with launch() as (addr,_),closing(Player(addr)) as c:
            c.name=GUEST
            c.join()
            c.settle(.26)
            out['restart']=record(c)
    if args.reference:
        assert out['give main']==out['floor main']==[[9,ORE,5,0]]
        assert out['give offhand only']==out['floor offhand only']==[[45,ORE,7,0]]
        assert out['before close']==out['restart']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
