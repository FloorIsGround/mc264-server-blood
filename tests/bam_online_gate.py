#!/usr/bin/env python3
"""Request real online login challenges without a token, proof, user account or session lookup."""
from argparse import ArgumentParser
from contextlib import closing
from time import sleep

from bam_join_policy import instance,utf
from bam_session import add_arguments,compare
from bam_status_policy import query
from protocol import Client,unvar


def exam(args):
    out={}
    with instance(args,'plain',online=True) as addr:
        nonces=set()
        for n in range(5):
            with closing(Client(addr)) as c:
                # A disconnect at this point never submits anything to the verification service.
                kind,raw=c.hello('GateTest'+str(n%2))
                assert kind==1 and len(raw)==61,kind
                nonces.add(raw[:8])
                server,data=utf(raw[8:])
                size,data=unvar(data)
                key,tail=data[:size],data[size:]
                assert size==44 and len(tail)==1
                out[f'challenge {n}']=[server,size,key[:12].hex(),tail[0]]
            sleep(.12)
        out['distinct salts']=len(nonces)
        out['no admission']=query(addr)['players']['online']
        print(out,flush=True)
        if args.reference:
            assert len(nonces)==5 and out['no admission']==0
            assert out['challenge 0'][0]=='server' and out['challenge 0'][-1]==1
    return out


if __name__=='__main__':
    compare(add_arguments(ArgumentParser(description=__doc__)),exam)
