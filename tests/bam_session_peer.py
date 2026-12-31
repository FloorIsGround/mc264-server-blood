#!/usr/bin/env python3
"""Cross-check native login and fragmented streams on private pipes with the supplied Java codecs."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import re
import shlex
import subprocess

from beichen_generation_trace import checked_libraries
from reference import ROOT


@contextmanager
def peer(exe,host):
    if host is None:
        yield exe
        return
    ssh=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=8',host]
    temp=subprocess.check_output([*ssh,'umask 077 && mktemp -d /tmp/bam-peer.XXXXXXXX'],text=True).strip()
    if not re.fullmatch(r'/tmp/bam-peer\.[a-zA-Z0-9]{8}',temp):
        raise RuntimeError('Unexpected test directory')
    binary=temp+'/peer'
    try:
        raw=exe.read_bytes()
        subprocess.run([*ssh,f'umask 077 && cat > {binary} && chmod 700 {binary}'],input=raw,check=True)
        assert subprocess.check_output([*ssh,'sha256sum '+binary],text=True).split()[0]==sha256(raw).hexdigest()
        local=exe.parent/'remote'
        local.write_text('#!/bin/sh\nexec '+shlex.join(ssh+[binary])+' "$1"\n')
        local.chmod(0o700)
        yield local
    finally:
        subprocess.run([*ssh,f'unlink {binary} && rmdir {temp}'],check=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--engine',type=Path,default=ROOT/'engine')
    parser.add_argument('--host',help='Run the native half on an isolated Linux ARM64 device')
    args=parser.parse_args()
    if args.host is not None and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.@-]*',args.host):
        parser.error('Invalid host')
    source=(args.engine/'pkg/xb_http_tls/c_shim/bam_session.c').resolve(strict=True)
    tests=ROOT/'tests/compat'
    with TemporaryDirectory(prefix='peer-',dir=ROOT/'build') as temp:
        folder=Path(temp)
        exe=folder/'pipe-peer'
        classpath=os.pathsep.join(str(p) for p in [folder,*checked_libraries()])
        compiler=['cc']
        env=dict(os.environ)
        if args.host:
            tool=ROOT/'.tools/fedora/usr'
            env['PATH']=str(tool/'bin')+os.pathsep+env['PATH']
            env['LD_LIBRARY_PATH']=str(tool/'lib64')
            compiler=[ROOT/'scripts/clang','--target=aarch64-linux-gnu']
        def run(*cmd,environment=None):
            subprocess.run(['nice','-n','19','ionice','-c','3',*cmd],check=True,cwd=folder,timeout=90,env=environment)
        run(*compiler,'-std=c11','-Wall','-Wextra','-Werror','-O1',source,
            tests/'session_peer.c','-lcrypto','-pthread','-o',exe,environment=env)
        run('javac','-J-Xmx128m','-J-XX:ActiveProcessorCount=1','-proc:none','-cp',classpath,
            '-d',folder,tests/'SessionPeer.java')
        with peer(exe,args.host) as program:
            run('java','-Xmx192m','-XX:ActiveProcessorCount=1','-cp',classpath,'SessionPeer',program)


if __name__=='__main__':
    main()
