#!/usr/bin/env python3
"""Compare selective moves, legal overlap and independent copies of loaded block entities."""
from argparse import ArgumentParser
from contextlib import closing

from anvil import _state
from bam_command_blocks import fields
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from reference import PROBE


def act(c,cmd):
    c.feedback.clear()
    c.issue(cmd)
    c.settle(.21)


def line(c,row):
    return [c.state_at(x,160,row) for x in range(-3,5)]


def barrel(item,count):
    return 'barrel{Items:[{Slot:1b,id:"minecraft:'+item+'",count:'+str(count)+'}]}'


def contents(c,at):
    data=c.query(at)
    if data is None:
        return None
    return sorted([row.get('Slot'),row.get('id'),row.get('count')] for row in data.get('Items',[]))


def overlapping(c,out):
    for i,mode in enumerate(['normal','force','move']):
        z=i+3
        for x,kind in [(-2,'stone'),(-1,'iron_block'),(0,'gold_block')]:
            act(c,f'setblock {x} 160 {z} {kind}')
        act(c,f'clone -2 160 {z} 0 160 {z} -1 160 {z} replace {mode}')
        out[mode]=line(c,z)
        print(mode,out[mode],flush=True)
    act(c,'setblock -3 160 7 stone')
    act(c,'setblock -2 160 7 gold_block')
    act(c,'setblock -1 160 7 stone')
    act(c,'fill 1 160 7 3 160 7 emerald_block')
    act(c,'clone -3 160 7 -1 160 7 1 160 7 filtered stone move')
    out['filtered']=line(c,7)
    act(c,'setblock -3 160 8 stone')
    act(c,'setblock -1 160 8 gold_block')
    act(c,'fill 1 160 8 3 160 8 emerald_block')
    act(c,'clone -3 160 8 -1 160 8 1 160 8 masked normal')
    out['masked']=line(c,8)
    if c.state_at(-2,160,7)==0:
        print('filtered move removed a skipped block',flush=True)


def records(c,out):
    act(c,'setblock -1 160 2 '+barrel('apple',3))
    act(c,'setblock 2 160 2 '+barrel('diamond',1))
    act(c,'clone -1 160 2 -1 160 2 2 160 2')
    out['overwrite']=contents(c,(2,160,2))
    act(c,'item replace block -1 160 2 container.1 with iron_ingot 2')
    out['independent']=[contents(c,(x,160,2)) for x in (-1,2)]
    act(c,'clone 2 160 2 2 160 2 3 160 2 replace move')
    out['move data']=[contents(c,(x,160,2)) for x in (2,3)]
    act(c,'setblock -1 160 6 command_block{Command:"setblock ~ ~1 ~ gold_block"}')
    act(c,'clone -1 160 6 -1 160 6 2 160 6')
    out['program']=fields(c.query((2,160,6)))
    act(c,'setblock 2 159 6 redstone_block')
    out['new origin']=[c.state_at(x,161,6) for x in (-1,2)]
    print('clone',out['overwrite'],out['move data'],out['new origin'],flush=True)


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Inspector(addr)) as c:
            c.join(console,operator=True)
            c.setup()
            overlapping(c,out)
            records(c,out)
        with launch() as (addr,console),closing(Inspector(addr)) as c:
            c.join(console,operator=True)
            c.issue('tp '+PROBE+' 0.5 160 0.5')
            c.send(13)
            c.phase('warp',(0,0),(.5,160.,.5))
            out['saved items']=[contents(c,(x,160,2)) for x in (-1,2,3)]
            out['saved selections']=[line(c,z) for z in (3,4,5,7,8)]
            out['saved command']=fields(c.query((2,160,6)))
            if args.reference:
                assert out['overwrite']==[[1,'minecraft:apple',3]]
                assert out['move data']==[None,out['overwrite']]
                assert out['filtered'][1]==_state('minecraft:gold_block')
                assert out['new origin']==[0,_state('minecraft:gold_block')]
                assert out['normal']!=out['force']!=out['move']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
