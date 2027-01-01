#!/usr/bin/env python3
"""Verify a local release on loopback with an isolated Anvil world and an ordinary client."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
import os
import re
import subprocess
import tomllib

from bam_save_bridge import dat
from beichen_data import FULL
from primary import verify
from reference import LOCAL, ROOT, digest


def check_cli(exe, folder):
    def run(flag):
        return subprocess.run([exe,flag],cwd=folder,check=True,capture_output=True,text=True,timeout=20).stdout
    version=run('--version').strip()
    assert version=='mc264-server-blood | Java Edition 26.4.1 | protocol 779'
    assert 'Usage: bam ' in run('--help')
    credits=run('--credits')
    assert 'Blood & Metal Contributors' in credits and 'LICENSE' in credits
    assert 'XBeichen Contributors' in credits and 'THIRD_PARTY_NOTICES' in credits
    assert not list(folder.iterdir())
    run('--generate-config')
    config=tomllib.loads((folder/'server.toml').read_text())
    assert config['motd']=='mc264-server-blood | Java 26.4.1'
    return version


def join(exe, runtime, folder, radius, legacy):
    command=[exe,'--bind','127.0.0.1','--port','0','--work-dir','.', '--world-dir','world',
             '--threads','4','--chunk-workers','4','--forwarding','none','--online-mode','false',
             '--vanilla-data',runtime,'--generator','vanilla','--seed','34','--difficulty','peaceful',
             '--gamemode','creative','--compression','512','--max-players','8','--spawn-protection','0',
             '--view-distance',str(radius),'--simulation-distance','3',
             '--workshop-tools' if legacy else '--playtest-tools']
    env=dict(os.environ,BLOOD_THREADS='4',MALLOC_ARENA_MAX='8',BAM_WORKER_SKY='1',BAM_SHARE_TERRAIN='3',
             BAM_STAGE_REGIONS='1',BAM_SAVE_BATCH_FRAMES='16',BAM_PACE_TICKS='1',BAM_BATCH_LIGHT='1',
             BAM_TERRAIN_LANES='8',BAM_FLIGHT_LEAD='2',BAM_SMOOTH_UNLOAD='1')
    log=folder/('restart.log' if legacy else 'first.log')
    with log.open('xb') as out:
        proc=subprocess.Popen(['nice','-n','16',*command],cwd=folder,env=env,stdout=out,stderr=out,
                              stdin=subprocess.DEVNULL)
        try:
            end=monotonic()+90
            while monotonic()<end and proc.poll() is None:
                content=log.read_bytes()
                match=re.search(rb'^READY port=(\d+) rcon_port=0 forwarding=none vanilla_data=yes',content,re.M)
                if match:
                    port=int(match[1])
                    assert 0<port<=65535 and b'terrain=data dimension=overworld seed=34' in content
                    result=verify(('127.0.0.1',port),radius)
                    break
                sleep(0.1)
            else:
                raise RuntimeError('Server failed to report readiness')
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=40)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                raise
        assert proc.returncode==0 and b'Clean shutdown, saved ' in log.read_bytes()
        assert (folder/'world'/'level.dat').stat().st_size>0
        return result


def empty_start(exe,runtime,folder):
    """No connections. Observe the pause save before the frame limit stops the process."""
    folder.mkdir()
    (folder/'eula.txt').write_bytes((LOCAL/'eula.txt').read_bytes())
    (folder/'server.properties').write_text('pause-when-empty-seconds=1\n')
    command=[exe,'--bind','127.0.0.1','--port','0','--work-dir','.', '--world-dir','world',
             '--threads','2','--chunk-workers','2','--forwarding','none','--online-mode','false',
             '--vanilla-data',runtime,'--generator','vanilla','--seed','34','--max-ticks','80']
    log=folder/'empty.log'
    marker=b'Server empty for 1 seconds, pausing'
    with log.open('xb') as stream:
        proc=subprocess.Popen(command,cwd=folder,stdout=stream,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
        try:
            end=monotonic()+90
            while marker not in log.read_bytes():
                assert proc.poll() is None and monotonic()<end,log.read_bytes()[-480:]
                sleep(.05)
            level=folder/'world/level.dat'
            age=dat(level)['Data']['Time']
            assert age==19 and proc.poll() is None,age
            assert proc.wait(timeout=10)==0
            output=log.read_bytes()
            assert output.count(marker)==1 and b'all_ticks count=80 ' in output
            assert b'Clean shutdown, saved ' in output and dat(level)['Data']['Time']==age
            return dict(frames=80,age=age)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=40)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    raise


def main():
    parser=ArgumentParser(description=__doc__)
    default_exe=ROOT/'build/mc264-server-amd64'
    if not default_exe.exists():
        default_exe=ROOT/'build/bam-amd64'
    parser.add_argument('--exe',type=Path,default=default_exe)
    parser.add_argument('--runtime',type=Path,default=FULL)
    parser.add_argument('--distance',type=int,choices=range(3,17),default=8)
    parser.add_argument('--output',type=Path)
    options=parser.parse_args()
    if not __debug__:
        parser.error('Assertions required')
    auth=LOCAL/'eula.txt'
    if not auth.is_file() or 'eula=true' not in auth.read_text().splitlines():
        parser.error('Use an existing accepted reference EULA')
    exe=options.exe.resolve(strict=True)
    runtime=options.runtime.resolve(strict=True)
    info=dict(binary=digest(exe))
    with TemporaryDirectory(dir=ROOT/'build',prefix='bam-check-') as tmp:
        folder=Path(tmp)
        try:
            info['version']=check_cli(exe,folder)
            (folder/'eula.txt').write_bytes(auth.read_bytes())
            info['empty']=empty_start(exe,runtime,folder/'idle')
            for key in ('first','restart'):
                info[key]=join(exe,runtime,folder,options.distance,key=='restart')
        except Exception:
            for p in sorted(folder.glob('*.log')):
                print(p.name,p.read_text(errors='replace')[-1120:])
            raise
    assert info['binary']==digest(exe)
    print(json.dumps(info,indent=2))
    if options.output:
        with options.output.open('x') as f:
            json.dump(info,f,indent=2)
            f.write('\n')


if __name__=='__main__':
    main()
