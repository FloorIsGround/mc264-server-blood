#!/usr/bin/env python3
"""Check the authoritative block states available when the client releases a prediction."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO

from bam_adventure import GUEST, TARGET, stable
from bam_break_timing import DIA, Lookout, Miner, NEIGHBOR, batch, position, reset
from bam_session import add_arguments, compare, worlds
from protocol import read_var


class PredictingMiner(Miner):
    def __init__(self,addr):
        super().__init__(addr)
        self.confirmed={}
        self.pending={}

    def recv(self):
        k,data=super().recv()
        if self.state=='play' and k==5:
            seq=read_var(BytesIO(data).read)
            # An acknowledgement covers all pending predictions up to seq.
            for pending in self.pending.copy():
                if pending<=seq:
                    pos=self.pending.pop(pending)
                    self.confirmed[pending]=self.state_at(*pos)
        return k,data

    def predict(self,*actions):
        self.pending={self.seq+i:p for i,(_,p) in enumerate(actions,1)}
        keys=list(self.pending)
        batch(self,*actions)
        return [self.confirmed[k] for k in keys]


def exam(args):
    out={}
    with worlds(args) as launch,launch() as (addr,console),closing(Lookout(addr)) as op,closing(PredictingMiner(addr)) as c:
        op.join(console,operator=True)
        op.setup()
        c.join()
        op.issue('tp '+GUEST+' 0.5 160 0.5')
        c.phase('guest',(0,0),(.5,160.,.5))
        c.send(54,bytes(2))
        position(c)
        c.settle()
        for label,tool,material in [('stone',DIA,'stone'),('dirt','iron_shovel','dirt'),('torch','','torch')]:
            reset(op,c,item=tool,state=material)
            if material!='torch':
                c.action(0,TARGET,4)
                c.settle(.45)
            out[label]=c.predict((0 if material=='torch' else 3,TARGET))+stable(op,c,TARGET)
        reset(op,c,item='',state='torch')
        op.issue('setblock 2 160 1 torch')
        c.wait(lambda:c.state_at(*NEIGHBOR)!=0,'second torch')
        out['two targets']=c.predict((0,TARGET),(0,NEIGHBOR))+stable(op,c,TARGET)+stable(op,c,NEIGHBOR)
        reset(op,c)
        c.action(0,TARGET,4)
        out['abort']=c.predict((2,TARGET))+stable(op,c,TARGET)
        reset(op,c,item='',state='bedrock')
        out['unbreakable']=c.predict((0,TARGET))+stable(op,c,TARGET)
        if args.reference:
            for key,row in out.items():
                assert len(set(row))==1 and (row[0]!=0)==(key in ('abort','unbreakable')),(key,row)
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
