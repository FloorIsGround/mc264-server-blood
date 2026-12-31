#!/usr/bin/env python3
"""Check uncredited kills and precipitation against a reloaded, cold test surface."""
from argparse import ArgumentParser
from contextlib import closing
from anvil import _state
from bam_rule_behaviors import Lab
from bam_rules import query
from bam_session import add_arguments, compare, worlds
from reference import PROBE


SNOW={0:0,**{_state({'id':'minecraft:snow','properties':{'layers':str(i)}}):i for i in range(1,9)}}
LANES=[0,1,2,7]


def uncredited(c,out):
    c.issue('difficulty normal')
    c.settle()
    for mobs,vehicles in [(False,True),(True,False),(True,True),(False,False)]:
        tag=f'command mob={mobs} entity={vehicles}'
        c.issue('kill @e[type=item]')
        c.issue('gamerule mob_drops '+str(mobs).lower())
        c.issue('gamerule entity_drops '+str(vehicles).lower())
        c.settle()
        c.clear()
        c.issue('summon cow 3.5 160 0.5 {NoAI:1b}')
        c.wait(lambda:'cow' in c.actors.values(),'cow')
        eid=next(i for i,v in c.actors.items() if v=='cow')
        c.issue('kill @e[type=cow]')
        c.wait(lambda:eid in c.dead,'killed')
        c.settle(1.2)
        out[tag]=['item' in c.actors.values(),'experience_orb' in c.actors.values()]
        print(tag,out[tag],flush=True)
    c.issue('summon slime 3.5 160 0.5 {Size:0,NoAI:1b}')
    c.wait(lambda:'slime' in c.actors.values(),'slime')
    slime=next(i for i,v in c.actors.items() if v=='slime')
    c.issue('kill @e[type=slime]')
    c.settle(1.3)
    out['slime death']=slime in c.dead
    c.issue('gamerule mob_drops true')
    c.issue('gamerule entity_drops true')


def reset(c):
    c.issue('fill -16 165 -16 15 166 15 air')
    for k,depth in enumerate(LANES):
        x0=-16+k*8
        if depth:
            c.issue(f'fill {x0} 165 -16 {x0+7} 165 15 snow[layers={depth}]')
    c.settle(.6)


def depths(c):
    def observed(x,y,z):
        # Cache a stationary column's initial palette, then follow block updates.
        if (x,y,z) not in c.blocks:
            c.blocks[x,y,z]=c.state_at(x,y,z)
        return c.blocks[x,y,z]
    lanes=[[] for _ in LANES]
    for x in range(-16,16):
        for z in range(-16,16):
            state=observed(x,165,z)
            lanes[(x+16)//8].append(SNOW[state])
            assert observed(x,166,z)==0,('stacked snow',x,z)
    return lanes


def snow(c,out,key,cap):
    reset(c)
    before=depths(c)
    assert all(set(l)=={base} for l,base in zip(before,LANES)),[set(l) for l in before]
    c.issue('gamerule random_tick_speed 24')
    c.settle(4.4)
    c.issue('gamerule random_tick_speed 0')
    c.settle(.5)
    after=depths(c)
    counts=[sum(n>d for n in record) for d,record in zip(LANES,after)]
    row=[any(n<d or n>max(d,cap) for n in record) for d,record in zip(LANES,after)]
    print('Snow cap',cap,'increased',counts,'violations',row,flush=True)
    out[key]=dict(increased=[n>0 for n in counts],violations=row)


def exam(args):
    out={}
    with worlds(args) as launch:
        with launch() as (addr,console),closing(Lab(addr)) as c:
            c.join(console,operator=True)
            c.setup()
            uncredited(c,out)
            c.issue('gamerule random_tick_speed 0')
            c.issue('gamerule max_snow_accumulation_height 2')
            c.issue('fill -16 164 -16 15 164 15 obsidian')
            c.issue('fillbiome -22 158 -22 21 172 21 snowy_plains')
            c.settle(.8)
        with launch() as (addr,console),closing(Lab(addr)) as c:
            c.join(console,operator=True)
            c.issue(f'tp {PROBE} 0.5 169 0.5')
            c.send(13)
            c.phase('warp',(0,0),(.5,169.,.5))
            out['loaded']=query(c,['random_tick_speed','max_snow_accumulation_height'])
            c.issue('weather rain')
            c.settle(.8)
            for cap in (2,0,1,8):
                if cap!=2:
                    c.issue(f'gamerule max_snow_accumulation_height {cap}')
                key='snow '+str(cap)
                snow(c,out,key,cap)
                if args.reference:
                    assert out[key]==dict(increased=[x<cap for x in LANES],violations=[False]*4)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
