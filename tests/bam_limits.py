#!/usr/bin/env python3
"""Compare persisted edit limits on ordinary, cloned and biome blocks."""
from argparse import ArgumentParser
from contextlib import closing
from anvil import _state
from bam_inventory import Player
from bam_session import add_arguments, compare, worlds
from bam_rules import query
from reference import PROBE


def edits(c,out,key,limit):
    for n in (4,5):
        z=2 if n==4 else 4
        for action,cmd in (
            ('fill',f'fill 2 160 {z} {1+n} 160 {z} emerald_block'),
            ('clone',f'clone 2 159 {z} {1+n} 159 {z} 2 161 {z}'),
            ('fillbiome',f'fillbiome 2 160 {z} {1+n} 160 {z} minecraft:the_void'),
        ):
            mark=len(c.packets)
            c.feedback.clear()
            c.issue(cmd)
            c.wait(lambda:bool(c.feedback),cmd)
            c.settle(.2)
            if action=='fillbiome':
                changed=14 in c.packets[mark:]
            else:
                h,want=(160,'emerald_block') if action=='fill' else (161,'obsidian')
                values=[c.state_at(x,h,z) for x in range(2,2+n)]
                assert len(set(values))==1,(cmd,values)
                changed=values[0]==_state('minecraft:'+want)
            print(action,n,changed,str(c.feedback[-1])[:158],flush=True)
            out[f'{key} {action} {n}']=changed
            if limit is not None:
                assert changed==(n<=limit),(cmd,changed,c.feedback[-1])


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Player(addr)) as c:
            c.join(console,operator=True)
            c.setup()
            c.issue('gamerule max_block_modifications 4')
            c.issue('gamerule max_snow_accumulation_height 0')
            c.issue('gamerule limited_crafting true')
            c.issue('recipe take '+PROBE+' minecraft:oak_planks')
            c.settle(.4)
        with launch() as (addr,console),closing(Player(addr)) as c:
            c.join(console,operator=True)
            c.issue('tp '+PROBE+' 0.5 160 0.5')
            c.send(13)
            c.phase('warp',(0,0),(.5,160.,.5))
            c.settle(.5)
            out['loaded']=query(c,['max_block_modifications','max_snow_accumulation_height','limited_crafting'])
            edits(c,out,'saved',4 if args.reference else None)
            c.issue('gamerule max_block_modifications 5')
            c.settle()
            for cmd in ('fill 2 160 2 5 160 2 air','fill 2 161 2 5 161 2 air',
                        'fillbiome 2 160 2 5 160 2 minecraft:plains'):
                c.issue(cmd)
            c.settle(.35)
            edits(c,out,'raised',5 if args.reference else None)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
