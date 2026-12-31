"""Install a verified, private BeichenMC data directory on the operator's test host."""
from hashlib import sha256
import re
from tempfile import TemporaryFile
import subprocess

from reference import LOCAL, digest


FULL = LOCAL / 'beichen-full-779'


def runtime_manifest():
    # Only generated runtime files are inputs. Never transfer the bundle,
    # history, helper classes, credentials or a saved world.
    entries = []
    roots = {'worldgen', 'world', 'loot', 'data', 'menu', 'advancements', 'player'}
    total = 0
    if not FULL.is_dir() or FULL.is_symlink():
        raise ValueError('Prepare an operator-supplied runtime with beichen_registry.py --full-bundle')
    for item in sorted(FULL.rglob('*')):
        name = item.relative_to(FULL).as_posix()
        if item.is_symlink():
            raise ValueError(f'Unexpected symlink {name}')
        if item.is_dir():
            continue
        if not (item.is_file() and re.fullmatch(r'[a-zA-Z0-9_./-]+', name)
                and (name == 'meta.json' or name.split('/', 1)[0] in roots)
                and item.suffix in ('.json', '.txt', '.nbt')):
            raise ValueError(f'Unexpected runtime entry {name}')
        size = item.stat().st_size
        total += size
        if size > 32 << 20 or total > 256 << 20:
            raise ValueError('Runtime size exceeds the private test budget')
        entries.append((name, digest(item)))
    keys = {n for n, _ in entries}
    assert {'meta.json', 'data/blocks.json', 'data/packets.json', 'menu/recipes.json',
            'worldgen/worldgen/noise_settings/overworld.json'} <= keys
    print('Verified', len(entries), 'private runtime files,', total, 'bytes', flush=True)
    manifest = ''.join(f'{h}  {n}\n' for n, h in entries).encode()
    return manifest, sha256(manifest).hexdigest(), [n for n, _ in entries]


def install(ssh):
    manifest, key, files = runtime_manifest()
    create = f'''set -eu; umask 077
mkdir -p "$HOME/bloodcraft/beichen/data"
cd "$HOME/bloodcraft/beichen/data"
if [ -d {key} ]; then
    cd {key}
    echo '{key}  SHA256SUMS' | sha256sum --check --quiet
    sha256sum -c --quiet SHA256SUMS
    echo verified
else
    mktemp -d stage.XXXXXXXX
fi'''
    staging = subprocess.check_output(ssh + [create], text=True).strip()
    if staging == 'verified':
        return key
    if not re.fullmatch(r'stage\.[a-zA-Z0-9]{8}', staging):
        raise RuntimeError('Unexpected runtime stage')
    start = f'set -eu; umask 077; cd "$HOME/bloodcraft/beichen/data/{staging}"\n'
    try:
        with TemporaryFile(dir=LOCAL) as names:
            names.write(b''.join(n.encode() + b'\0' for n in files))
            names.seek(0)
            with subprocess.Popen(['tar', '-C', FULL, '-czf', '-', '--null', '-T', '-'],
                                  stdin=names, stdout=subprocess.PIPE) as tar:
                subprocess.run(ssh + [start + 'tar xzf - --no-same-owner'], stdin=tar.stdout, check=True)
                if tar.wait():
                    raise RuntimeError('Runtime archive failed')
        commit = start + f'''cat >SHA256SUMS
echo '{key}  SHA256SUMS' | sha256sum -c --quiet
sha256sum -c --quiet SHA256SUMS
cd ..
test ! -e {key}
mv -T {staging} {key}'''
        subprocess.run(ssh + [commit], input=manifest, check=True)
    except BaseException:
        subprocess.run(ssh + [f'cd "$HOME/bloodcraft/beichen/data" && rm -rf -- {staging}'], check=False)
        raise
    print('ARM64 private runtime', key[:12], flush=True)
    return key
