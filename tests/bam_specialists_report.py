#!/usr/bin/env python3
"""Compare observable specialist decisions, keeping variable Java outcomes explicit."""
from argparse import ArgumentParser
from pathlib import Path
import csv
import json
import sys

from bam_specialists import CASES
from reference import BUNDLE_DIGEST


def decision(case, row):
    near,far = row['near'],row['far']
    shots = [t for kind,t in row['signals'] if kind=='fireball']
    beams = [t for kind,t in row['signals'] if kind=='beam']
    small = [t for kind,t in row['signals'] if kind=='small_fireball']
    swing = bool(row['swings'])
    if case in ('spider_day','cave_day','drowned_day'):
        return not swing and near>2
    if case in ('cave_dark','drowned_dark'):
        return swing and near<2
    if case=='spider_climb':
        return row['wall_s'] is not None and row['high']>=2.95 and near<2 and swing
    if case=='villager_threat':
        return far>=12
    if case=='villager_hidden':
        # Only score the solid boundary. An idle stroll may still move away.
        return all(x>=4.75 for _,x,_,_ in row['path'])
    if case=='vex_wall':
        return (row['wall_s'] is not None and not swing and near<1.5
                and any(t>=row['wall_s'] and x<3.5 and 0<=y<10 for t,x,y,z in row['path']))
    if case=='vex_dive':
        return not swing and near<1.5 and row['low']<2
    if case=='ghast_high':
        return not shots and any(abs(y-5)>1 or abs(x-14)>1 or abs(z)>1 for _,x,y,z in row['path'])
    if case=='ghast_level':
        return len(shots)>=2 and abs(shots[1]-shots[0]-3)<.35
    if case=='blaze_high':
        return len(small)>=3 and all(abs(b-a-.3)<.16 for a,b in zip(small,small[1:3]))
    if case=='drowned_pool':
        return near<2 and row['low']<1.8 and swing
    if case=='guardian_pool':
        return bool(beams) and near>3 and not swing
    if case=='guardian_hidden':
        return not beams and not swing
    raise ValueError(case)


def load(files, reference):
    rows = {}
    build = None
    for path in files:
        data = json.loads(path.read_text())
        if (data['binary']==BUNDLE_DIGEST)!=reference or (build and data['binary']!=build):
            raise ValueError('Incorrect build for '+str(path))
        if not reference and data['stats']['save_images']['failed']:
            raise ValueError('Native save failure')
        build = data['binary']
        for label,trials in data['rows'].items():
            if label in rows or len(trials)!=data['repeat'] or not trials:
                raise ValueError('Duplicate or incomplete case '+label)
            _,x,y,_ = CASES[label]
            for a in trials:
                if a['path'][0][1:]!=[x,y,0] or a['removed']:
                    raise ValueError('Actor missing or misplaced on '+label)
            rows[label] = trials
    if rows.keys()!=CASES.keys():
        raise ValueError('Incomplete collection')
    return build,rows


def score(sources):
    for case in CASES:
        controls = [decision(case,t) for t in sources['java'][1][case]]
        if len(controls)<2:
            raise ValueError('Need more than one Java trial')
        stable = all(v==controls[0] for v in controls)
        for role,(build,rows) in sources.items():
            for n,row in enumerate(rows[case],1):
                outcome = decision(case,row)
                yield dict(case=case,server=role,build=build[:12],run=n,
                           outcome=int(outcome),match=int(outcome==controls[0]) if stable else '',
                           near=row['near'],far_from_zombie=row['far'] if case.startswith('villager') else '',
                           low=row['low'],high=row['high'],swings=len(row['swings']),
                           first_swing_s=next(iter(row['swings']),''),
                           signal=row['signals'][0][0] if row['signals'] else '',
                           signals=len(row['signals']),first_signal_s=row['signals'][0][1] if row['signals'] else '',
                           wall_s=row['wall_s'])


def main():
    cli = ArgumentParser(description=__doc__)
    for name in ('java','before','after'):
        cli.add_argument('--'+name,type=Path,nargs='+',required=name!='after')
    cli.add_argument('--check',action='store_true')
    args = cli.parse_args()
    sources = {k:load(v,k=='java') for k,v in vars(args).items() if k!='check' and v}
    if len({build for build,_ in sources.values()})!=len(sources):
        cli.error('Expected different binaries')
    records = list(score(sources))
    writer = csv.DictWriter(sys.stdout,fieldnames=records[0],lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    for role in sources:
        trials = [r for r in records if r['server']==role and r['match']!='']
        misses = [(r['case'],r['run']) for r in trials if not r['match']]
        print(role,len(trials)-len(misses),'of',len(trials),'misses',misses,file=sys.stderr)
        if role=='after' and args.check and misses:
            raise SystemExit(1)
    if args.check and 'after' not in sources:
        cli.error('Provide the candidate with --check')


if __name__=='__main__':
    main()
