#!/usr/bin/env python3
"""Check the central End island at decoration, fight initialization and client delivery."""
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from anvil import _registries
from beichen import REPORT
from beichen_columns import registry_map, sample
from beichen_data import FULL
from beichen_dimensions import END
from beichen_generation_trace import read_view
from beichen_stage_diff import compare as stages
from beichen_worldgen_audit import compare
from reference import BUNDLE_DIGEST, digest


def island(root, exe, runtime, folder):
    # The exit fountain is created by the fight after decoration. Check
    # each stage against the equivalent Java stage.
    seed, names, view = read_view(root, END, 0, 0)
    folder.mkdir(parents=True, exist_ok=False)
    initial = stages(exe, runtime, root, (END, 0, 0), folder)
    crystals = initial['contents']['entities']['end_crystal']
    assert len(view['packets']) == 49
    reg = {i: k for k, i in _registries()[1].items()}
    mapping = {i: reg[n] for i, n in registry_map().items()}
    with TemporaryDirectory(dir=REPORT) as tmp:
        packets = sample(exe, list(view['packets']), Path(tmp), 'island', seed=seed,
                         world='the_end', center=(0, 0), runtime=runtime)
        live = compare('end', view, names, packets, mapping)
    print('Seed', seed, 'before fight', initial['ordered'], 'after fight', live['differences'],
          'crystals', crystals['java'], crystals['native'], 'missed', len(crystals['missing']),
          live['top_differences'][:3], flush=True)
    return dict(seed=seed, bare=initial['bare'], ordered=initial['ordered'],
                replay=initial['replay'], crystals=crystals, packets=live)


def main(args):
    exe = args.exe.resolve(strict=True)
    runtime = args.runtime.resolve(strict=True)
    fingerprint = digest(exe)
    rows = []
    for i, root in enumerate(args.traces):
        rows.append(island(root, exe, runtime, args.output / f'island-{i}'))
    assert digest(exe) == fingerprint
    summary = dict(bundle=BUNDLE_DIGEST, binary=fingerprint, results=rows)
    with (args.output/'summary.json').open('x') as f:
        json.dump(summary, f, indent=2)
        f.write('\n')
    for row in rows:
        assert row['bare'] == row['ordered'] == row['replay']['mismatch'] == 0
        assert row['replay']['sampled'] == 49
        assert row['crystals'] == dict(java=10, native=10, missing=[], extra=[])
        live = row['packets']
        assert live['exact_chunks'] == live['exact_biome_chunks'] == 49
        assert live['absolute_height_error'] == 0


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('traces', nargs='+', type=Path, help='generation_trace captures with --end 0 0 --views')
    parser.add_argument('--runtime', type=Path, default=FULL)
    parser.add_argument('--exe', type=Path, default=REPORT/'bam_columns-amd64')
    parser.add_argument('--output', type=Path, required=True)
    if not __debug__:
        parser.error('Run with assertions enabled')
    main(parser.parse_args())
