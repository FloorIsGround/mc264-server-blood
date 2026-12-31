#!/usr/bin/env python3
"""Score observable decisions separately from timing or position equality."""
from argparse import ArgumentParser
from math import hypot
from pathlib import Path
import csv
import json

from bam_mob_encounters import BOW, CASES
from reference import BUNDLE_DIGEST


def outcome(label, row):
    species, distance, _ = CASES[label]
    near = row['min_distance']
    if label.endswith('_wall'):
        return not (row['prime'] or row['blast'] or row['shots']) and near > 6
    if species == 'creeper':
        return near < 3 and len(row['prime']) == len(row['blast']) == 1 and row['prime'][0] < row['blast'][0]
    if species in BOW:
        retreated = any(hypot(x,z) > distance+1 for _,x,_,z in row['path'])
        return (near <= distance-1 and row['lateral'] >= 1 and bool(row['shots'])
                and (label != 'skeleton_close' or retreated))
    if label == 'spider_day':
        return not row['swings']
    if species in ('zombie','spider'):
        return near < 2 and bool(row['swings'])
    if species in ('slime','magma_cube'):
        # Samples arrive in discrete motion packets. Allow an off-peak sample.
        peak = 1.252 if species=='slime' else 2.517
        return abs(row['height']-peak) <= .15 and any(
            t>0 and y<.01 and any(p[2]>.5 for p in row['path'][:i])
            for i,(t,x,y,z) in enumerate(row['path']))
    raise ValueError(label)


def dataset(paths, reference):
    rows = {}
    binary = None
    for p in paths:
        data = json.loads(p.read_bytes())
        assert data['distance']==8 and (data['binary']==BUNDLE_DIGEST)==reference
        assert binary is None or binary==data['binary']
        if not reference:
            assert data['stats']['save_images']['failed']==0
        binary = data['binary']
        assert not (rows.keys() & data['rows'].keys())
        for label, attempts in data['rows'].items():
            assert len(attempts)==data['repeat']>0
            for a in attempts:
                assert a['path'][0]==[0.,CASES[label][1],0.,0.]
            rows[label]=attempts
    assert rows.keys()==CASES.keys()
    return binary, rows


def table(sources):
    for label in CASES:
        for role,(binary,rows) in sources.items():
            for index,row in enumerate(rows[label],1):
                shots = row['shots']
                yield dict(case=label,server=role,build=binary[:12],trial=index,
                           behavior_match=int(outcome(label,row)),min_distance=row['min_distance'],
                           max_lateral=row['lateral'],max_height=row['height'],shots=len(shots),
                           first_shot_s=shots[0] if shots else '',
                           first_interval_s=round(shots[1]-shots[0],3) if len(shots)>1 else '',
                           melee_swings=len(row['swings']),movement_packets=len(row['path'])-1,
                           prime_s=row['prime'][0] if row['prime'] else '',
                           explosion_s=row['blast'][0] if row['blast'] else '')


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('--reference',type=Path,required=True)
    cli.add_argument('--before',type=Path,required=True,nargs='+')
    cli.add_argument('--after',type=Path,nargs='+')
    cli.add_argument('--output',type=Path)
    cli.add_argument('--check',action='store_true')
    args=cli.parse_args()
    if not __debug__ or (args.output and args.output.exists()):
        cli.error('Use assertions and a fresh output')
    sources=dict(java=dataset([args.reference],True),before=dataset(args.before,False))
    if args.after:
        sources['after']=dataset(args.after,False)
        assert sources['before'][0]!=sources['after'][0]
    records=list(table(sources))
    failures={}
    for role in sources:
        misses = [(r['case'],r['trial']) for r in records if r['server']==role and not r['behavior_match']]
        count = sum(r['server']==role for r in records)
        print(role,count-len(misses),'of',count,'misses',misses)
        if role!='before' and misses:
            failures[role]=misses
    if args.output:
        with args.output.open('x',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=records[0].keys(),lineterminator='\n')
            writer.writeheader()
            writer.writerows(records)
    if args.check:
        assert args.after and not failures, failures


if __name__=='__main__':
    main()
