#!/usr/bin/env python3
"""Exercise portal collision, live rule changes and actual ender pearl ownership."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from time import monotonic
import struct

from bam_inventory import Player
from bam_session import add_arguments, compare, worlds
from beichen_arrival import Arrival
from beichen_dimensions import HOME, NETHER
from beichen_portals import portal_frame
from protocol import read_var, unvar, var
from reference import PROBE


class Gate(Player):
    def __init__(self,addr,name=PROBE):
        super().__init__(addr)
        self.name=name
        self.world=HOME
        self.readiness=Arrival()
        self.loading=False
        self.reissue=set()
        self.transitions=[]
        self.removed=set()
        self.pearl=None
        self.seen={}
        self.live=set()
        self.sock.settimeout(70)

    def recv(self):
        kind,data=super().recv()
        if self.state!='play':
            return kind,data
        if kind==85:
            idx,tail=unvar(data)
            n,tail=unvar(tail)
            world=tail[:n].decode()
            assert self.tables['minecraft:dimension_type'][idx]==world
            self.transitions.append((world,monotonic()))
            if world!=self.world:
                assert self.batch is None
                self.world=world
                self.loaded.clear()
                self.reissue.clear()
                self.blocks.clear()
                self.center=self.pos=None
                self.loading=True
            else:
                self.reissue=set(self.loaded)
                self.send(44)
        if self.loading:
            self.readiness.packet(kind,data)
        if self.reissue and kind in (39,47):
            first,second=struct.unpack_from('>ii',data)
            key=(second,first) if kind==39 else (first,second)
            if key in self.reissue:
                self.reissue.remove(key)
                if kind==47:
                    self.loaded.pop(key,None)
        if kind==79:
            src=BytesIO(data)
            vanished={read_var(src.read) for _ in range(read_var(src.read))}
            self.removed.update(vanished)
            self.live.difference_update(vanished)
        if kind==1:
            src=BytesIO(data)
            eid=read_var(src.read)
            src.read(16)
            if self.types[read_var(src.read)]=='ender_pearl':
                self.pearl=eid
                self.seen[eid]=self.seen.get(eid,0)+1
                self.live.add(eid)
        return kind,data

    def observe(self):
        kind=super().observe()
        if self.loading and self.readiness.pending is None and self.batch is None and self.center in self.loaded:
            self.send(44)
            self.loading=False
        return kind

    def warp(self,x,y,z):
        self.issue(f'tp {PROBE} {x} {y} {z}')
        self.wait(lambda:self.pos==(x,y,z),'outside portal')
        self.settle(.2)

    def frame(self):
        self.issue('fill 5 151 5 13 151 13 obsidian')
        self.issue('fill 5 152 5 13 156 13 air')
        self.warp(6.5,152.,6.5)
        for cmd in portal_frame('nether-x'):
            self.issue(cmd)
        self.settle(.8)

    def enter(self,out,label,delay,goal):
        count=len(self.transitions)
        t0=monotonic()
        self.issue(f'tp {PROBE} 9.5 152 9.5')
        self.send(13)
        while len(self.transitions)==count or self.loading:
            assert monotonic()-t0<75,(label,self.world,self.pos,self.feedback[-3:])
            self.observe()
        assert len(self.transitions)==count+1 and self.world==goal,(label,self.transitions)
        elapsed=self.transitions[-1][1]-t0
        print(label,'respawn seconds',round(elapsed,3),'ready',round(monotonic()-t0,3),
              self.world,self.pos,flush=True)
        assert self.center in self.loaded
        out[label]=[self.world,elapsed>=delay*.05-.2,not self.loading]
        self.settle(.7)


def pearls(c,other,out):
    c.issue('tp '+other.name+' 5.5 160 0.5')
    other.send(13)
    other.phase('witness',(0,0),(5.5,160.,.5))
    c.issue('spawnpoint '+PROBE+' 0 160 0')
    for gone in (True,False):
        c.issue('gamerule ender_pearls_vanish_on_death '+str(gone).lower())
        c.warp(.5,160.,.5)
        c.set_slot(36,'ender_pearl')
        c.choose(0)
        c.settle(.35)
        c.pearl=None
        c.send(31,struct.pack('>dddffB',.5,160.,.5,0.,-90.,1))
        c.seq+=1
        c.send(67,var(0)+var(c.seq)+struct.pack('>ff',0.,-90.))
        c.wait(lambda:c.pearl is not None,'throw pearl')
        pearl=c.pearl
        other.wait(lambda:pearl in other.live,'observer sees pearl')
        before=c.killed
        c.issue('kill '+PROBE)
        c.wait(lambda:c.killed==before+1,'owner death')
        c.settle(.4)
        out[f'death vanish={gone}']=pearl in c.removed
        other.settle(.14)
        out[f'observer at death vanish={gone}']=pearl in other.live
        print('Owner death',gone,'removed',pearl in c.removed,'observer sees',pearl in other.live,flush=True)
        n=len(c.transitions)
        c.send(12,var(0))
        c.wait(lambda:len(c.transitions)>n,'respawn owner')
        c.settle(.45)
        out[f'respawn vanish={gone}']=pearl in c.removed
        other.settle(.15)
        out[f'observer at respawn vanish={gone}']=pearl in other.live
        out[f'owner tracking vanish={gone}']=[pearl in c.live,c.seen[pearl]]
        print('After respawn',gone,'removed',pearl in c.removed,'observer sees',pearl in other.live,
              'owner sees',pearl in c.live,'spawns',c.seen[pearl],flush=True)
        c.settle(1.2)
    # Let the surviving pearl land before the portal test.
    c.settle(4.2)


def gates(c,out):
    c.issue('gamerule allow_entering_nether_using_portals false')
    c.issue('gamerule players_nether_portal_creative_delay 0')
    c.frame()
    n=len(c.transitions)
    c.issue('tp '+PROBE+' 9.5 152 9.5')
    c.settle(1.35)
    out['blocked entry']=(len(c.transitions)==n and c.world==HOME and c.pos==(9.5,152.,9.5))
    print('Entry disabled',out['blocked entry'],flush=True)
    assert out['blocked entry']
    c.warp(6.5,152.,6.5)
    c.issue('gamerule players_nether_portal_creative_delay 24')
    c.issue('gamerule players_nether_portal_default_delay 34')
    c.issue('gamerule allow_entering_nether_using_portals true')
    c.settle(.4)
    c.enter(out,'delayed creative entry',24,NETHER)
    c.frame()
    c.issue('gamerule allow_entering_nether_using_portals false')
    c.issue('gamemode survival '+PROBE)
    c.settle(.7)
    c.enter(out,'survival exit while disabled',34,HOME)
    c.frame()
    c.issue('gamerule players_nether_portal_default_delay 0')
    c.issue('gamerule allow_entering_nether_using_portals true')
    c.settle(.65)
    c.enter(out,'zero delay survival entry',0,NETHER)


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Gate(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        with closing(Gate(addr,'PearlWitness')) as other:
            other.join()
            pearls(c,other,out)
        gates(c,out)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
