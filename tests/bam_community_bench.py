#!/usr/bin/env python3
"""Measure protocol 779 terrain delivery on one Linux host. All worlds are disposable."""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
from hashlib import md5
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import UUID
import json
import os
import struct

from bam_session import Witness, desktop
from protocol import window
from reference import BUNDLE, BUNDLE_DIGEST, PROBE, ROOT, digest, vanilla


# Fixed before collecting results. The three views are disjoint from one another and spawn.
ROUTE = [(181, -137), (-251, 261), (340, 195)]


class Probe(Witness):
    arrivals = None

    def observe(self):
        kind = super().observe()
        if kind == 47 and self.arrivals is not None:
            self.arrivals.append(monotonic())
        return kind


def process_stats(pid):
    fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
    cpu = (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')
    hwm = next(line.split()[1] for line in Path(f'/proc/{pid}/status').read_text().splitlines()
               if line.startswith('VmHWM:'))
    return cpu, int(hwm)


@contextmanager
def start(engine, exe):
    if engine == 'java':
        with vanilla(seed=34, distance=8, simulation=3, processors=4) as server:
            yield server
    else:
        with TemporaryDirectory(dir=ROOT/'build') as tmp:
            folder = Path(tmp)
            uid = UUID(bytes=md5(('OfflinePlayer:'+PROBE).encode(), usedforsecurity=False).digest(), version=3)
            operator = dict(uuid=str(uid), name=PROBE, level=2, bypassesPlayerLimit=False)
            (folder/'ops.json').write_text(json.dumps([operator]))
            with desktop(exe, folder, 8) as server:
                yield server


def capture(folder, engine, exe, cores):
    folder.mkdir(mode=0o700)
    source = BUNDLE if engine == 'java' else exe
    proof = digest(source)
    assert engine != 'java' or proof == BUNDLE_DIGEST
    result = dict(engine=engine, sha256=proof, cpus=cores, views=[])
    allowed = os.sched_getaffinity(0)
    assert set(cores) <= allowed and len(set(cores)) == 4
    packets = []
    os.sched_setaffinity(0, cores)
    try:
        start_time = monotonic()
        with start(engine, exe) as (addr, console):
            result['launch_to_ready_s'] = round(monotonic()-start_time, 4)
            # Only the server inherits the four-CPU set. Keep the client off it if possible.
            children = Path(f'/proc/self/task/{os.getpid()}/children').read_text().split()
            assert len(children) == 1, 'run the benchmark as an independent Python process'
            pid = int(children[0])
            assert os.sched_getaffinity(pid) == set(cores)
            os.sched_setaffinity(0, allowed-set(cores) or allowed)
            with closing(Probe(addr)) as c:
                c.join(console, operator=True)
                c.settings(8)
                c.phase('warmup')
                assert c.loaded.keys() == window(c.center, 8)
                seen = set(c.loaded)
                with (folder/'biomes.json').open('x') as f:
                    json.dump(c.tables['minecraft:worldgen/biome'], f)
                for x,z in ROUTE:
                    wanted = window((x,z), 8)
                    assert len(wanted) == 329 and not wanted.intersection(seen)
                    seen.update(wanted)
                    goal = (16*x+8.5, 210., 16*z+8.5)
                    c.arrivals = []
                    cpu0,_ = process_stats(pid)
                    t = monotonic()
                    c.issue(f'tp {PROBE} {goal[0]} 210 {goal[2]}')
                    c.send(13)
                    area = c.phase('target', (x,z), goal)
                    assert area['loaded'] == area['received'] == wanted
                    assert len(c.arrivals) == len(wanted) and c.batch is None
                    cpu1,rss = process_stats(pid)
                    row = dict(x=x, z=z, chunks=len(wanted),
                               first_s=round(c.arrivals[0]-t, 4),
                               full_s=round(c.arrivals[-1]-t, 4),
                               cpu_through_settle_s=round(cpu1-cpu0, 3),
                               peak_rss_kib=rss)
                    result['views'].append(row)
                    print(engine, row, flush=True)
                    packets.append(c.loaded.copy())
                    c.arrivals = None
    finally:
        os.sched_setaffinity(0, allowed)
    assert proof == digest(source)
    # Retain private captures only under the ignored build directory. No disk writes
    # from this recorder in the timed route. Compare after both processes exit.
    with (folder/'chunks.bin').open('xb') as f:
        for view in packets:
            for key, data in sorted(view.items()):
                assert struct.unpack_from('>ii', data) == key
                f.write(struct.pack('>I', len(data)))
                f.write(data)
    (folder/'run.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


def read_packets(path):
    with (path/'chunks.bin').open('rb') as f:
        for center in ROUTE:
            for key in sorted(window(center, 8)):
                size, = struct.unpack('>I', f.read(4))
                assert 8 < size <= 8*1024*1024
                data = f.read(size)
                assert len(data) == size and struct.unpack_from('>ii', data) == key
                yield data
        assert not f.read(1)


def compare_pair(left, right):
    from anvil import _registries
    from beichen_dimensions import decode
    air = {_registries()[0]['minecraft:'+k][1] for k in ('air','void_air','cave_air')}
    names = [json.loads((p/'biomes.json').read_bytes()) for p in (left,right)]
    chunks = exact = occupied = different = changed_biomes = biome_cells = height_delta = 0
    for a,b in zip(read_packets(left),read_packets(right),strict=True):
        sa,ba,ha = decode(a,names[0],24)
        sb,bb,hb = decode(b,names[1],24)
        assert len(sa) == len(sb) == 98304 and len(ba) == len(bb) == 98304
        chunks += 1
        exact += sa == sb
        biome_cells += len(ba)
        if ba != bb:
            changed_biomes += sum(x!=y for x,y in zip(ba,bb))
        height_delta += sum(abs(x-y) for x,y in zip(ha,hb,strict=True))
        for offset in range(0,len(sa),4096):
            x,y = sa[offset:offset+4096],sb[offset:offset+4096]
            if x==y:
                occupied += 4096-sum(x.count(k) for k in air)
            else:
                for i,j in zip(x,y):
                    if i not in air or j not in air:
                        occupied += 1
                        different += i!=j
    return dict(chunks=chunks, exact_state_chunks=exact, occupied=occupied, different=different,
                biome_cells=biome_cells, different_biomes=changed_biomes, abs_height_delta=height_delta)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    p.add_argument('--exe', type=Path, default=ROOT/'build/bam-amd64')
    p.add_argument('--cpus', type=int, nargs=4, required=True)
    p.add_argument('--rounds', type=int, default=3, choices=range(1,11))
    p.add_argument('--resume', action='store_true', help='Reuse complete captures in the same benchmark directory')
    args = p.parse_args()
    folder = args.directory.resolve()
    if not __debug__ or (ROOT/'build').resolve() not in folder.parents:
        p.error('Enable assertions and choose a new directory under build/')
    folder.mkdir(mode=0o700, parents=True, exist_ok=args.resume)
    runs = []
    for i in range(args.rounds):
        for engine in (('java','bam') if i%2==0 else ('bam','java')):
            path = folder/f'{engine}-{i+1}'
            if args.resume and (path/'run.json').exists():
                result = json.loads((path/'run.json').read_bytes())
                assert result['sha256']==(BUNDLE_DIGEST if engine=='java' else digest(args.exe))
                assert result['engine']==engine and result['cpus']==args.cpus
                assert [(v['x'],v['z']) for v in result['views']]==ROUTE
            else:
                result = capture(path,engine,args.exe,args.cpus)
            runs.append(dict(run=i+1,**result))
    report = dict(seed=34, view=8, simulation=3, runs=runs, pairs=[])
    for i in range(1,args.rounds+1):
        match = compare_pair(folder/f'java-{i}',folder/f'bam-{i}')
        report['pairs'].append(dict(run=i,**match))
        print(match,flush=True)
    for engine in ('java','bam'):
        pairs = []
        for i,j in combinations(range(1,args.rounds+1),2):
            result = compare_pair(folder/f'{engine}-{i}',folder/f'{engine}-{j}')
            pairs.append(dict(left=i,right=j,**result))
            print(engine,i,j,result,flush=True)
        report[engine+'_repeat'] = pairs
    (folder/'results.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':
    main()
