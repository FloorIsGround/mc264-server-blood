#!/usr/bin/env python3
"""Observe /execute fan-out, limits and all-or-none writes using actual command senders."""
from argparse import ArgumentParser
from contextlib import closing

from anvil import _state
from bam_rule_behaviors import Lab
from bam_session import add_arguments, compare, worlds


POSITIONS=[(0,163,0),(3,163,0),(6,163,0),(3,163,4),(6,163,4)]
CASES=[
    ('as self','as @s','~ ~3 ~'),
    ('at two','at @e[type=cow,tag=cohort]','~ ~3 ~'),
    ('positioned as','positioned as @e[type=cow,tag=cohort]','~ ~3 ~'),
    ('as at self','as @e[type=cow,tag=cohort] at @s','~ ~3 ~'),
    ('pair product','as @e[type=cow,tag=cohort] at @e[type=pig,tag=cohort]','~ ~3 ~'),
    ('pruned','as @e[type=cow,tag=cohort] at @s if entity @s[tag=first] at @e[type=pig,tag=cohort]','~ ~3 ~'),
    ('nested','as @e[type=cow,tag=cohort] run execute at @e[type=pig,tag=cohort]','~ ~3 ~'),
]


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Lab(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        for species,z in [('cow',0),('pig',4)]:
            for x,tag in [(3,'first'),(6,'other')]:
                c.issue(f'summon {species} {x}.5 160 {z}.5 {{NoAI:1b,Tags:["cohort","{tag}"]}}')
        c.wait(lambda:sum(s in ('cow','pig') for s in c.actors.values())>=4,'selector candidates')
        gold=_state('minecraft:gold_block')
        for limit in (1,2,3,4,5,8,0):
            c.issue('gamerule max_command_forks '+str(limit))
            for title,modifiers,at in CASES:
                c.issue('fill 0 163 0 6 163 4 air')
                c.settle(.16)
                assert not any(c.state_at(*pos) for pos in POSITIONS)
                c.feedback.clear()
                c.issue(f'execute {modifiers} run setblock {at} gold_block')
                c.settle(.24)
                label=f'{limit} {title}'
                out[label]=[i for i,pos in enumerate(POSITIONS) if c.state_at(*pos)==gold]
                # Entity iteration order can change. Compare each translated message
                # and target, keeping extra or missing notifications visible.
                out[label+' feedback']=sorted(c.feedback,key=str)
                print(label,out[label],str(c.feedback)[:208],flush=True)
        c.issue('gamerule max_command_forks 65536')
        c.settle()
        if args.reference:
            assert out['8 at two']==[1,2] and out['8 pair product']==[3,4]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
