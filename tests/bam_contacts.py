#!/usr/bin/env python3
"""Walk into real hazards, recording first damage and any residual burn after leaving."""
from argparse import ArgumentParser
from contextlib import closing
import struct

from bam_damage_types import Patient
from bam_session import add_arguments, compare, worlds
from protocol import var
from reference import PROBE


class Walker(Patient):
    def __init__(self,addr):
        super().__init__(addr)
        self.first_health=None

    def recv(self):
        kind,data=super().recv()
        if self.state=='play' and kind==107 and self.first_health is None and self.health[0]<20:
            self.first_health=self.health[0]
        return kind,data

    def warp(self,x,y,z):
        dest=(x+.5,float(y),z+.5)
        n=len(self.teleports)
        self.issue('tp '+PROBE+' '+' '.join(map(str,dest)))
        self.wait(lambda:len(self.teleports)>n and self.pos==dest,('warp',dest))
        self.send(31,struct.pack('>dddffB',*dest,0.,30.,1))
        self.settle(.12)

    def boots(self):
        self.issue('gamemode creative '+PROBE)
        self.settle()
        frost=self.tables['minecraft:enchantment'].index('minecraft:frost_walker')
        value=var(1)+var(frost)+var(1)
        stack=var(1)+var(self.items['leather_boots'])+var(1)+var(0)+var(13)+var(len(value))+value
        self.send(57,struct.pack('>h',8)+stack)
        self.settle()
        self.issue('gamemode survival '+PROBE)
        self.settle()
        self.inputs(1)
        assert self.windows[0][8] and self.windows[0][8][0]=='leather_boots',self.sparse()
        assert self.enchants['leather_boots']['minecraft:frost_walker']==1


CASES=[
    ('hot floor','magma_block','air',160,''),
    ('sneaking','magma_block','air',160,'sneak'),
    ('campfire','obsidian','campfire[lit=true]',160.4375,''),
    ('soul campfire','obsidian','soul_campfire[lit=true]',160.4375,''),
    ('unlit','obsidian','campfire[lit=false]',160.4375,''),
    ('firefly bush','dirt','firefly_bush',160,''),
    ('fire','netherrack','fire',160,''),
    ('soul fire','soul_soil','soul_fire',160,''),
    ('sustained fire','netherrack','fire',160,'long'),
    ('sustained soul fire','soul_soil','soul_fire',160,'long'),
    ('lava','obsidian','lava',160,''),
    ('damage off','magma_block','air',160,'off'),
    ('no burn','netherrack','fire',160,'off'),
    ('resistance','magma_block','air',160,'resist'),
    ('frost on magma','magma_block','air',160,'boots'),
    ('frost on campfire','obsidian','campfire[lit=true]',160.4375,'boots'),
    ('frost on fire','netherrack','fire',160,'boots'),
]


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Walker(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('difficulty normal')
        c.issue('gamerule natural_health_regeneration false')
        c.issue('gamerule fire_spread_radius_around_player 0')
        c.issue('weather clear')
        c.issue('time set noon')
        c.issue('fill 3 160 1 5 160 3 obsidian')
        c.issue('fill 0 160 3 2 160 5 obsidian')
        c.issue('setblock 1 160 4 water')
        c.issue('gamemode survival '+PROBE)
        c.settle(.65)
        boots=False
        for name,support,occupant,y,shield in CASES:
            c.send(43,bytes(1))
            c.warp(1,160,4)
            c.warp(0,160,0)
            c.issue('effect clear '+PROBE)
            c.issue('setblock 4 160 2 air')
            c.issue('setblock 4 159 2 '+support)
            if occupant!='air':
                c.issue('setblock 4 160 2 '+occupant)
            c.issue('gamerule fire_damage '+str(shield!='off').lower())
            if shield=='resist':
                c.issue('effect give '+PROBE+' fire_resistance 12 0 true')
            if shield=='boots' and not boots:
                c.boots()
                boots=True
            c.settle(.4)
            c.heal()
            c.first_health=None
            if shield=='sneak':
                c.send(43,bytes([32]))
                c.settle(.15)
            c.warp(4,y,2)
            c.settle(1.62 if shield=='long' else .52)
            initial=c.hits[:1]
            c.warp(0,160,0)
            c.hits.clear()
            c.settle(1.84)
            row=dict(first=initial,health=c.first_health,burn='on_fire' in c.hits)
            out[name]=row
            print(name,row,flush=True)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
