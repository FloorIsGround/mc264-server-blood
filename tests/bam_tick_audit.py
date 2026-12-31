#!/usr/bin/env python3
"""Audit a flight and a mob run from one ARM64 executable. Build an offline report."""
from argparse import ArgumentParser
from base64 import b64encode
import json
from pathlib import Path

from beichen_view import timing,interval_detail
from reference import ROOT,digest


def audit_run(metrics,rows):
    # Older reports discarded the timeline but retained the original timed
    # summaries. Missing percentiles must stay missing for those releases.
    events=metrics.get('flight_ns')
    longest=metrics.get('longest_interval')
    if events is not None:
        assert len(events)==metrics['all_ticks']['count']
        assert all(b[1]>a[1] for a,b in zip(events,events[1:]))
        assert max(ns for _,_,ns in events)//1000==metrics['all_ticks']['max_us']
        assert sum(ns>50_000_000 for _,_,ns in events)==metrics['all_ticks']['over50']
        peak=interval_detail(events)
        assert all(longest[k]==v for k,v in peak.items())
        for row in rows:
            assert row['server']==timing(events,row['clocks'])
    first=min(r['clocks'][0][1] for r in rows)
    before=longest and longest['age']<first
    return dict(traced=events is not None,ready=round(metrics['ready_ms']/1000,2),
                maximum=metrics['period_us']['max']/1000,
                before=before,peak_mib=round(metrics['VmHWM_KiB']/1024,1),
                temp=metrics.get('max_temp_c'),outside=longest.get('outside_work_ms') if longest else None,
                saves=metrics['save_images']['failed'])


def flight_row(row,size):
    observations=row['samples']
    assert len(observations)==row['frames']>0
    assert all(len(a)==6 and 0<=a[5]<=a[4]<=a[3]<=size and a[0]>=0 for a in observations)
    assert sum(a[4]>0 for a in observations)==row['near_misses']
    assert sum(a[5] for a in observations)==row['center_misses']
    assert round(100*(1-sum(a[3] for a in observations)/len(observations)/size),2)==row['mean_coverage']
    return dict(speed=row['actual'],seconds=row['seconds'],coverage=row['mean_coverage'],
                generated=row['generated'],samples=observations,settle=row['settle_s'],
                misses=row['near_misses'],cores=row['cores'],server=row['server'])


def data(flight,load,exe):
    assert flight['binary']==load['binary']==digest(exe)
    assert flight['distance']==8 and flight['setup']['simulation']==3 and flight['setup']['workers']==4
    assert flight['sample_fields']==['gap_ms','cx','cz','missing','nearby','underfoot']
    assert load['profile']=='land' and not load['obstacles']
    assert [row['mobs'] for row in load['rows']]==[16,32,64]
    assert flight['flights'] and flight['chunks']>9
    flights=[flight_row(row,flight['chunks']) for row in flight['flights']]
    mobs=[dict(mobs=r['mobs'],moving=r['moving'],server=r['server'],response=r.get('move_to_pong'))
          for r in load['rows']]
    assert all(r['server']['ticks']>0 for r in flights+mobs)
    return dict(binary=flight['binary'][:12],chunks=flight['chunks'],flights=flights,mobs=mobs,
                flightRun=audit_run(flight['metrics'],flight['flights']),
                mobRun=audit_run(load['stats'],load['rows']))


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('output',type=Path)
    p.add_argument('--exe',type=Path,required=True)
    p.add_argument('--flight',type=Path,required=True)
    p.add_argument('--load',type=Path,required=True)
    args=p.parse_args()
    if not __debug__ or not args.output.resolve().is_relative_to((ROOT/'build').resolve()):
        p.error('Choose a new file under build with assertions enabled')
    values=data(json.loads(args.flight.read_bytes()),json.loads(args.load.read_bytes()),args.exe)
    template=(ROOT/'tests/compat/tick_report.html').read_text()
    assert template.count('/*REPORT*/')==template.count('BAMLOGO')==1
    payload=json.dumps(values,separators=(',',':'),allow_nan=False).replace('<',r'\u003c')
    logo=b64encode((ROOT/'assets/logo.svg').read_bytes()).decode()
    with args.output.open('x') as f:
        f.write(template.replace('BAMLOGO',logo).replace('/*REPORT*/',payload))
    print('Validated',values['binary'],'with',sum(len(v['samples']) for v in values['flights']),'flight samples')


if __name__=='__main__':
    main()
