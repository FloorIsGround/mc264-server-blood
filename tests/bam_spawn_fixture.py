"""Optional private spawn template for repeated ARM64 packet trials.

Every case still starts a new process and owns a distinct save. Only ordinary
seed-34 lab sessions opt into this path. Cold flight, persistence, permissions
during startup and Hardcore use their own fixture setup.
"""
from contextlib import contextmanager
from pathlib import PurePosixPath
import os
import re
import subprocess

from beichen import candidate,fixture
from reference import digest


OPTION='BAM_LAB_SPAWN'
SHARE={'rules','survival','commands','movement','inventory','recipe_book','game_modes',
       'mining','world_rules','recovery'}
LABEL=r'beichen\.[a-zA-Z0-9]{8}'


def environment(group,label):
    # A caller's environment must not opt a cold suite into the warm path.
    env=os.environ.copy()
    env.pop(OPTION,None)
    if label and group in SHARE:
        env[OPTION]=label
    return env


def directory(path):
    label=PurePosixPath(path).name
    if not re.fullmatch(LABEL,label):
        raise ValueError('Invalid private lab directory')
    return label


def copy_spawn(ssh,destination,exe,source):
    target=directory(destination)
    if not re.fullmatch(LABEL,source) or source==target:
        raise ValueError('Invalid spawn source')
    # Both directories must belong to the isolated test root. Leave existing
    # saves, including a second launch inside the same test, strictly alone.
    command=f'''set -eu
cd "$HOME/bloodcraft/probes"
test -d {target} && test ! -L {target} || exit 1
test -d {source} && test ! -L {source} || exit 1
test ! -e {target}/world
test ! -L {target}/world
test "$(cat {source}/.spawn-build)" = "{digest(exe)}"
test -f {source}/world/level.dat
test -z "$(find {source}/world ! -type f ! -type d -print -quit)"
cd {source}
sha256sum --quiet -c .spawn-sha
cp -R --reflink=auto -- world ../{target}/world
cd ../{target}
sha256sum --quiet -c ../{source}/.spawn-sha'''
    subprocess.run([*ssh,command],check=True,timeout=30)
    print('Isolated copy of empty ARM64 spawn verified',flush=True)


@contextmanager
def prepared(args):
    if not args.reuse_spawn:
        yield None
        return
    ssh=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8',args.host]
    with fixture(ssh,full=True) as work:
        label=directory(work[0])
        binary=digest(args.exe)
        with candidate(args.host,'vanilla',4,8,simulation=3,full=True,reuse=work,
                       workers=4,worker_sky=True,share_terrain=3,stage_regions=True,
                       save_batch_frames=16,terrain_lanes=8,flight_lead=2,batch_light=True,
                       smooth_unload=True,arenas=8,guard=True,executable=args.exe):
            # Close before any client joins. Never copy a running writer.
            pass
        assert digest(args.exe)==binary
        seal=f'''set -eu
umask 077
cd "$HOME/bloodcraft/probes"
test ! -L {label}
cd {label}
test -s world/level.dat
test -z "$(find world ! -type f ! -type d -print -quit)"
test -z "$(find world -path '*/players/*' -type f -print -quit)"
test -z "$(find world -name '*.pending' -print -quit)"
test ! -e .spawn-sha && test ! -L .spawn-sha || exit 1
test ! -e .spawn-build && test ! -L .spawn-build || exit 1
find world -type f -exec sha256sum -- {{}} + >.spawn-sha
sha256sum --quiet -c .spawn-sha
echo {binary} >.spawn-build'''
        subprocess.run([*ssh,seal],check=True,timeout=30)
        yield label
