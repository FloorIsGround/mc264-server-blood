#!/usr/bin/env python3
"""Observe command block scheduling, NBT edits, permission levels and nested execution."""
from argparse import ArgumentParser
from contextlib import closing

from anvil import _state
from bam_command_blocks import edit, fields, inspect, lamp, put
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector


def circuit(c,out):
    plan=[(2,160,4),(3,160,4),(3,160,5),(4,160,5)]
    for i,(pos,facing) in enumerate(zip(plan,['east','south','east','south'])):
        put(c,pos,('chain_' if i else '')+f'command_block[facing={facing}]')
        edit(c,pos,'setblock ~ ~1 ~ lapis_block',mode=0 if i else 2,automatic=i>0)
    for limit in [8,1,2,3,0]:
        c.issue(f'gamerule max_command_sequence_length {limit}')
        c.settle()
        c.issue('fill 2 161 4 4 161 5 air')
        c.settle()
        assert not any(lamp(c,q) for q in plan), ('reset failed',limit)
        put(c,(2,159,4),'redstone_block')
        key='links '+str(limit)
        out[key]=[lamp(c,q) for q in plan]
        print(key,out[key],flush=True)
        put(c,(2,159,4),'obsidian')
    c.issue('gamerule max_command_sequence_length 65536')
    c.settle()


def programmed(c,out):
    pos=(4,160,1)
    put(c,pos,'command_block{auto:1b,Command:"setblock ~ ~1 ~ diamond_block"}')
    out['placed auto']=lamp(c,pos)
    inspect(c,out,'placed metadata',pos)
    put(c,(4,161,1),'air')
    c.issue('data merge block 4 160 1 {auto:0b,Command:"setblock ~ ~1 ~ copper_block"}')
    c.settle(.25)
    c.issue('data merge block 4 160 1 {auto:1b}')
    c.settle(.4)
    out['enabled auto']=lamp(c,pos)
    inspect(c,out,'enabled metadata',pos)
    put(c,(4,161,1),'air')
    c.issue('data merge block 4 160 1 {Command:"setblock ~ ~1 ~ gold_block"}')
    c.settle(.3)
    out['same auto']=lamp(c,pos)
    pos=(4,160,2)
    put(c,pos,'command_block{auto:1b,Command:"setblock ~ ~ ~ emerald_block"}')
    out['self replaced']=[c.state_at(*pos),c.query(pos) is None]
    pos=(4,160,3)
    put(c,pos,'command_block')
    edit(c,pos,'save-all',automatic=True)
    denied=fields(c.query(pos))
    out['permission']=[denied['SuccessCount'],denied['output']]
    print('Automatic',out['placed auto'],out['enabled auto'],out['same auto'],
          out['self replaced'],out['permission'],flush=True)


def selectors(c,out):
    for x in [3,5]:
        c.issue(f'summon cow {x}.5 160 -1.5 {{NoAI:1b,Tags:["testgroup"]}}')
    c.settle(.5)
    pos=(3,160,-1)
    put(c,pos,'command_block')
    for name,cmd in [('at both','execute at @e[type=cow,tag=testgroup] run setblock ~ ~2 ~ gold_block'),
                     ('at one','execute at @e[type=cow,tag=testgroup,limit=1] run setblock ~ ~2 ~ diamond_block'),
                     ('missing','execute at @e[type=cow,tag=absent] run setblock ~ ~2 ~ diamond_block'),
                     ('pass','execute if entity @e[type=cow,tag=testgroup]'),
                     ('fail','execute unless entity @e[type=cow,tag=testgroup]'),
                     ('nested denied','execute as @p run save-all')]:
        edit(c,pos,cmd)
        put(c,(3,159,-1),'redstone_block')
        c.settle(.2)
        found=c.query(pos)
        out[name]=[found.get('SuccessCount'),sorted(c.state_at(x,162,-2) for x in (3,5))]
        print(name,out[name],flush=True)
        put(c,(3,159,-1),'obsidian')


def exam(args):
    out={}
    with worlds(args) as launch, launch() as (addr,console), closing(Inspector(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        programmed(c,out)
        selectors(c,out)
        circuit(c,out)
        if args.reference:
            assert all(out['links 8']) and out['placed auto']==_state('minecraft:diamond_block')
            assert out['permission'][0]==out['nested denied'][0]==0
            assert out['at both'][0]==2
            for limit in [0,1,2,3,8]:
                assert sum(bool(v) for v in out[f'links {limit}'])==min(4,limit+1)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
