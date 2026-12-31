#!/usr/bin/env python3
"""Compare initial farm animals with the clean 26.4.1 seed-34 entity region.

Run after preparing Blood & Metal, the full private runtime and the stopped
seed-34 Java world. No network or running server is needed. The Java world
already advanced a few hundred ticks, so only compare position and yaw for
animals with zero motion and OnGround false. The pair of species and saved
random follow-range bonus is unique in this sample. This allows matching
groups even when an animal crossed into a different column.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import fcntl
import json
import os
import shutil
import struct
import subprocess

from anvil import read_entities
from beichen_data import FULL
from reference import ROOT
from region_transport import DEFAULT

KINDS = {'minecraft:cow', 'minecraft:pig', 'minecraft:sheep', 'minecraft:chicken'}
REPORT = ROOT / 'build/beichen'


def bonus(record):
    return next(m['amount'] for attr in record['attributes']
                if attr['id'] == 'minecraft:follow_range'
                for m in attr['modifiers'] if m['id'] == 'minecraft:random_spawn_bonus')


def native(probe):
    for line in probe.read_text().splitlines():
        kind, x, y, z, yaw, age, color, vis, sound, left, delta = line.split()
        if kind not in KINDS or left not in ('true', 'false'):
            raise ValueError('Unexpected census entry')
        yield (kind, float(delta)), (
            float(x), float(y), float(z), struct.unpack('>f', struct.pack('>f', float(yaw)))[0],
            int(age), int(color), vis, sound, left == 'true')


def reference(directory):
    saved, stationary = {}, set()
    for x in range(-10, 11):
        for z in range(-10, 11):
            for m in read_entities(directory, x, z):
                if m['id'] not in KINDS:
                    continue
                key = m['id'], bonus(m)
                assert key not in saved
                if not m['OnGround'] and not any(m['Motion']):
                    stationary.add(key)
                saved[key] = (*m['Pos'], m['Rotation'][0], m['Age'],
                              m.get('Color', 0), m.get('variant', '-'),
                              m.get('sound_variant', '-'), bool(m['LeftHanded']))
    assert len(saved) == 54 and len(stationary) == 43, 'Use the clean reference entity directory'
    return saved, stationary


def species(records):
    return dict(Counter(k[0].split(':')[1] for k in records))


def compare(probe, saved, stationary):
    rows = list(native(probe))
    found = dict(rows)
    assert len(found) == len(rows) and found
    paired = saved.keys() & found.keys()
    report = {
        'species': species(found),
        'extra': len(found) - len(paired),
        'species_and_bonus': [len(paired), len(saved)],
        'stationary_position_yaw': [sum(found[k][:4] == saved[k][:4] for k in paired & stationary),
                                    len(stationary)],
        'stationary_age': [sum(found[k][4] == saved[k][4] for k in paired & stationary), len(stationary)],
        'age_class': [sum((found[k][4] < 0) == (saved[k][4] < 0) for k in paired), len(paired)],
    }
    sheep = {k for k in paired if k[0] == 'minecraft:sheep'}
    for i, (name, cohort) in enumerate([('color', sheep), ('variant', paired - sheep),
                                         ('sound', paired - sheep), ('left', paired)], 5):
        report[name] = [sum(found[k][i] == saved[k][i] for k in cohort), len(cohort)]
    return report


def capture(folder):
    # The probe deliberately replays population on the copied terrain. Never
    # expose the reference save directory or existing entity files to it.
    region = folder / 'stored/dimensions/minecraft/overworld/region'
    region.mkdir(parents=True)
    for rx in (-1, 0):
        for rz in (-1, 0):
            src = DEFAULT / f'r.{rx}.{rz}.mca'
            if not src.is_file() or src.is_symlink() or src.stat().st_size > 16 << 20:
                raise ValueError('Missing or unexpected reference region file')
            shutil.copyfile(src, region / src.name)
    biome_files = list((FULL / 'worldgen/worldgen/biome').glob('*.json'))
    assert biome_files, 'Prepare the full 26.4.1 runtime first'
    for path in biome_files:
        attrs = json.loads(path.read_bytes()).get('attributes', {})
        assert attrs.get('minecraft:gameplay/creature_world_gen_spawn_probability', .1) <= .1
    env = dict(os.environ, XBEICHEN_VANILLA_DATA=str(FULL),
               XBEICHEN_POPULATION_DIR=str(folder), BLOOD_THREADS='1')
    with (ROOT / '.tools/work-check.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run([ROOT / 'scripts/blood', '--frozen', 'test',
                        'pkg/xb_server/population_probe_tests.blood', '--engine', 'native'],
                       env=env, cwd=ROOT, check=True, timeout=480)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--traces', type=Path, help='Reuse fresh.txt and saved-surface.txt from a previous run')
    args = parser.parse_args()
    saved, stationary = reference(DEFAULT.parent / 'entities')
    if not args.traces:
        REPORT.mkdir(parents=True, exist_ok=True)
    with (nullcontext(args.traces) if args.traces else TemporaryDirectory(dir=REPORT)) as work:
        folder = Path(work)
        if not args.traces:
            capture(folder)
        report = {'reference': species(saved)}
        for name in ('fresh', 'saved-surface'):
            trace = folder / (name + '.txt')
            report[name] = compare(trace, saved, stationary)
            if not args.traces:
                out = REPORT / 'population'
                out.mkdir(exist_ok=True)
                shutil.copyfile(trace, out / trace.name)
        text = json.dumps(report, indent=2)
        print(text)
        if not args.traces:
            (REPORT / 'population.json').write_text(text + '\n')
        for name, minimum, exact, extras in [('fresh', 47, 36, 3), ('saved-surface', 53, 43, 0)]:
            sample = report[name]
            assert sample['species_and_bonus'][0] >= minimum and sample['extra'] <= extras
            assert sample['stationary_position_yaw'][0] >= exact
            assert sample['stationary_age'][0] >= exact
            for metric in ('age_class', 'color', 'variant', 'sound', 'left'):
                matched, count = sample[metric]
                assert matched == count, (name, metric, matched, count)


if __name__ == '__main__':
    main()
