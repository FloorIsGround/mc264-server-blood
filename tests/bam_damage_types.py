#!/usr/bin/env python3
"""Verify damage sources, hit filtering, armor and environmental health through protocol 779."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO

from bam_inventory import Player
from bam_session import add_arguments, compare, worlds
from protocol import read_var
from reference import PROBE


class Patient(Player):
    def __init__(self,addr):
        super().__init__(addr)
        self.hits=[]

    def recv(self):
        kind,data=super().recv()
        if self.state=='play' and kind==26:
            src=BytesIO(data)
            if read_var(src.read)==self.eid:
                self.hits.append(self.tables['minecraft:damage_type'][read_var(src.read)].split(':')[-1])
        return kind,data

    def heal(self):
        self.issue('effect give '+PROBE+' instant_health 1 4 true')
        self.wait(lambda:self.health and self.health[0]==20,'heal')
        self.settle(.18)
        self.hits.clear()

    def hit(self,out,case,kind):
        self.heal()
        self.feedback.clear()
        self.issue(f'damage {PROBE} 4 minecraft:{kind}')
        self.settle(.59)
        row=dict(events=self.hits[:],health=self.health[0])
        print(case,kind,row,flush=True)
        out[case+' '+kind]=row


def exam(args):
    out={}
    with worlds(args) as launch, launch() as (addr,console), closing(Patient(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('difficulty normal')
        c.issue('gamerule natural_health_regeneration false')
        c.issue('gamemode survival '+PROBE)
        c.settle(1.1)
        names=sorted(v.split(':')[-1] for v in c.tables['minecraft:damage_type'])
        assert len(names)==len(set(names))==51
        for name in names:
            c.hit(out,'basic',name)
        for key,kinds in {'fire_damage':['in_fire','on_fire','hot_floor','campfire','fireball','lava','sulfur_cube_hot'],
                          'freeze_damage':['freeze'],'drowning_damage':['drown'],
                          'fall_damage':['fall','ender_pearl','stalagmite','fly_into_wall','falling_block']}.items():
            c.issue('gamerule '+key+' false')
            for kind in kinds:
                c.hit(out,'disabled',kind)
            c.issue('gamerule '+key+' true')
        c.issue('effect give '+PROBE+' fire_resistance 40 0 true')
        for kind in ('hot_floor','campfire','in_fire','lava','fireball','sulfur_cube_hot','cactus'):
            c.hit(out,'fire resistance',kind)
        c.issue('effect clear '+PROBE)
        c.issue('gamemode creative '+PROBE)
        c.settle(.2)
        for kind in ('generic','hot_floor','generic_kill','out_of_world'):
            c.hit(out,'creative',kind)
        c.set_slot(6,'iron_chestplate')
        c.settle(.2)
        c.issue('gamemode survival '+PROBE)
        c.settle(.7)
        for kind in ('hot_floor','campfire','cactus','sweet_berry_bush','fly_into_wall','drown','fireworks',
                     'dry_out','magic','wither_skull','thorns','thrown','falling_anvil','sonic_boom'):
            c.hit(out,'armor',kind)
        c.inputs(1)
        out['armor wear']=c.windows[0][6]
        print('Armor wear',out['armor wear'],flush=True)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
