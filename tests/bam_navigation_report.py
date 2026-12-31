#!/usr/bin/env python3
"""Score repeated, complete BAM ground navigation captures against Java 26.4.1."""
from argparse import ArgumentParser
from csv import DictWriter
from itertools import combinations, product
from math import dist
from pathlib import Path
from statistics import mean
import json
import sys

from bam_navigation import COURSES, CHANGES
from reference import BUNDLE_DIGEST

# Use the obstacle plane(s), never a particular packet number or server tick.
PLANES = {'switchback': (7,3), 'bridge': (6,4), 'chasm': (),
          **{case: (4,) for case in CHANGES}}
SIDE_TOLERANCE = .5
HEIGHT_TOLERANCE = .3


def crossing(points, plane):
    for a,b in zip(points,points[1:]):
        if a[1] > plane >= b[1]:
            return a[3]+(b[3]-a[3])*(a[1]-plane)/(a[1]-b[1])
    return None


def matches(case, a, b):
    if a['hit']!=b['hit']:
        return False
    if any(abs(a[k]-b[k])>HEIGHT_TOLERANCE for k in ('min_y','max_y')):
        return False
    if case=='chasm':
        return abs(a['closest']-b['closest'])<=SIDE_TOLERANCE
    for plane in PLANES.get(case,(5,)):
        left,right = (crossing(row['path'],plane) for row in (a,b))
        if left is None or right is None or abs(left-right)>SIDE_TOLERANCE:
            return False
    return True


def resample(row, segments=50):
    # Arc length ignores idle time and different packet/tick frequencies.
    points = [(x,z) for _,x,_,z in row['path']]
    lengths = [dist(a,b) for a,b in zip(points,points[1:])]
    step = sum(lengths)/segments
    out = [points[0]]
    start = 0
    for a,b,length in zip(points,points[1:],lengths):
        while length and len(out)<segments and step*len(out)<=start+length:
            fraction = (step*len(out)-start)/length
            out.append(tuple(x+fraction*(y-x) for x,y in zip(a,b)))
        start += length
    return out+[points[-1]]*(segments+1-len(out))


def geometry(a,b):
    return mean(dist(x,y) for x,y in zip(resample(a),resample(b)))


def pursuit(row):
    # Ignore rotation-only packets and sub-centimeter jitter at the spawn point.
    _,x,_,z = row['path'][0]
    for t,px,_,pz in row['path']:
        if dist((x,z),(px,pz))>.02:
            return row['first_s']-t
    return None


def score(case, refs, runs):
    pairs = list(product(refs,runs))
    hits = [(a,b) for a,b in pairs if a['hit'] and b['hit']]
    delays = [abs(a['first_s']-b['first_s']) for a,b in hits]
    travel = [abs(pursuit(a)-pursuit(b)) for a,b in hits]
    return dict(matches=sum(any(matches(case,r,t) for r in refs) for t in runs),
                trials=len(runs),
                path_error=round(mean(geometry(a,b) for a,b in pairs),4),
                swing_mae_s=round(mean(delays),3) if delays else '',
                pursuit_mae_s=round(mean(travel),3) if travel else '',
                swings=sum(t['hit'] for t in runs),
                min_y=min(t['min_y'] for t in runs))


def compare(java, before, after):
    if java['binary']!=BUNDLE_DIGEST or java['repeat']<2:
        raise ValueError('Need repeated reference runs on the expected server')
    if len({java['binary'],before['binary'],after['binary']})!=3:
        raise ValueError('Expected distinct Java, baseline and candidate binaries')
    for data in (java,before,after):
        if data is not java and data['stats']['save_images']['failed']:
            raise ValueError('Incomplete native save')
        if data['repeat']<1 or set(data['rows'])!=set(COURSES) or any(len(t)!=data['repeat'] for t in data['rows'].values()):
            raise ValueError('Missing course or inconsistent repetitions')
    for case,refs in java['rows'].items():
        repeat = list(combinations(refs,2))
        row = dict(course=case,java_repeat_matches=all(matches(case,a,b) for a,b in repeat),
                   java_repeat_path_error=round(mean(geometry(a,b) for a,b in repeat),4))
        for name,data in [('before',before),('after',after)]:
            fields = score(case,refs,data['rows'][case])
            row.update({f'{name}_{k}':v for k,v in fields.items()})
        yield row


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ('java','before','after'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--check',action='store_true',help='Require matching decisions on every candidate run')
    args = parser.parse_args()
    results = list(compare(*(json.loads(f.read_text()) for f in (args.java,args.before,args.after))))
    writer = DictWriter(sys.stdout,fieldnames=results[0],lineterminator='\n')
    writer.writeheader()
    writer.writerows(results)
    if args.check:
        misses = [r['course'] for r in results if r['after_matches']!=r['after_trials']]
        if misses:
            raise SystemExit('Route mismatches in '+', '.join(misses))


if __name__=='__main__':
    main()
