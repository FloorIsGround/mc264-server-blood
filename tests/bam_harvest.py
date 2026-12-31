#!/usr/bin/env python3
"""Build a private 26.4.1 harvest matrix and compare it with native gameplay metadata."""
from argparse import ArgumentParser
from pathlib import Path
import json
import os
import struct
import subprocess

from beichen_data import FULL
from beichen_generation_trace import checked_libraries
from reference import BUNDLE_DIGEST,ROOT,digest


def capture(folder):
    folder.mkdir(mode=0o700)
    compat=ROOT/'tests/compat'
    cp=os.pathsep.join(str(p) for p in [folder,*checked_libraries()])
    data=folder/'harvest.bin'
    with (folder/'java.log').open('xb') as stream:
        def invoke(*argv):
            subprocess.run(['nice','-n','19','ionice','-c','3',*argv],cwd=folder,stdout=stream,
                           stderr=subprocess.STDOUT,check=True,timeout=150)
        invoke('javac','-J-Xmx256m','-J-XX:ActiveProcessorCount=2','-proc:none','-cp',cp,
               '-d',folder,compat/'MaterialTable.java',compat/'HarvestCheck.java')
        invoke('java','-XX:ActiveProcessorCount=2','-XX:+UseSerialGC','-Xmx1100m','-cp',cp,'HarvestCheck',data)
    with data.open('rb') as rows:
        protocol,states,count=struct.unpack('>iii',rows.read(12))
        assert protocol==779 and states==37840 and 30<=count<=1686
        flags=rows.read(5*states)[4::5]
        assert set(flags)=={0,1}
        tools=[]
        for _ in range(count):
            item,wear,creative=struct.unpack('>ii?',rows.read(9))
            assert 0<=item<1686 and 0<=wear<=65535
            assert len(rows.read(5*states))==5*states
            tools.append([item,wear,creative])
        assert len({i for i,_,_ in tools})==count and tools[0][0]==0 and not rows.read()
    xp=folder/'experience.tsv'
    assert len(xp.read_text().splitlines())==23
    result=dict(bundle=BUNDLE_DIGEST,data=digest(data),experience=digest(xp),states=states,requires=sum(flags),tools=tools)
    (folder/'coverage.json').write_text(json.dumps(result,sort_keys=True,indent=2))
    print(states,'states,',sum(flags),'require a tool,',count,'held stacks,',states*count,'pairs',flush=True)


def compare(folder):
    data=folder/'harvest.bin'
    result=json.loads((folder/'coverage.json').read_bytes())
    assert result['bundle']==BUNDLE_DIGEST and digest(data)==result['data']
    xp=folder/'experience.tsv'
    assert digest(xp)==result['experience']
    report=folder/'mismatches.txt'
    env=dict(os.environ,BAM_HARVEST_REFERENCE=str(data),BAM_HARVEST_REPORT=str(report),
             BAM_VANILLA_DATA=str(FULL),BAM_EXPERIENCE_REFERENCE=str(xp),BLOOD_NO_VERDICT_CACHE='1')
    cmd=['nice','-n','19','ionice','-c','3','flock',ROOT/'.tools/work-check.lock',
         ROOT/'scripts/blood','--frozen','test','xb_server','-k','779 mining matrix','--engine','native','--timeout','600']
    with (folder/'native.log').open('xb') as output:
        proc=subprocess.run(cmd,cwd=ROOT,stdout=output,stderr=subprocess.STDOUT,env=env,timeout=900)
    if not report.exists():
        raise RuntimeError('Missing native report, check native.log')
    totals=report.read_text().splitlines()
    print(totals[-1],flush=True)
    proc.check_returncode()
    assert totals==[f"states {result['states']} tools {len(result['tools'])} pairs {result['states']*len(result['tools'])} mismatches 0"]


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--capture-only',action='store_true')
    args=parser.parse_args()
    output=args.directory.resolve()
    if not __debug__ or not output.is_relative_to((ROOT/'build').resolve()):
        parser.error('Use a fresh output directory under build with assertions enabled')
    os.umask(0o077)
    capture(output)
    if not args.capture_only:
        compare(output)
