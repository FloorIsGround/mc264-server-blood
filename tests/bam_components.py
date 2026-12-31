#!/usr/bin/env python3
"""Generate local Java 26.4.1 item component samples, then run the native byte comparison."""
from argparse import ArgumentParser
from pathlib import Path
from collections import Counter
import json
import os
import struct
import subprocess

from beichen_data import FULL
from beichen_generation_trace import checked_libraries
from reference import BUNDLE_DIGEST,ROOT,digest


def audit(path):
    items=set()
    types=Counter()
    with path.open('rb') as stream:
        if stream.read(4)!=struct.pack('>I',779):
            raise ValueError('Wrong protocol')
        while header:=stream.read(12):
            item,k,n=struct.unpack('>iiI',header)
            if item not in range(-1,1686) or k not in range(123) or n>1048576 or len(stream.read(n))!=n:
                raise ValueError('Invalid sample')
            if item!=-1:
                items.add(item)
            types[k]+=1
    if len(items)!=1686 or len(types)!=123:
        raise ValueError('Incomplete registry coverage')
    return dict(bundle=BUNDLE_DIGEST,packet_data=digest(path),items=len(items),counts=types,total=sum(types.values()))


def run(folder):
    folder.mkdir(mode=0o700)
    compat=ROOT/'tests/compat'
    cp=os.pathsep.join(str(p) for p in [folder,*checked_libraries()])
    data=folder/'rows.bin'
    with (folder/'java.log').open('xb') as output:
        def java(cmd):
            subprocess.run(['nice','-n','19','ionice','-c','3',*cmd],cwd=folder,check=True,
                           timeout=110,stdout=output,stderr=subprocess.STDOUT)
        java(['javac','-J-Xmx256m','-J-XX:ActiveProcessorCount=2','-proc:none','-cp',cp,
              '-d',folder,compat/'MaterialTable.java',compat/'ComponentCheck.java'])
        java(['java','-XX:ActiveProcessorCount=2','-XX:+UseSerialGC','-Xmx1100m','-cp',cp,
              'ComponentCheck',data])
    result=audit(data)
    (folder/'coverage.json').write_text(json.dumps(result,sort_keys=True,indent=2))
    print('Java',result['items'],'items',len(result['counts']),'component types',result['total'],'values',flush=True)
    report=folder/'mismatches.txt'
    env=dict(os.environ,BAM_COMPONENT_REFERENCE=str(data),BAM_COMPONENT_REPORT=str(report),
             BAM_VANILLA_DATA=str(FULL),BLOOD_NO_VERDICT_CACHE='1')
    cmd=['nice','-n','19','ionice','-c','3','flock',ROOT/'.tools/work-check.lock',
         ROOT/'scripts/blood','--frozen','test','xb_server','-k','779 component corpus','--timeout','600']
    with (folder/'native.log').open('xb') as output:
        proc=subprocess.run(cmd,cwd=ROOT,stdout=output,stderr=subprocess.STDOUT,env=env,timeout=900)
    if not report.exists():
        raise RuntimeError('Missing report, check native.log')
    rows=report.read_text().splitlines()
    print(rows[-1],flush=True)
    proc.check_returncode()
    if rows!=[f"rows {result['total']} mismatches 0 items 1686 types 123"]:
        raise RuntimeError('Unexpected comparison totals')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path,help='Use an unused directory under the private build folder')
    output=parser.parse_args().directory.resolve()
    if not __debug__ or not output.is_relative_to((ROOT/'build').resolve()):
        parser.error('Use a private build path and enable Python assertions')
    os.umask(0o077)
    run(output)
