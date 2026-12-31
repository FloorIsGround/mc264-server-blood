#!/usr/bin/env python3
"""Run matched view-8 teleports on a fresh Java server or a private BAM instance."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from time import monotonic
import gzip
import json
import shutil
import subprocess

from beichen import candidate, fixture
from beichen_dimensions import HOME, Visitor
from beichen_generation_trace import view_file
from beichen_reference import portable, write_test_operator
from protocol import string, window
from reference import ROOT, BUNDLE_DIGEST, PROBE, digest, vanilla

PLAN = Path(__file__).with_name('bam_holdout.json')


def capture(out, addr, console, seed, plan):
    distance = plan['distance']
    with closing(Visitor(addr, None)) as c:
        c.login()
        assert c.limit == distance
        c.phase('spawn')
        c.settings(distance)
        initial = c.phase('view 8')
        assert initial['loaded'] == window(c.center, distance)
        seen = {HOME:set(c.loaded)}
        for (label, dim), (x,z) in zip(plan['route'], plan['seeds'][str(seed)], strict=True):
            goal = (16*x+8.5, 210., 16*z+8.5)
            center = (x,z)
            wanted = window(center,distance)
            assert len(wanted) == 329 and wanted.isdisjoint(seen.setdefault(dim,set()))
            seen[dim].update(wanted)
            cmd = f'tp {PROBE} {goal[0]} 210 {goal[2]}'
            if c.world != dim:
                cmd = f'execute in {dim} run {cmd}'
            if console is None:
                c.send(7,string(cmd))
                c.send(13)
            else:
                console(cmd)
            area = c.phase(label,center,goal)
            assert c.world == dim and area['radius'] == distance
            assert area['loaded'] == area['received'] == wanted and c.batch is None
            site = dict(center=center,packets=c.loaded)
            value = (BUNDLE_DIGEST, dim, seed, c.tables['minecraft:worldgen/biome'], site)
            with gzip.open(view_file(out,dim,x,z),'xt',compresslevel=1) as f:
                json.dump(portable(value),f,separators=(',',':'))


def run(root, seed, repeat, host, exe, *, candidate_run=False):
    plan = json.loads(PLAN.read_bytes())
    assert str(seed) in plan['seeds'] and 0 <= repeat <= plan['java_repeats']
    assert not candidate_run or host
    tag = 'arm' if host else f'java{repeat}'
    if candidate_run:
        tag = 'candidate'
    out = root/str(seed)/tag
    out.mkdir(mode=0o700, parents=True)
    proof = dict(plan=digest(PLAN),seed=seed,bundle=BUNDLE_DIGEST,role=tag)
    start = monotonic()
    if not host:
        with vanilla(seed=seed,distance=plan['distance'],simulation=plan['simulation'],
                     processors=4) as (address,console):
            capture(out,address,console,seed,plan)
        shutil.copyfile(ROOT/'build/reference-server.log',out/'java.log')
    else:
        ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',host]
        proof['binary'] = digest(exe)
        if candidate_run:
            assert proof['binary'] != plan['arm_sha256']
        else:
            assert proof['binary'] == plan['arm_sha256']
        stats = {}
        settings = dict(full=True, simulation=plan['simulation'], workers=4, workshop=True,
                        worker_sky=True, share_terrain=3, stage_regions=True, save_batch_frames=16,
                        pace_ticks=True, flight_lead=2, terrain_lanes=8, batch_light=True,
                        smooth_unload=True, arenas=8, guard=True)
        with fixture(ssh,full=True) as work:
            write_test_operator(ssh,work[0])
            with candidate(host,'vanilla',4,plan['distance'],seed=seed,reuse=work,metrics=stats,
                           executable=exe,**settings) as addr:
                capture(out,addr,None,seed,plan)
        assert stats['save_images']['failed']==0 and digest(exe)==proof['binary']
        proof.update(settings=settings,stats=stats)
    proof['seconds']=round(monotonic()-start,2)
    assert proof['plan']==digest(PLAN)
    with (out/'complete.json').open('x') as f:
        json.dump(proof,f,indent=2)
    print('Complete',seed,tag,proof['seconds'],flush=True)


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('directory',type=Path)
    cli.add_argument('seed',type=int)
    target=cli.add_mutually_exclusive_group(required=True)
    target.add_argument('--java',type=int,choices=range(1,6))
    target.add_argument('--host')
    cli.add_argument('--exe',type=Path,default=ROOT/'build/bam-arm64')
    cli.add_argument('--new-build', action='store_true', help='Record a separate candidate, leaving the frozen ARM comparison intact')
    args=cli.parse_args()
    if args.new_build and not args.host:
        cli.error('--new-build requires --host')
    if not __debug__ or (args.host is not None and (not args.host or args.host.startswith('-'))):
        cli.error('Use assertions and a valid destination')
    run(args.directory.resolve(),args.seed,args.java or 0,args.host,args.exe.resolve(),candidate_run=args.new_build)
