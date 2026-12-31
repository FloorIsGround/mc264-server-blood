#!/usr/bin/env python3
"""Link shape checks for command placement, explicit properties and neighbor changes."""
from argparse import ArgumentParser
from contextlib import closing

from bam_rule_behaviors import Lab
from bam_session import add_arguments,compare,worlds


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Lab(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('gamerule random_tick_speed 0')
        for name in ('oak_fence','nether_brick_fence','iron_bars','glass_pane','orange_stained_glass_pane','cobblestone_wall'):
            c.issue('fill -3 161 1 3 163 5 air')
            c.issue('setblock 0 161 4 stone')
            c.issue('setblock 1 161 3 stone')
            c.issue('setblock 0 161 3 '+name)
            c.settle(.39)
            out[name+' corner']=c.state_at(0,161,3)
            c.issue('setblock 0 161 4 air')
            c.settle(.29)
            out[name+' neighbor removed']=c.state_at(0,161,3)
            c.issue('setblock 0 161 3 air')
            c.issue('setblock 0 161 4 stone')
            prop='south=none,north=tall' if name.endswith('_wall') else 'south=false,north=true'
            c.issue(f'setblock 0 161 3 {name}[{prop}]')
            c.settle(.39)
            out[name+' explicit']=c.state_at(0,161,3)
            c.issue('fill -3 161 1 3 163 5 air')
            c.issue('setblock -3 161 3 stone')
            c.issue('fill -2 161 3 2 161 3 '+name)
            c.settle(.42)
            out[name+' row']=[c.state_at(x,161,3) for x in range(-2,3)]
            print(name,[v for k,v in out.items() if k.startswith(name+' ')],flush=True)
        c.issue('fill -3 161 1 3 163 5 air')
        c.issue('setblock 0 161 2 oak_fence_gate[facing=east]')
        c.issue('setblock -1 161 3 birch_fence')
        c.issue('setblock 1 161 3 nether_brick_fence')
        c.issue('setblock 0 161 3 oak_fence')
        c.settle(.4)
        out['gate and mixed fences']=[c.state_at(x,161,3) for x in (-1,0,1)]
        c.issue('fill -3 161 1 3 163 5 air')
        c.issue('fill -2 162 3 2 162 3 stone')
        c.issue('fill -2 161 3 2 161 3 stone_brick_wall')
        c.settle(.45)
        out['wall below roof']=[c.state_at(x,161,3) for x in range(-2,3)]
        if args.reference:
            assert len(out)==26
            for name in ('oak_fence','glass_pane','cobblestone_wall'):
                assert len({out[name+' '+key] for key in ('corner','neighbor removed','explicit')})==3
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
