#!/usr/bin/env python3
"""Compare ordered structure starts, bounds and all terrain junctions across six Java seeds."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product, zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import struct
import subprocess

from beichen import REPORT
from beichen_data import FULL
from reference import digest


SEEDS = (34,1,-903298721,481516234200017,0,-99991)
SUITES = {
    'layouts': (2, ('ancient_cities','trial_chambers','trail_ruins')),
    'landmarks': (4, ('abandoned_camp','pillager_outposts')),
}


def read(path,groups):
    expected = {seed:[] for seed in SEEDS}
    totals = {}
    active = None
    count = 0
    for raw in path.read_text().splitlines():
        line = raw.split('[STDOUT]: ')[-1]
        fields = line.split()
        if not fields:
            continue
        key = fields[0]
        if key in groups:
            seed,accepted,pieces = map(int,fields[1:4])
            assert (seed,key) not in totals
            totals[seed,key] = accepted,pieces
            active = None
        elif key.endswith('_start') or key=='village':
            group = key.removesuffix('_start')
            active = None
            if group in groups:
                assert len(fields)==10
                active = expected[int(fields[1])]
                # Skip the selector index. The native record exposes the
                # chosen pieces, rotation, origin and links, not its index.
                active.append('start minecraft:'+group+' '+' '.join(fields[2:6]+fields[7:]))
                count = 0
        elif active is not None and key in ('piece','link'):
            active.append(line)
            count += int(key=='piece')
        elif key=='parts' and active is not None:
            assert count==int(fields[1])
    assert set(totals)==set(product(SEEDS,groups))
    for seed,lines in expected.items():
        for index,prefix in enumerate(('start ','piece ')):
            assert sum(totals[seed,g][index] for g in groups)==sum(s.startswith(prefix) for s in lines)
    return expected


def measure(exe,data,log,mode):
    radius,groups = SUITES[mode]
    reference = read(log,groups)
    totals = Counter()
    with TemporaryDirectory(dir=REPORT) as tmp:
        directory = Path(tmp).resolve()
        cells = list(product(range(-radius,radius+1),repeat=2))
        plan = directory/'regions.keys'
        plan.write_bytes(b''.join(struct.pack('>ii',x,z) for x,z in cells))
        for seed,expected in reference.items():
            output = directory/f'{seed}.txt'
            subprocess.run(['nice','-n','18',exe,data,str(seed),plan,output,'overworld',mode],
                           env=dict(os.environ,BLOOD_THREADS='1'),check=True,cwd=directory,timeout=180)
            observed = output.read_text().splitlines()
            for line,(a,b) in enumerate(zip_longest(expected,observed),1):
                assert a==b,(mode,seed,line,a,b)
            totals.update(k.split()[0] for k in observed)
            totals['candidate_cells'] += len(cells)*len(groups)
    print(mode,dict(totals),flush=True)
    return totals


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--exe',type=Path,default=REPORT/'bam_columns-amd64')
    p.add_argument('--runtime',type=Path,default=FULL)
    p.add_argument('--layouts',type=Path,required=True)
    p.add_argument('--landmarks',type=Path,required=True)
    p.add_argument('output',type=Path)
    args = p.parse_args()
    if not __debug__ or args.output.exists():
        p.error('Enable assertions and use a fresh output')
    exe = args.exe.resolve(strict=True)
    data = args.runtime.resolve(strict=True)
    stamp = digest(exe)
    values = {mode:measure(exe,data,getattr(args,mode),mode) for mode in SUITES}
    assert digest(exe)==stamp
    with args.output.open('x') as f:
        json.dump(dict(binary=stamp,seeds=SEEDS,results=values),f,indent=2)
        f.write('\n')


if __name__=='__main__':
    main()
