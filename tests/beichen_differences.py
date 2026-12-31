#!/usr/bin/env python3
"""Summarize actual mismatch pairs for a fixed reference region by elevation."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from anvil import read_column
from beichen import REPORT
from beichen_columns import sample, registry_map
from beichen_data import FULL
from compare_columns import captured
from protocol import window
from region_transport import DEFAULT
from terrain_report import column


def measure(records, reference=DEFAULT):
    fields = json.loads((FULL / 'data/blocks.json').read_text())
    states = fields['states']
    names = [None] * len(states)
    for entry in fields['blocks']:
        a, b = entry['state_min'], entry['state_max']
        names[a:b+1] = [entry['name'].split(':')[-1]] * (b-a+1)
    assert all(names)
    air = [s[fields['state_fields'].index('air')] for s in states]
    motion = [s[fields['state_fields'].index('blocks_motion')] for s in states]
    soil = [m and not n.endswith(('_leaves', '_log', '_wood')) and n not in {'bee_nest', 'beehive'}
            for n, m in zip(names, motion)]
    chunks = cells = 0
    diff, layers, surface = Counter(), Counter(), Counter()
    by_height, bare_height, off = Counter(), Counter(), Counter()

    def top(values, index, ground):
        for level in range(383, -1, -1):
            state = values[index + level * 256]
            if soil[state] if ground else not air[state]:
                return level - 64, names[state]
        return -65, 'air'

    for key, data in records:
        ref = read_column(reference, *key)
        if not ref:
            continue
        a, b = ref[0], data['states']
        chunks += 1
        cells += len(a)
        errors = 0
        for i, (j, k) in enumerate(zip(a, b)):
            if j != k:
                errors += 1
                diff[names[j] + ' / ' + names[k]] += 1
                layers[(i >> 12) - 4] += 1
        off[str(key)] = errors
        for i in range(256):
            first, left = top(a, i, False)
            second, right = top(b, i, False)
            by_height[second - first] += 1
            if first != second or left != right:
                surface[left + ' / ' + right] += 1
            bare_height[top(b, i, True)[0] - top(a, i, True)[0]] += 1
    assert chunks
    return dict(chunks=chunks, cells=cells, mismatches=diff.total(),
                percent_matched=round(100 * (1 - diff.total() / cells), 4),
                most_common_java_vs_native=dict(diff.most_common(36)),
                section_differences=dict(sorted(layers.items())),
                surface_mismatches=dict(surface.most_common(22)),
                worst_chunks=dict(off.most_common(8)),
                surface_height_deltas=dict(sorted(by_height.items())),
                terrain_height_deltas_without_trees_or_water=dict(sorted(bare_height.items())))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--trace', type=Path)
    parser.add_argument('--exe', type=Path, default=REPORT / 'bam_columns-amd64')
    args = parser.parse_args()
    if args.trace:
        report = measure(captured(args.trace))
    else:
        with TemporaryDirectory(dir=REPORT) as directory:
            mapping = registry_map()
            values = sample(args.exe.resolve(), sorted(window((-1, 0), 2)), Path(directory), 'surface')
            report = measure((k, column(v, mapping)) for k, v in values.items())
    print(json.dumps(report, indent=2))
