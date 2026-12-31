#!/usr/bin/env python3
"""Observe negative Creative slots and Survival throws through a second player's pickup."""
from argparse import ArgumentParser
from contextlib import closing
import struct

from bam_blast_loot import Collector
from bam_session import add_arguments, compare, worlds
from protocol import var
from reference import PROBE


GUEST='TossGuest'


def creative_drop(c,kind,count,damage=0):
    # Creative uses SetCreativeModeSlot(-1). Any source-slot edit is separate.
    value=var(damage)
    patch=var(1)+var(0)+var(3)+var(len(value))+value if damage else bytes(2)
    c.send(57,struct.pack('>h',-1)+var(count)+var(c.items[kind])+patch)


def items(c):
    return sorted(row for row in c.windows[0][1:] if row)


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Collector(addr)) as op,closing(Collector(addr)) as c:
        op.join(console,operator=True)
        op.setup()
        c.name=GUEST
        c.join()
        # Give the thrown item a clear flight and a small landing area.
        for ends in ['-1 160 -1 -1 163 2','1 160 -1 1 163 2','0 160 -1 0 163 -1','0 160 2 0 163 2']:
            op.issue('fill '+ends+' glass')
        op.issue('tp '+PROBE+' 0.5 160 1.5')
        op.issue('tp '+GUEST+' 0.5 160 0.5')
        c.phase('thrower',(0,0),(.5,160.,.5))
        op.settle(.4)
        cases=[
            ('creative outside','coal',11,0,0),
            ('creative Q','stone',1,0,5),
            ('creative stack','dirt',6,0,0),
            ('creative tool','iron_pickaxe',1,27,0),
            ('survival Q','coal',1,0,5),
            ('survival stack','stone',6,0,0),
            ('survival outside one','dirt',1,0,5),
            ('survival outside all','dirt',6,0,0),
            ('survival creative packet','coal',1,0,0),
        ]
        for label,kind,n,damage,remain in cases:
            creative=label.startswith('creative')
            denied=label=='survival creative packet'
            op.issue('kill @e[type=item]')
            op.issue('clear '+PROBE)
            op.issue('clear '+GUEST)
            op.issue('gamemode '+('creative' if creative else 'survival')+' '+GUEST)
            op.issue('tp '+GUEST+' 0.5 160 0.5')
            if not denied and label not in ('creative outside','creative tool'):
                op.issue(f'item replace entity {GUEST} inventory.0 with {kind} {n+remain}')
            op.settle(.28)
            c.settle(.2)
            c.send(31,struct.pack('>dddffB',.5,160.,.5,0.,40.,1))
            c.piles.clear()
            op.piles.clear()
            assert not items(op)
            if creative or denied:
                creative_drop(c,kind,n,damage)
                if label=='creative Q':
                    c.set_slot(9,kind,remain)
                elif label=='creative stack':
                    c.send(57,struct.pack('>h',9)+var(0))
                c.inputs((-999,0,0))
            elif 'outside' in label:
                c.inputs(9,(-999,int(bool(remain)),0))
                if remain:
                    c.inputs(9)
            else:
                c.inputs((9,int(not remain),4))
            # Move the sender clear of the pickup radius before the delay expires.
            op.issue('tp '+GUEST+' 4.5 160 0.5')
            op.settle(.4)
            c.settle(.2)
            if op.piles and not denied:
                op.wait(lambda:bool(items(op)),'recipient pickup',5)
            op.settle(.12)
            c.settle(.1)
            result=[sorted(c.piles.values()),sorted(op.piles.values()),items(c),c.cursor,items(op)]
            out[label]=result
            print(label,result,flush=True)
            if args.reference:
                thrown=[] if denied else [[kind,n,damage]]
                remaining=[[kind,remain,damage]] if remain else []
                assert result==[thrown,thrown,remaining,None,thrown],(label,result)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
