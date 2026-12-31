#!/usr/bin/env python3
"""Check the complete four-worker packet stream on x86-64 and an isolated ARM64 host."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import struct
import subprocess
import tarfile

import beichen_data
from beichen import REPORT, fixture, probe_slot
from beichen_streamed import route
from reference import BUNDLE_DIGEST, ROOT, digest


# The sequence includes underworld and End terrain plus distant Overworld
# starts. Never copy reference geometry or server saves into the probe.
CHECKS = [
    (34, 'overworld', [(2,2),(40,28),(-22,-14),(-78,-74),(53,195),(67,-92),
                       (1,-27),(3,45),(38,186),(-352,430),(-126,-78),(-86,-29),
                       (-9,-118),(1,50),(-149,70),(182,183)]),
    (34, 'the_nether', [(-72,19), (184,203), (212,131)]),
    (1, 'the_nether', [(31,-33),(12,-2)]),
    (34, 'the_end', [(6,0),(-17,84),(-75,-98)]),
]


def packets(path, positions, order):
    pending = set(positions)
    with path.open('rb') as stream:
        for i,p in enumerate(positions):
            size, = struct.unpack('>I',stream.read(4))
            assert 0 < size < 2097152
            data = stream.read(size)
            assert len(data) == size
            pos = struct.unpack_from('>ii',data)
            if order == 'pool' or i == 0:
                assert pos == p
            if order != 'pool':
                pending.remove(pos)
            yield pos, data
        assert order == 'pool' or not pending
        assert not stream.read()


def measure(ssh, folder, data, remote, local, seed, world, positions, dest, order):
    keys = dest/'probe.keys'
    keys.write_bytes(b''.join(struct.pack('>ii',*p) for p in positions))
    expected, actual = dest/'local.bin',dest/'remote.bin'
    subprocess.run(['nice','-n','17',local,beichen_data.FULL,str(seed),keys,expected,world,order],
                   env=dict(os.environ,BLOOD_THREADS='4'),cwd=dest,check=True,timeout=240)
    # Keep stdout binary. A failing resource guard never returns a partial
    # stream as a successful comparison.
    command = f'''set -eu
umask 077
ulimit -c 0
ulimit -v 1200000
cd {folder}
cat >probe.keys
echo "{digest(keys)}  probe.keys" | sha256sum -c --quiet
echo "{remote}  columns" | sha256sum -c --quiet
export BLOOD_THREADS=4 MALLOC_ARENA_MAX=8
nice -n 15 ./columns {data} {seed} probe.keys remote.bin {world} {order} >/dev/null &
child=$!
(
    while kill -0 "$child" 2>/dev/null; do
        temp=$(cat /sys/class/thermal/thermal_zone*/temp | sort -rn | head -1)
        avail=$(awk '/^MemAvailable:/ {{print $2}}' /proc/meminfo)
        if [ "${{temp:-99999}}" -ge 80000 ] || [ "${{avail:-0}}" -lt 524288 ]; then
            echo "Stopped ARM64 comparison at resource limit" >&2
            kill -TERM "$child" || :
            exit 1
        fi
        sleep 1
    done
) </dev/null &
guard=$!
trap 'kill -TERM "$child" "$guard" 2>/dev/null || :' HUP TERM INT
wait "$child"
wait "$guard"
cat remote.bin'''
    with actual.open('wb') as out:
        subprocess.run(ssh+[command],input=keys.read_bytes(),stdout=out,check=True,timeout=240)
    changed = [left[0] for left,right in zip(packets(expected,positions,order),
               packets(actual,positions,order),strict=True) if left!=right]
    row = dict(seed=seed,world=world,samples=len(positions),different=changed,
               local=digest(expected),remote=digest(actual))
    print(world,seed,len(positions),'columns',len(changed),'different',row['remote'][:16],flush=True)
    if changed:
        for name,source in [('local',expected),('remote',actual),('keys',keys)]:
            with (dest.parent/f'{dest.name}-{world}-{seed}.{name}').open('xb') as f:
                f.write(source.read_bytes())
    return row


def groups(paths, radius=0):
    if not paths:
        for seed,world,sites in CHECKS:
            if radius == 3:
                for pos in sites:
                    yield seed,world,[pos]
            else:
                yield seed,world,sites
        return
    seen = set()
    for directory in paths:
        report = json.loads((directory/'summary.json').read_bytes())
        assert report['bundle']==BUNDLE_DIGEST and len(report['sites'])==67
        seed = report['seed']
        assert type(seed) is int and -(1<<63)<=seed<1<<63 and seed not in seen
        seen.add(seed)
        for world,count in [('overworld',57),('the_nether',5),('the_end',5)]:
            points = [tuple(r['point'][1:]) for r in report['sites'].values()
                      if r['point'][0]=='minecraft:'+world]
            assert len(set(points))==len(points)==count
            assert all(type(k) is int and abs(k)<1875000 for pos in points for k in pos)
            # Full views must start with an empty cache, just like the
            # original survey. Smaller probes can share a bounded process.
            batch = 1 if radius == 3 else 16
            for i in range(0,count,batch):
                yield seed,world,points[i:i+batch]


def run(args):
    ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',args.host]
    beichen_data.FULL=args.runtime.resolve(strict=True)
    local=args.local.resolve(strict=True)
    remote=args.arm.resolve(strict=True)
    info=dict(local=digest(local),arm=digest(remote),radius=args.radius,order=args.order,tests=[])
    with probe_slot(), fixture(ssh,full=True) as (folder,data), TemporaryDirectory(dir=args.output.resolve().parent) as dest:
        files = {name:ROOT/name for name in ('LICENSE','NOTICE','THIRD_PARTY_NOTICES')}
        files['columns'] = remote
        verify = '\n'.join(f'echo "{digest(path)}  {name}" | sha256sum -c --quiet'
                           for name,path in files.items())
        setup=f'''set -eu; umask 077; test "$(uname -m)" = aarch64
cd {folder}
tar xf - --no-same-owner
{verify}
chmod 700 columns'''
        archive = Path(dest)/'probe.tar'
        with tarfile.open(archive,'w') as out:
            for name,path in files.items():
                assert path.is_file() and not path.is_symlink()
                out.add(path,arcname=name,recursive=False)
        with archive.open('rb') as stream:
            subprocess.run(ssh+[setup],stdin=stream,check=True,timeout=90)
        for seed,world,sites in groups(args.survey,args.radius):
            positions=[p for x,z in sites for p in route(x,z,args.radius)]
            row=measure(ssh,folder,data,info['arm'],local,seed,world,positions,Path(dest),args.order)
            row['centers']=sites
            info['tests'].append(row)
    assert digest(local)==info['local'] and digest(remote)==info['arm']
    with args.output.open('x') as out:
        json.dump(info,out,indent=2)
        out.write('\n')
    assert all(not t['different'] and t['local']==t['remote'] for t in info['tests'])


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('host')
    p.add_argument('output',type=Path)
    p.add_argument('--local',type=Path,default=REPORT/'bam_columns-amd64')
    p.add_argument('--arm',type=Path,default=REPORT/'bam_columns-arm64')
    p.add_argument('--runtime',type=Path,default=beichen_data.FULL)
    p.add_argument('--radius',type=int,choices=(0,1,3),default=0,
                   help='Use 3 for the same independent 49-chunk windows as the Java comparison')
    p.add_argument('--order',choices=('pool','wave','jump'),default='pool')
    p.add_argument('--survey',nargs='+',type=Path,help='Sample one or more full 67-site survey directories')
    a=p.parse_args()
    if a.order != "pool" and a.radius != 3:
        p.error("Use radius 3 for a single center per wave")
    if not __debug__ or not a.host or a.host.startswith('-') or a.output.exists():
        p.error('Use assertions, an SSH host and a new report path')
    run(a)
