#!/usr/bin/env python3
"""Check the seed-34 river house across x=864 on an isolated ARM64 server."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from beichen import REPORT, candidate, fixture
from beichen_columns import registry_map, sample
from beichen_data import FULL
from beichen_dimension_columns import block_names
from beichen_dimensions import decode
from beichen_route import Traveler
from protocol import window
from reference import digest


CENTER = (53,28)
CHUNKS = [(53,27),(54,27)]


def house(packets, biomes):
    columns = {k:decode(packets[k],biomes,24)[0] for k in CHUNKS}
    return {(x,y,z):columns[x//16,z//16][(y+64)*256+(z&15)*16+(x&15)]
            for x in range(862,876) for y in range(63,71) for z in range(435,445)}


def verify(cells):
    name = block_names()
    sides = []
    for cx,cz in CHUNKS:
        counts = Counter(name(v) for (x,y,z),v in cells.items() if x//16==cx and z//16==cz)
        assert counts['oak_stairs'] and counts['cobblestone'] and counts['oak_log'], counts
        sides.append(counts)
    assert sides[1]['oak_door']==2
    return sides


def run(host, exe, probe, runtime):
    with TemporaryDirectory(dir=REPORT) as tmp:
        expected = house(sample(probe,window(CENTER,2),Path(tmp),'fresh',seed=34,runtime=runtime,
                                center=CENTER,order='wave'),registry_map())
    verify(expected)
    result = dict(binary=digest(exe),probe=digest(probe),runs=[])
    ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',host]
    with fixture(ssh,full=True) as work:
        for phase in ('fresh','reopened'):
            metrics = {}
            with candidate(host,'vanilla',4,8,reuse=work,executable=exe,metrics=metrics,
                           full=True,simulation=3,workers=4,workshop=True,worker_sky=True,
                           share_terrain=3,stage_regions=True,save_batch_frames=16,pace_ticks=True,
                           flight_lead=2,terrain_lanes=8,batch_light=True,smooth_unload=True,
                           arenas=8,guard=True) as addr:
                with closing(Traveler(addr,name='RiverObserver')) as c:
                    c.login()
                    c.phase('arrival')
                    if c.center!=CENTER:
                        c.move(857.5,100.,450.5)
                        c.phase('river', CENTER)
                    actual = house(c.loaded,c.tables['minecraft:worldgen/biome'])
            assert metrics['save_images']['failed']==0
            counts = verify(actual)
            differences = sum(actual[k]!=v for k,v in expected.items())
            print(phase,len(actual),differences,counts,flush=True)
            result['runs'].append(dict(phase=phase,blocks=len(actual),differences=differences,
                                       counts=counts,metrics=metrics))
            assert actual==expected
    assert result['binary']==digest(exe) and result['probe']==digest(probe)
    return result


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('host')
    cli.add_argument('output',type=Path)
    cli.add_argument('--exe',type=Path,default=REPORT.parent/'bam-arm64')
    cli.add_argument('--probe',type=Path,default=REPORT.parent/'bam-columns-amd64')
    cli.add_argument('--runtime',type=Path,default=FULL)
    args = cli.parse_args()
    if not __debug__ or not args.host or args.host.startswith('-') or args.output.exists():
        cli.error('Use assertions, a valid SSH host and a new report path')
    report = run(args.host,args.exe.resolve(strict=True),args.probe.resolve(strict=True),
                 args.runtime.resolve(strict=True))
    with args.output.open('x') as f:
        json.dump(report,f,indent=2)
        f.write('\n')
