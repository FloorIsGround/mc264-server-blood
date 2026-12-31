#!/usr/bin/env python3
"""Fire controlled projectiles through openings to a target on the other side."""
from argparse import ArgumentParser
from contextlib import closing

from anvil import _state
from bam_dimension_exchange import Surveyor
from bam_environment_rules import Listener
from bam_session import add_arguments, compare, worlds
from beichen_dimensions import HOME,NETHER,END


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Listener(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('gamerule random_tick_speed 0')
        c.issue('gamerule projectiles_can_break_blocks true')
        for realm in [HOME,NETHER,END,HOME]:
            if realm!=c.world:
                Surveyor.transfer(c,realm,0,160,0)
            if realm==HOME and out:
                out['home after transfers']=c.state_at(0,161,3)==_state('minecraft:gold_block')
                break
            c.issue('fill -2 159 -1 2 159 5 stone')
            c.issue('fill 0 160 3 0 160 4 end_stone')
            c.issue('setblock 0 161 4 target')
            c.settle(.52)
            for name,state,x,height in [
                ('lower open','stone_slab[type=bottom]',.5,.71),
                ('lower blocked','stone_slab[type=bottom]',.5,.3),
                ('upper open','stone_slab[type=top]',.5,.26),
                ('upper blocked','stone_slab[type=top]',.5,.7),
                ('pot rim','decorated_pot',.02,.5),
                ('pot center','decorated_pot',.5,.5),
                ('post gap','oak_fence',.15,.7),
                ('post center','oak_fence',.5,.7),
                ('closed gap','oak_trapdoor[half=bottom,open=false]',.5,.5),
                ('closed hit','oak_trapdoor[half=bottom,open=false]',.5,.11),
                ('open gap','oak_trapdoor[open=true,facing=west]',.5,.5),
                ('open hit','oak_trapdoor[open=true,facing=west]',.94,.5),
                ('flower','chorus_flower',.5,.5),
                ('air','air',.5,.5),
            ]:
                if realm!=HOME and name not in ('flower','air','pot center','post gap'):
                    continue
                c.issue('setblock 0 161 3 '+state)
                c.settle(.19)
                before=c.blocks.get((0,161,3),0)
                assert state=='air' or before!=0,(realm,name)
                c.hit_states.clear()
                c.issue(f'summon snowball {x} {161+height} 2.65 {{Motion:[0d,0.03d,2d]}}')
                c.settle(.64)
                hit=any(k!=_state('minecraft:target') for k in c.hit_states)
                changed=c.blocks.get((0,161,3),0)!=before
                out[realm+' '+name]=[hit,changed]
                print(realm,name,hit,changed,before,c.blocks.get((0,161,3),0),flush=True)
            if realm==HOME:
                c.issue('setblock 0 161 3 gold_block')
                c.settle(.35)
        assert len(out)==23
    if args.reference:
        for name in ('air','lower open','upper open','pot rim','post gap','closed gap'):
            assert out[HOME+' '+name]==[True,False],name
        # The hit powers the adjacent open trapdoor. When the target
        # resets the door closes, so both the target and shutter change.
        assert out[HOME+' open gap']==[True,True]
        assert out[HOME+' open hit']==[False,False]
        for name in ('pot center','flower'):
            assert out[HOME+' '+name]==[False,True],name
        assert out['home after transfers']
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
