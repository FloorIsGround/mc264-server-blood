#!/usr/bin/env python3
"""Use the real Creative inventory in an isolated offline client and observe its throws."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
from time import sleep
import json
import os
import re
import struct

from bam_blast_loot import Collector
from bam_inventory import Player
from bam_session import worlds
from bam_stock_survival import Observation,client_files,instrument,stock
from protocol import read_var,unvar
from reference import ROOT,digest


class Creative(Observation):
    def __init__(self):
        super().__init__()
        self.throws=[]
        self.names=self.items

    def ingest(self,to_server,k,data):
        if to_server and k==57:
            slot,=struct.unpack_from('>h',data)
            if slot<0:
                count,rest=unvar(data[2:])
                if count:
                    kind,_=unvar(rest)
                    self.throws.append([self.items[kind],count,0])
            return
        if not to_server and k==19:
            src=BytesIO(data)
            if read_var(src.read)==0:
                read_var(src.read)
                window=[Player.stack(self,src) for _ in range(read_var(src.read))]
                self.bar={i:tuple(t[:2]) for i,t in enumerate(window[36:45]) if t}
        super().ingest(to_server,k,data)


def exam(args):
    client=ROOT/'.tools/client'
    cp=client_files(client)
    out=args.output.resolve()
    with worlds(args) as launch,launch() as (addr,console),closing(Collector(addr)) as op:
        op.join(console,operator=True)
        op.setup()
        with instrument(addr,Creative) as (port,state),stock(client,cp,port,out) as ui:
            try:
                op.wait(lambda:state.loaded.is_set() and len(state.chunks)>8,'client load',160)
                op.settle(3)
                op.issue('tp BamFresh 0.5 160 0.5')
                op.issue('item replace entity BamFresh hotbar.0 with stone 6')
                op.issue('item replace entity BamFresh hotbar.1 with dirt 11')
                op.settle(.8)
                state.wait(lambda:state.bar.get(1)==('dirt',11),'prepared inventory')
                ui.press('e',.45)
                ui.capture('inventory')
                for i,(key,expected) in enumerate([('q',['stone',1,0]),('ctrl+q',['stone',5,0]),('cursor',['dirt',11,0])]):
                    op.piles.clear()
                    if key=='cursor':
                        ui.point(274,344)
                        ui.point(690,258)
                    else:
                        ui.input('mousemove',238,344)
                        sleep(.24)
                        ui.press(key)
                    op.settle(.45)
                    print(key,state.throws,list(op.piles.values()),flush=True)
                    assert len(state.throws)==i+1 and state.throws[-1]==expected,(key,state.throws)
                    assert list(op.piles.values())==[expected],(key,op.piles)
                    op.issue('kill @e[type=item]')
                    op.settle(.2)
                ui.capture('after')
                ui.press('e')
                assert state.permission==0 and not state.error
                return state.throws
            except Exception:
                if ui.proc.poll() is None:
                    ui.capture('failure')
                raise


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--exe',type=Path,required=True)
    parser.add_argument('--host')
    args=parser.parse_args()
    args.distance=8
    args.reference=False
    os.umask(0o077)
    if (not __debug__ or not args.output.resolve().is_relative_to((ROOT/'build').resolve()) or
            (args.host and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.@-]*',args.host))):
        parser.error('Use assertions, a lab host and a fresh directory under build')
    args.output.mkdir(mode=0o700)
    binary=digest(args.exe)
    result=exam(args)
    assert digest(args.exe)==binary
    (args.output/'result.json').write_text(json.dumps(dict(binary=binary,throws=result),indent=2))
