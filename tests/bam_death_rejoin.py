#!/usr/bin/env python3
"""Disconnect at the death screen, then respawn once in the same or a new process."""
from argparse import ArgumentParser
from contextlib import closing

from bam_hardcore import GUEST, Mortal
from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from protocol import var
from reference import PROBE


def dead_login(c):
    # A dead Java player can have a valid Play session without a chunk
    # window. Wait for the actual respawn prerequisites.
    c.login()
    c.wait(lambda:c.teleports and c.health is not None and 0 in c.windows,'dead login')


def observe(out,c,stage):
    c.settle(.65)
    assert not c.op
    # Ignore the random scattering of a new world spawn. Forced spawn
    # and the death site use different blocks on the same platform.
    out[stage]=[c.health[0],c.gamemode,c.respawns,c.snapshot(),round(c.pos[0],1)]
    print(stage,out[stage],flush=True)


def respawn(out,c,stage):
    c.send(12,var(0))
    observe(out,c,stage)
    c.send(12,var(0))
    observe(out,c,stage+' duplicate')


def exam(args):
    out={}
    for hardcore in (False,True):
        name='Hardcore' if hardcore else 'Survival'
        with worlds(args,hardcore=hardcore) as launch:
            with launch() as (addr,console),closing(Inspector(addr)) as op:
                op.join(console,operator=True)
                if hardcore:
                    op.issue('gamemode creative '+PROBE)
                op.setup()
                with closing(Mortal(addr)) as c:
                    c.join()
                    for cmd in ['gamerule keep_inventory true',f'gamemode survival {GUEST}',
                                f'spawnpoint {GUEST} 0 160 0',f'tp {GUEST} 5.5 160 0.5',
                                f'item replace entity {GUEST} weapon.mainhand with apple 3']:
                        op.issue(cmd)
                    c.phase('site',(0,0),(5.5,160.,.5))
                    c.wait(lambda:c.total('apple')==3 and c.gamemode==0,'initial inventory')
                    op.issue('kill '+GUEST)
                    c.wait(lambda:c.killed,'death')
                    observe(out,c,'death '+name)
                op.settle(.55)
                with closing(Mortal(addr)) as warm:
                    dead_login(warm)
                    observe(out,warm,'warm '+name)
                    if not hardcore:
                        respawn(out,warm,'respawn warm '+name)
                        kills=warm.killed
                        op.issue('kill '+GUEST)
                        warm.wait(lambda:warm.killed>kills,'second death')
                        warm.settle(.5)
                op.settle(.5)
            with launch() as (addr,_),closing(Mortal(addr)) as cold:
                dead_login(cold)
                observe(out,cold,'cold '+name)
                respawn(out,cold,'respawn cold '+name)
    if args.reference:
        apples=[['apple',3,0]]
        for mode in ('Survival','Hardcore'):
            assert out['death '+mode]==out['warm '+mode]==[0,0,0,apples,5.5]
            assert out['cold '+mode]==[0,0,0,apples,5.5 if mode=='Hardcore' else .5]
        for code in ('warm Survival','cold Survival','cold Hardcore'):
            target=3 if code=='cold Hardcore' else 0
            assert out['respawn '+code]==out['respawn '+code+' duplicate']==[20,target,1,apples,.5]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
