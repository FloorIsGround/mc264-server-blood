#!/usr/bin/env python3
"""A spectator leaves another player's loaded area with chunk generation disabled."""
from argparse import ArgumentParser
from contextlib import closing
import struct
from time import sleep

from bam_session import add_arguments, compare, worlds
from bam_tag_queries import Inspector
from reference import PROBE


class Viewer(Inspector):
    def __init__(self,addr):
        super().__init__(addr)
        self.withdrawn=0

    def recv(self):
        # Java can withdraw a column that was in the old view window but
        # never sent. A client already missing it has nothing to remove.
        while True:
            kind,data=super().recv()
            if self.state=='play' and kind==39:
                z,x=struct.unpack('>ii',data)
                if (x,z) not in self.loaded:
                    self.withdrawn+=1
                    continue
            return kind,data


def fly(c,other,start,goal):
    step=3 if goal>start else -3
    for i,x in enumerate(range(start+step,goal+step,step)):
        c.send(31,struct.pack('>dddffB',x+.5,187.,.5,0,0,0))
        c.send(13)
        sleep(.056)
        c.fence()
        if i%9==0:
            other.fence()
    c.settle(1.35)


def status(c,x):
    tag=c.query(c.eid)
    actual=round(struct.unpack('>d',tag['Pos'][0])[0],2)
    here=(x//16,0)
    print('flight',x,'accepted',actual,'center',c.center,'chunks',len(c.loaded),flush=True)
    return [actual==x+.5,here in c.loaded,bool(c.loaded),c.center==here]


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Viewer(addr)) as c:
        c.join(console,operator=True)
        c.setup()
        c.issue('tp '+PROBE+' 0.5 187 0.5')
        c.wait(lambda:c.pos==(.5,187.,.5),'test height')
        c.issue('gamerule spectators_generate_chunks false')
        c.settle(.35)
        with closing(Inspector(addr,'GroundCheck')) as other:
            other.join()
            c.issue('tp GroundCheck 0.5 160 0.5')
            other.wait(lambda:other.pos==(.5,160.,.5),'anchor')
            c.issue('gamemode spectator '+PROBE)
            c.settle(1)
            out['origin']=status(c,0)
            fly(c,other,0,240)
            out['generation off']=status(c,240)
            out['anchor at origin']=(0,0) in other.loaded
            c.issue('gamerule spectators_generate_chunks true')
            c.settle(.45)
            fly(c,other,240,258)
            c.wait(lambda:(16,0) in c.loaded,'restored tickets',30)
            out['generation on']=status(c,258)
            c.issue('gamerule spectators_generate_chunks false')
            c.settle(.35)
            fly(c,other,258,501)
            out['second off']=status(c,501)
            c.issue('gamemode creative '+PROBE)
            c.settle(.45)
            fly(c,other,501,519)
            c.wait(lambda:(32,0) in c.loaded,'creative tickets',30)
            out['creative']=status(c,519)
            print('withdrawn pending chunks',c.withdrawn,flush=True)
            assert all(out['origin']) and all(out['creative']) and all(out['generation on'])
            if args.reference:
                assert not out['generation off'][1] and not out['second off'][1]
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
