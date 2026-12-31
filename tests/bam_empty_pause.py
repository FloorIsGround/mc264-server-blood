#!/usr/bin/env python3
"""Leave isolated worlds, ping while empty, reconnect and check the saved clock."""
from argparse import ArgumentParser
from contextlib import closing
from time import monotonic,sleep

from bam_save_bridge import dat
from bam_session import Witness,add_arguments,compare,worlds
from protocol import Client


def clock(c):
    last=c.age
    deadline=monotonic()+12
    while c.age<=last:
        c.observe()
        assert monotonic()<deadline,('no clock after login',last)
    return c.age


def exam(args):
    out={}
    for delay in (2,0,-1,None):
        label='default' if delay is None else str(delay)
        seconds=60 if delay is None else delay
        saved=[]
        def inspect(world):
            saved.append(dat(world/'level.dat')['Data']['Time'])
        with worlds(args,operator=False,pause_seconds=delay) as launch,launch(on_saved=inspect) as (addr,_):
            with closing(Witness(addr)) as c:
                c.join()
                before=clock(c)
            # A status-only connection must neither reset the counter nor wake
            # a paused world. Leave ample margin for one periodic clock packet.
            wait=max(seconds,1)+7
            sleep(wait-4)
            with closing(Client(addr)) as ping:
                out[label+' online while empty']=ping.status()
            sleep(4)
            with closing(Witness(addr)) as c:
                c.login()
                first=clock(c)
                delta=first-before
                after=clock(c)
                print(label,'empty seconds',wait,'clock delta',delta,'next',after-first,flush=True)
                out[label+' elapsed']=((20*seconds-2<=delta<=20*seconds+32)
                                       if seconds>0 else (20*wait-10<=delta<=20*wait+36))
                out[label+' resumes']=0<after-first<=20
            if delay==2:
                sleep(7)
        if delay==2:
            print('empty shutdown delta',saved[0]-after,flush=True)
            out['second pause before shutdown']=38<=saved[0]-after<=45
    if args.reference:
        assert all((v==0 if k.endswith('empty') else v is True) for k,v in out.items()),out
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
