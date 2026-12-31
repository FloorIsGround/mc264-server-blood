#!/usr/bin/env python3
"""Exercise worker publication, plant repairs and restart using only an isolated ARM save."""
from argparse import ArgumentParser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import json
import subprocess

from anvil import _registries, read_record, _unpack
from beichen import REPORT, candidate, fixture
from beichen_dimension_columns import block_names
from beichen_flight import MARK, Pilot
from beichen_reference import write_test_operator
from reference import digest
from terrain_report import column
from travel import block_state


# Seed 34. The reference server has air here, including above the water.
SHORE = [(44, 64, 4), (47, 65, 5), (44, 63, 8)]
WEST = (-2099, 68, -16)
REGION = 'world/dimensions/minecraft/overworld/region'
FILE = 'r.0.0.mca'


def disk(folder, pos):
    x, y, z = pos
    rec = read_record(folder, x // 16, z // 16)
    if rec is None:
        raise AssertionError(f'Unsaved position {pos}')
    section = next(s for s in rec['sections'] if s['Y'] == y // 16)
    return _unpack(section['block_states'], False)[(y & 15) * 256 + (z & 15) * 16 + (x & 15)]


# Every firefly and dead bush in the two 4x4 windows of the Java 26.4.1
# reference save. Check valid placements as well as the floating ones.
def check_bushes(client, west):
    expected = ({(-2108, 65, -25), (-2105, 64, 21), (-2105, 64, 22)} if west else
                {(43, 63, 3), (40, 64, 2), (52, 64, 22), (53, 64, 23)})
    plants = ('dead_bush', 'firefly_bush')
    blocks, biomes = _registries()
    watch = {blocks['minecraft:' + key][0]: key for key in plants}
    found = set()
    for cx in range(-133, -129) if west else range(1, 5):
        for cz in range(-2, 2):
            states = column(client.loaded[cx, cz], range(len(biomes)))['states']
            for i, state in enumerate(states):
                if state in watch:
                    assert watch[state] == plants[0 if west else 1]
                    found.add((cx * 16 + i % 16, i // 256 - 64, cz * 16 + (i // 16) % 16))
    assert found == expected, (found, expected)


def check_shore(client):
    for pos in SHORE:
        assert block_state(client.loaded[2, 0], *pos) == 0, pos
    assert block_names()(block_state(client.loaded[2, 0], 44, 62, 8)) == 'water'


def run(host, frames, legacy):
    ssh = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=8', host]
    result = dict(binary=digest(REPORT.parent/'bam-arm64'), legacy=bool(legacy), frames=frames, runs=[])
    with fixture(ssh, full=True) as space, TemporaryDirectory(dir=REPORT) as folder:
        write_test_operator(ssh,space[0])
        remote = f'{space[0]}/{REGION}'
        if legacy:
            src = legacy/FILE
            assert src.is_file() and not src.is_symlink() and src.stat().st_size < 32 * 1024**2
            name = block_names()
            assert all(name(disk(legacy, p)) == 'firefly_bush' for p in SHORE)
            with src.open('rb') as f:
                subprocess.run(ssh + [f'mkdir -p {remote} && cat > {remote}/{FILE}'], stdin=f, check=True)

        def launch():
            stats = {}
            result['runs'].append(stats)
            return candidate(host, 'vanilla', 4, 4, full=True, reuse=space, metrics=stats,
                             workers=4, simulation=3, workshop=True, worker_sky=True, share_terrain=3,
                             stage_regions=True, save_batch_frames=frames)

        def read_back(expected):
            with (Path(folder)/FILE).open('wb') as f:
                subprocess.run(ssh + [f'cat {remote}/{FILE}'], stdout=f, check=True)
            assert all(disk(folder, p) == 0 for p in SHORE)
            assert block_names()(disk(folder, (44, 62, 8))) == 'water'
            if not legacy:
                assert disk(folder, MARK) == expected

        with launch() as addr, closing(Pilot(addr)) as c:
            c.travel_to('login')
            c.travel_to('origin', (0, 0), y=66.)
            check_shore(c)
            if not legacy:
                assert block_state(c.loaded[0, 0], *MARK) == 0
                c.edit(MARK, 1657, 34973, 51)
                c.travel_to('shore', (2, 0))
                check_bushes(c, False)
            c.travel_to('west', (-132, -1))
            assert block_state(c.loaded[-132, -1], *WEST) == 0
            check_bushes(c, True)
            # Wait past both grace and coalescing. Inspect the published region
            # while the server is running, before a shutdown flush can hide bugs.
            deadline = monotonic() + 15
            while c.residency()['resident'] > len(c.loaded):
                assert monotonic() < deadline, 'Old view did not retire'
                c.listen_until(monotonic() + .25)
            read_back(34973)
        saved = result['runs'][0]['save_images']
        assert saved['staged'] > 0 and saved['failed'] == 0, saved
        with launch() as addr, closing(Pilot(addr)) as c:
            c.travel_to('login')
            c.travel_to('rejoin', (0, 0), y=66.)
            check_shore(c)
            if not legacy:
                assert block_state(c.loaded[0, 0], *MARK) == 34973
                c.edit(MARK, None, 0, 52)
        assert result['runs'][1]['stream']['restored'] > 0
        assert not result['runs'][1]['save_images']['failed']
        read_back(0)
    assert result['binary'] == digest(REPORT.parent/'bam-arm64')
    return result


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('host')
    p.add_argument('--save-batch-frames', type=int, default=16, choices=(0, 8, 16))
    p.add_argument('--legacy', type=Path, help='Use a copy of the old shoreline region instead of a new world')
    p.add_argument('--output', type=Path)
    args = p.parse_args()
    if not __debug__ or not args.host or args.host.startswith('-') or (args.output and args.output.exists()):
        p.error('Use assertions, a valid host and a new report path')
    report = run(args.host, args.save_batch_frames, args.legacy)
    if args.output:
        with args.output.open('x') as out:
            json.dump(report, out, indent=2)
            out.write('\n')
    print('PASS worker save before shutdown, independent disk read, plant checks and restart')
