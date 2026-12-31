#!/usr/bin/env python3
"""Check a split tree across a saved region boundary in private ARM64 worlds."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import struct
import subprocess

from anvil import _registries
from beichen import REPORT, candidate, fixture
from beichen_data import FULL
from beichen_dimension_columns import block_names
from beichen_dimensions import decode
from beichen_route import Traveler
from protocol import window
from reference import digest
from reference_water import changes


NORTH, SOUTH = (72, 63), (72, 64)
TRUNK = (1160, 77, 1023)
TIP = (1160, 82, 1024)


def unpack(p):
    x, y, z = p >> 38, p & 4095, (p >> 12) & 67108863
    return x, y-4096 if y >= 2048 else y, z-67108864 if z >= 33554432 else z


def expected(probe, runtime):
    with TemporaryDirectory(dir=REPORT) as tmp:
        keys, out = Path(tmp)/'keys', Path(tmp)/'crowns'
        keys.write_bytes(struct.pack('>ii', *NORTH))
        subprocess.run(['nice','-n','18',probe,runtime,'34',keys,out,'overworld','crowns'],
                       cwd=tmp,env=dict(os.environ,BLOOD_THREADS='1'),check=True,timeout=90)
        data = out.read_bytes()
    n, = struct.unpack_from('>I', data)
    assert n <= 8192
    rows = struct.unpack('>'+str(n)+'q',data[4:])
    pos, selected = 0, []
    while pos < n:
        root, leaf, log, witness, slot, length = rows[pos:pos+6]
        assert 0 < length <= n-pos-6 and 0 <= slot < 9 and slot != 4
        if unpack(root) == TRUNK and slot == 7:
            selected.append(rows[pos:pos+6+length])
        pos += 6+length
    row, = selected
    cells = {(16*SOUTH[0]+(v&15), ((v>>8)&511)-64, 16*SOUTH[1]+((v>>4)&15)):v>>17 for v in row[6:]}
    name = block_names()
    assert len(cells)==21 and TIP in cells and all(name(k)=='birch_leaves' for k in cells.values())
    assert row[2] == _registries()[0]['minecraft:birch_log'][1]
    return row, cells


class Surveyor(Traveler):
    def __init__(self, addr, name):
        super().__init__(addr, name=name)
        self.updates = {}

    def recv(self):
        kind, raw = super().recv()
        if self.state == 'play' and kind in (9,87):
            for x,y,z,state in changes(kind,raw):
                if (x//16,z//16) in (NORTH,SOUTH):
                    self.updates[x,y,z] = state
        return kind,raw

    def read_tree(self, center, cells):
        self.login()
        self.phase('join')
        if self.center != center:
            self.move(center[0]*16+8.5,120.,center[1]*16+8.5)
            self.phase('tree',center)
        assert self.loaded.keys()==window(center,2)
        columns = {k:decode(self.loaded[k],self.tables['minecraft:worldgen/biome'],24)[0] for k in (NORTH,SOUTH)}
        def read(p):
            x,y,z=p
            return self.updates.get(p, columns[x//16,z//16][(y+64)*256+(z&15)*16+(x&15)])
        return read(TRUNK), {p:read(p) for p in cells}


def run(host, exe, probe, runtime):
    row,cells = expected(probe,runtime)
    ssh = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',host]
    sessions = []
    result = dict(binary=digest(exe),probe=digest(probe),sessions=sessions)
    options = dict(full=True, simulation=3, workers=4, workshop=True, worker_sky=True,
                   share_terrain=3, stage_regions=True, save_batch_frames=16, pace_ticks=True,
                   flight_lead=2, terrain_lanes=8, batch_light=True, smooth_unload=True,
                   arenas=8, guard=True)
    with fixture(ssh,full=True) as work:
        def visit(label, center):
            metrics = {}
            with candidate(host,'vanilla',4,8,reuse=work,executable=exe,metrics=metrics,**options) as addr:
                with closing(Surveyor(addr,'Crown'+label)) as c:
                    log, states = c.read_tree(center,cells)
            assert metrics['save_images']['failed']==0
            count = sum(states[p]==v for p,v in cells.items())
            sessions.append(dict(label=label,root=log,matched=count,metrics=metrics))
            print(label, 'root',log,'matching leaves',count,flush=True)
            return log,states

        # Recreate the old frontier without acquiring or modifying a playtest
        # save. All three processes share only this invocation's scratch world.
        _,old = visit('South',SOUTH)
        assert not any(old.values())
        subprocess.run(ssh+[f"""set -eu
cd {work[0]}/world/dimensions/minecraft/overworld/region
test -s r.2.2.mca && test -s r.2.1.mca
test ! -e initial-north.mca
mv r.2.1.mca initial-north.mca"""], check=True)
        for label in ('North','Reopen'):
            root,states = visit(label,NORTH)
            assert root==row[2] and states==cells,(label,root,states)
    assert result['binary']==digest(exe) and result['probe']==digest(probe)
    return result


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('output',type=Path)
    parser.add_argument('--exe',type=Path,default=REPORT.parent/'bam-arm64')
    parser.add_argument('--probe',type=Path,default=REPORT.parent/'bam-columns-amd64')
    parser.add_argument('--runtime',type=Path,default=FULL)
    args=parser.parse_args()
    if not __debug__ or not args.host or args.host.startswith('-') or args.output.exists():
        parser.error('Use assertions, an SSH destination and a new report path')
    report=run(args.host,args.exe.resolve(strict=True),args.probe.resolve(strict=True),args.runtime.resolve(strict=True))
    with args.output.open('x') as f:
        json.dump(report,f,indent=2)
        f.write('\n')
