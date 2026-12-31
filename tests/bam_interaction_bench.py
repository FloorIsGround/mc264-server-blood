#!/usr/bin/env python3
"""Measure one-client lever response on fresh Java 26.4.1 and BAM worlds."""
from argparse import ArgumentParser
from contextlib import closing
from math import ceil
from pathlib import Path
from statistics import median
from time import monotonic, sleep
import json
import os
import struct

from anvil import _state
from bam_community_bench import start
from bam_inventory import Player
from protocol import block, var
from reference import BUNDLE, BUNDLE_DIGEST, ROOT, digest


TARGET = (2,160,0)
STATES = [_state(dict(id='minecraft:lever',properties=dict(face='floor',facing='north',powered=v)))
          for v in ('false','true')]


def run(engine, exe, cpus):
    before = digest(BUNDLE if engine=='java' else exe)
    if engine=='java':
        assert before==BUNDLE_DIGEST
    prev = os.sched_getaffinity(0)
    os.sched_setaffinity(0, cpus)
    try:
        with start(engine, exe) as (addr,console), closing(Player(addr)) as c:
            os.sched_setaffinity(0, prev-set(cpus) or prev)
            c.join(console,operator=True)
            c.setup()
            c.settings(8)
            c.phase('view 8')
            c.issue('setblock 2 160 0 lever[face=floor,facing=north,powered=false]')
            c.wait(lambda:c.state_at(*TARGET)==STATES[0],'lever placement')
            c.settle(.6)
            measurements = []
            for i in range(52):
                # Sweep the phase relative to 50 ms ticks instead of sending at a fixed offset.
                sleep(.100 + (.001*((17*i)%50)))
                assert c.state_at(*TARGET)==STATES[i%2]
                c.seq+=1
                payload=var(0)+block(*TARGET)+var(1)+struct.pack('>fffBB',.5,.5,.5,0,0)+var(c.seq)
                sent=monotonic()
                c.send(66,payload)
                c.send(13)
                updated=None
                while updated is None or c.seq not in c.ack:
                    kind=c.observe()
                    elapsed=monotonic()-sent
                    assert elapsed<5,('lever timeout',i,c.seq in c.ack,c.state_at(*TARGET))
                    if kind in (9,87) and c.state_at(*TARGET)==STATES[1-i%2] and updated is None:
                        updated=elapsed*1000
                if i>=4:
                    measurements.append(round(updated,3))
            assert c.state_at(*TARGET)==STATES[0]
    finally:
        os.sched_setaffinity(0,prev)
    assert before==digest(BUNDLE if engine=='java' else exe)
    print(engine,'ms',median(measurements),sorted(measurements)[ceil(.95*len(measurements))-1],flush=True)
    return dict(engine=engine,sha256=before,response_ms=measurements)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--exe',type=Path,default=ROOT/'build/bam-amd64')
    parser.add_argument('--cpus',type=int,nargs=4,required=True)
    parser.add_argument('--rounds',type=int,choices=range(1,11),default=3)
    args=parser.parse_args()
    if not __debug__ or args.output.exists() or len(set(args.cpus))!=4 or not set(args.cpus)<=os.sched_getaffinity(0):
        parser.error('Choose a fresh file, enable assertions and supply four allowed processors.')
    results=dict(cpus=args.cpus,seed=34,view=8,simulation=3,warmup=4,runs=[])
    for i in range(args.rounds):
        for engine in (('java','bam') if i%2==0 else ('bam','java')):
            results['runs'].append(dict(run=i+1,**run(engine,args.exe,args.cpus)))
    with args.output.open('x') as out:
        json.dump(results,out,indent=2)
        out.write('\n')


if __name__=='__main__':
    main()
