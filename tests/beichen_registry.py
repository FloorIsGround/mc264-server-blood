#!/usr/bin/env python3
"""Build private protocol tables or the full runtime from an operator's local 26.4.1 bundle."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from reference import BUNDLE, BUNDLE_DIGEST, LOCAL, ROOT, digest


FORTRESS_DIGEST = '16a9b0965c3fbafe8aa0d28b27b2c35b87d45fd0e16f1ca56543c838db297999'


def add_fortress_runtime(bundle, target):
    """Extract oriented geometry from the operator's bundle. No Java runs on the box."""
    from tempfile import TemporaryDirectory
    meta = json.loads((target/'meta.json').read_text())
    if (target.is_symlink() or not (target/'worldgen').is_dir() or (target/'worldgen').is_symlink()
            or meta['protocol_version'] != 779 or meta['world_version'] != 5141):
        raise ValueError('Expected the complete private 26.4.1 runtime')
    path = target / 'worldgen/fortress-pieces.json'
    if path.is_symlink() or path.exists():
        if path.is_symlink() or not path.is_file() or digest(path) != FORTRESS_DIGEST:
            raise ValueError('Unexpected existing geometry file, preserving it')
        return
    with TemporaryDirectory(prefix='pieces-', dir=target) as tmp:
        src = Path(tmp) / path.name
        env = dict(os.environ, SERVER_JAR=str(bundle), FORTRESS_OUTPUT=str(src))
        subprocess.run([ROOT/'tests/compat/check.sh', '--fortress'], check=True, cwd=ROOT, env=env, timeout=180)
        if digest(src) != FORTRESS_DIGEST:
            raise ValueError('Unexpected fortress shapes from this 26.4.1 bundle')
        os.link(src, path)


BASTION_DIGEST = 'c0c8efe0f0c9708b05b91ee788ab16215edec7dcba5784e523c82487472b99e1'


VILLAGE_DIGEST = 'ec3cdc8607e1ee9e7c3c7b7a1a5b4636236c2700c9864501bb9073d066a97193'
PRE_DEFAULT_VILLAGE_DIGEST = '92967b37340708509378273e8696ffb5088ebbac4cacc28b05ea76ca0b9a1135'
EARLY_VILLAGE_DIGEST = '2acf268b35894723e14a1398617e6abceb238d9596ac24511aa208438c2061c6'


JIGSAW_DIGEST = 'f5ce639445cb11669139d8390c809bd6b9e8d4e40f5d8fcd434d42da85d1e1f0'
CONTAINER_JIGSAW_DIGEST = 'b8142e1e289e196e4eed1cfc60b19753bb8a77e6e575d2f42fd6a10e8fbc9b91'
ORIENTED_JIGSAW_DIGEST = 'f3da5cb8aaea76a1aaa80b76ca8764eaaa0cfaa087c396094234fbcec5d7c47b'
EARLY_JIGSAW_DIGEST = 'e1e8485f76b11667ce4a7964e8d4db215ee9dceb51534b3f99b9f78e6909d4da'


HOLD_DIGEST = 'b7d4662e6884e08f0543f8237900c15feaeb1010fc808820d1fb977b7ea7d8ac'


SCATTERED_DIGEST = '1830463f052ddc0a498e7affccdc5ea5d575669e93dca13e8e5ecb1c0735fff6'
PRE_RAIL_SCATTERED_DIGEST = '6b5e5434131536946db14e33cf3b223fda94aa915b3ed4dc2abbae6ae134490c'
ROOM_SCATTERED_DIGEST = '8e918e10e9c6a1b4f4720948f13d23e345323bf4d62e6baee887952d0d5ebc74'
EARLY_SCATTERED_DIGEST = '8622254dcf69899e48142125371b6f32724f430ec21ed53d6cc8b231d4e8254c'


def add_scattered_runtime(target):
    from beichen_scattered_data import export
    add_template_index(target, 'scattered', SCATTERED_DIGEST, export,
                       (EARLY_SCATTERED_DIGEST, ROOM_SCATTERED_DIGEST, PRE_RAIL_SCATTERED_DIGEST))


TEMPLE_DIGEST = '266b374e37c90eaf7c7be7d4471b3cf6f8f772414539b1daf762440bb3660b22'


def add_temple_runtime(bundle, target):
    def export(_root, path):
        env = dict(os.environ, SERVER_JAR=str(bundle.resolve()), TEMPLE_OUTPUT=str(path.resolve()))
        subprocess.run([ROOT/'tests/compat/check.sh','--temple-stencils'], check=True, cwd=ROOT, env=env, timeout=180)
        return path.stat().st_size
    add_template_index(target, 'temple', TEMPLE_DIGEST, export)


MONUMENT_DIGEST = '594f2e1dd5af7fb77bcbeb740245cf6458555c328e5353aa2880d36b5af07ae7'


def add_monument_runtime(bundle, target):
    def export(_root, path):
        env = dict(os.environ, SERVER_JAR=str(bundle.resolve()), MONUMENT_OUTPUT=str(path.resolve()))
        subprocess.run([ROOT/'tests/compat/check.sh','--monument-stencils'], check=True, cwd=ROOT, env=env, timeout=180)
        return path.stat().st_size
    add_template_index(target, 'monument', MONUMENT_DIGEST, export)


def add_stronghold_runtime(bundle, target):
    def export(_root, path):
        env = dict(os.environ, SERVER_JAR=str(bundle.resolve()), STRONGHOLD_OUTPUT=str(path.resolve()))
        subprocess.run([ROOT/'tests/compat/check.sh','--stronghold-rooms'], check=True, cwd=ROOT, env=env, timeout=180)
        return path.stat().st_size
    add_template_index(target, 'stronghold', HOLD_DIGEST, export)


def add_jigsaw_runtime(target):
    from beichen_jigsaw_data import export
    add_template_index(target, 'jigsaw', JIGSAW_DIGEST, export,
                       (EARLY_JIGSAW_DIGEST, ORIENTED_JIGSAW_DIGEST, CONTAINER_JIGSAW_DIGEST))


def add_bastion_runtime(target):
    from beichen_bastion_data import export
    add_template_index(target, 'bastion', BASTION_DIGEST, export)


def add_village_runtime(target):
    from beichen_village_data import export
    add_template_index(target, 'village', VILLAGE_DIGEST, export,
                       (EARLY_VILLAGE_DIGEST, PRE_DEFAULT_VILLAGE_DIGEST))


def add_template_index(target, name, expected, export, previous=None):
    """Index templates from this verified private pack. Keep prior local files intact."""
    meta = json.loads((target/'meta.json').read_text())
    root = target/'worldgen'
    if (target.is_symlink() or root.is_symlink() or not root.is_dir() or
            meta['protocol_version'] != 779 or meta['world_version'] != 5141):
        raise ValueError('Expected the complete private 26.4.1 runtime')
    file = root/f'{name}-index.json'
    replace = False
    if file.is_symlink() or file.exists():
        if file.is_symlink() or not file.is_file():
            raise ValueError(f'Preserving a local, unrecognized {name} index')
        current = digest(file)
        if current == expected:
            return
        known = previous if isinstance(previous,tuple) else (previous,)
        if current not in known:
            raise ValueError(f'Preserving a local, unrecognized {name} index')
        replace = True
    with tempfile.TemporaryDirectory(dir=target, prefix='index-') as work:
        path = Path(work)/file.name
        size = export(root, path)
        if digest(path) != expected:
            raise ValueError('Template index does not match the supplied 26.4.1 runtime')
        if replace:
            if file.is_symlink() or digest(file) != current:
                raise ValueError(f'Preserving a changed {name} index')
            os.replace(path,file)
        else:
            os.link(path, file)
        print(f'Indexed {name} templates,', size, 'bytes')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--full-bundle', type=Path, help='Use this local 26.4.1 bundle for the full test runtime')
    parser.add_argument('--add-fortresses', action='store_true',
                        help='Add the local 26.4.1 fortress table to an existing full runtime')
    parser.add_argument('--add-bastions', action='store_true',
                        help='Index the local templates in an existing full runtime')
    parser.add_argument('--add-villages', action='store_true',
                        help='Index village, outpost and camp templates and resident profiles in the full runtime')
    parser.add_argument('--add-monuments', action='store_true',
                        help='Prepare the private monument masonry and room geometry')
    parser.add_argument('--add-temples', action='store_true',
                        help='Prepare the private hut and temple shape data')
    parser.add_argument('--add-scattered', action='store_true',
                        help='Index non-jigsaw structures from the local runtime')
    parser.add_argument('--add-strongholds', action='store_true',
                        help='Prepare the local stronghold door and furnishing data')
    parser.add_argument('--add-jigsaws', action='store_true',
                        help='Index the city, chamber and trail templates in the full runtime')
    args = parser.parse_args()
    full = args.full_bundle is not None
    upgrade = args.add_fortresses or args.add_bastions or args.add_villages or args.add_jigsaws or args.add_strongholds or args.add_scattered or args.add_temples or args.add_monuments
    if upgrade and not full:
        parser.error('Choose the operator-supplied bundle with --full-bundle')
    bundle = (args.full_bundle or BUNDLE).absolute()
    # Match the dedicated reference harness. Never create an acceptance file.
    eula = LOCAL / 'eula.txt'
    if not eula.is_file() or 'eula=true' not in eula.read_text().splitlines():
        raise SystemExit('Missing accepted EULA in .tools/reference/eula.txt')
    if bundle.is_symlink() or not bundle.is_file() or digest(bundle) != BUNDLE_DIGEST:
        raise SystemExit('Expected the official 26.4.1 server bundle')
    source = ROOT / 'engine/pkg/xb_extract/registry_source.blood'
    out = LOCAL / ('beichen-full-779' if full else 'beichen-779')
    if args.add_fortresses:
        add_fortress_runtime(bundle, out)
    if args.add_bastions:
        add_bastion_runtime(out)
    if args.add_villages:
        add_village_runtime(out)
    if args.add_jigsaws:
        add_jigsaw_runtime(out)
    if args.add_monuments:
        add_monument_runtime(bundle, out)
    if args.add_temples:
        add_temple_runtime(bundle, out)
    if args.add_scattered:
        add_scattered_runtime(out)
    if args.add_strongholds:
        add_stronghold_runtime(bundle, out)
    if upgrade:
        return
    if out.exists():
        raise SystemExit('Keep the existing fixture. Choose a fresh output directory to regenerate.')
    # MIT XBeichen Contributors. Only unescape Blood's doubled backslashes.
    # The protocol-only mode relies on the client's matching core pack.
    helper = source.read_text().split('"""')[1].replace('\\\\', '\\')
    assert 'public class XbRegistries' in helper or 'public final class XbRegistries' in helper
    if not full:
        helper = helper.replace('e.data().map(Tag::toString).orElse("")', '""')
        start = helper.index('         DataComponentMap components = item.components();')
        end = helper.index('         items.add(ij);', start)
        helper = helper[:start] + helper[end:]
        helper = helper.replace('         dumpRequiresCorrectTool(lootDir);', '')
        assert 'DataComponentMap components = item.components()' not in helper and 'e.data().map(' not in helper
    jvm = ['nice', '-n', '18', 'ionice', '-c', '3', 'java', '-XX:ActiveProcessorCount=2',
           '-XX:+UseSerialGC', '-Xms96m', '-Xmx1536m', '-Duser.timezone=UTC']
    with tempfile.TemporaryDirectory(dir=LOCAL, prefix='beichen-reports-') as scratch:
        folder = Path(scratch)
        target = folder / 'registry'
        sources = [folder / 'XbRegistries.java']
        sources[0].write_text(helper)
        if full:
            layout = source.with_name('layout_source.blood')
            sources.append(folder / 'XbLayout.java')
            sources[1].write_text(layout.read_text().split('"""')[1].replace('\\\\', '\\'))
        for name in ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES'):
            shutil.copyfile(ROOT / name, folder / name)
        # Operate on a verified private copy and leave the supplied JAR unchanged.
        input_jar = folder / 'input.jar'
        shutil.copyfile(bundle, input_jar)
        if digest(input_jar) != BUNDLE_DIGEST:
            raise ValueError('Input bundle changed during read')
        subprocess.run([*jvm, f'-Djava.io.tmpdir={folder}', '-DbundlerMainClass=net.minecraft.data.Main',
                        '-jar', input_jar, '--all' if full else '--reports', '--output', 'reports-out'],
                       cwd=folder, check=True, timeout=540)
        jar = folder / 'versions/26.4.1/server-26.4.1.jar'
        libraries = sorted((folder / 'libraries').rglob('*.jar'))
        assert jar.is_file() and libraries
        cp = os.pathsep.join(str(p) for p in [folder, jar, *libraries])
        subprocess.run(['nice', '-n', '18', 'javac', '-J-XX:ActiveProcessorCount=1', '-J-Xmx256m',
                        '-proc:none', '-cp', cp, '-d', folder, *sources], cwd=folder, check=True, timeout=120)
        subprocess.run([*jvm, f'-Djava.io.tmpdir={folder}', '-cp', cp, 'XbRegistries', target],
                       cwd=folder, check=True, timeout=240)
        if full:
            subprocess.run([*jvm, f'-Djava.io.tmpdir={folder}', '-cp', cp, 'XbLayout',
                            target, folder / 'reports-out', jar], cwd=folder, check=True, timeout=240)
            assert (target / 'worldgen').is_dir() and (target / 'menu/recipes.json').is_file()
            add_fortress_runtime(bundle, target)
            add_bastion_runtime(target)
            add_village_runtime(target)
            add_jigsaw_runtime(target)
            add_scattered_runtime(target)
            add_temple_runtime(bundle, target)
            add_monument_runtime(bundle, target)
            add_stronghold_runtime(bundle, target)
        else:
            for name in ('packets.json', 'registries.json'):
                shutil.copyfile(folder / 'reports-out/reports' / name, target / 'data' / name)
        entries = json.loads((target / 'data/synced_registries.json').read_text())['registries']
        assert len(entries) == 34 and full == any(e['data'] for r in entries for e in r['entries'])
        meta = json.loads((target / 'meta.json').read_text())
        assert meta['protocol_version'] == 779 and meta['world_version'] == 5141
        print(f"Protocol {meta['protocol_version']}, {len(entries)} registries, full runtime {full}")
        target.chmod(0o700)
        target.rename(out)


if __name__ == '__main__':
    main()
