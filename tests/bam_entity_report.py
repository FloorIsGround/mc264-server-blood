#!/usr/bin/env python3
"""Check entity captures against protocol 779 and the 26.4.1 reference run."""
from argparse import ArgumentParser
from pathlib import Path
import json

from reference import BUNDLE_DIGEST


def death(trace):
    if len(trace)!=1 or not trace[0]['death']:
        return False
    events = trace[0]['events']
    sequence = [(key,value) for _,key,value in events]
    expected = [('event',3),('meta','061407090300000000ff'),('event',60),('removed',None)]
    if sequence!=expected:
        return False
    start,pose,poof,end = [event[0] for event in events]
    # The authoritative deadline is tested in ticks in stage8_dst_tests.
    return 0<=pose-start<.25 and .8<=poof-start<=1.25 and 0<=end-poof<.25


def blast(row):
    primes,blasts = row['primed'],row['explosions']
    return (len(primes)==len(blasts)==2 and 3.7<=blasts[0]-primes[0]<=4.3
            and abs(primes[1]-blasts[0])<.25 and .3<=blasts[1]-primes[1]<=1.7
            and row['stale']==0 and row['air_updates']==row['visible']==row['broken']>2)


def error(sample,key):
    return abs((sample[key]-sample['wanted_'+key]+180)%360-180)


def inspect(events,gaze):
    assert events['binary']==gaze['binary']
    result = []
    for trial in events['rows']['kill']:
        result.append(death(trial))
    for trial in events['rows']['tnt']:
        result.extend([death(trial['pig']),blast(trial)])
        print(f"  crater {trial['visible']}/{trial['broken']} visible, {trial['stale']} stale, "
              f"{len(trial['primed'])} primed, {len(trial['explosions'])} explosions")
    for route in gaze['rows']['zombie']:
        # The two servers can move different distances before Slowness
        # takes effect. Measure angles from each client's observed positions.
        assert [v['player'] for v in route]==[[0,160,0],[1,162,2],[0,158,-2],[0,160,0]]
        head,pitch = [max(error(v,key) for v in route) for key in ('head','pitch')]
        print(f'  zombie maximum error in degrees, yaw {head:.2f}, pitch {pitch:.2f}')
        result.append(head<3 and pitch<3 and route[1]['pitch']<0<route[2]['pitch']
                      and any(v['body']!=v['head'] for v in route))
    for route in gaze['rows']['cow']:
        # Java sometimes looks at the visitor and sometimes looks away.
        # A held tilt unrelated to the visitor is the regression.
        result.append(len(route)==4 and all(abs(v['pitch'])<=5 or error(v,'pitch')<3 for v in route))
    assert len(result)==3*events['repeat']+2*gaze['repeat']
    return result


def main():
    p = ArgumentParser(description=__doc__)
    for label in ('java','before','after'):
        p.add_argument('--'+label,nargs=2,type=Path,metavar=('EVENTS','GAZE'),required=label!='before')
    args = p.parse_args()
    if not __debug__:
        p.error('Run with assertions enabled')
    for label,paths in vars(args).items():
        if paths:
            events,gaze = [json.loads(path.read_bytes()) for path in paths]
            print(label,events['binary'][:12])
            assert (events['binary']==BUNDLE_DIGEST)==(label=='java')
            checks = inspect(events,gaze)
            print(f'  {sum(checks)}/{len(checks)} checks passed')
            if label!='before':
                assert all(checks), (label,checks)


if __name__=='__main__':
    main()
