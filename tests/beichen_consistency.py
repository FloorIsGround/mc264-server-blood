#!/usr/bin/env python3
"""Compare the ARM64 server's live generated world with the desktop Blood generator."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import struct

from beichen import REPORT
from beichen_columns import registry_map, sample
from compare_columns import captured
from protocol import unvar
from reference import digest
from terrain_report import column


def trace_keys(trace):
    coords = {}
    with trace.open() as stream:
        for line in stream:
            if line.startswith('play 2f'):
                packet = unvar(bytes.fromhex(line.split()[1]))[1]
                coords[struct.unpack('>ii', packet[:8])] = None
    return list(coords)


def check(exe, trace):
    keys = trace_keys(trace)
    if not 1 <= len(keys) <= 512:
        raise ValueError('Expected a fresh trace with no more than 512 distinct chunks')
    mapping = registry_map()
    with TemporaryDirectory(dir=REPORT) as directory:
        raw = sample(exe, list(reversed(keys)), Path(directory), 'other-order')
    counts, first = Counter(), []
    for key, live in captured(trace):
        generated = column(raw.pop(key), mapping)
        counts['chunks'] += 1
        counts['cells'] += len(live['states'])
        for field in ['states', 'biomes', 'surface']:
            a, b = live[field], generated[field]
            if a == b:
                counts[field + '_exact_chunks'] += 1
                continue
            for i, (actual, expected) in enumerate(zip(a, b, strict=True)):
                if actual != expected:
                    counts[field + '_differences'] += 1
                    if len(first) < 10:
                        first.append(dict(chunk=key, field=field, offset=i, arm=actual, desktop=expected))
    assert not raw
    return dict(exe=digest(exe), trace=digest(trace), counts=dict(counts), first=first)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    parser.add_argument('--exe', type=Path, default=REPORT / 'bam_columns-amd64')
    parser.add_argument('--expect', type=int)
    args = parser.parse_args()
    result = check(args.exe.resolve(strict=True), args.trace)
    print(json.dumps(result, indent=2))
    if args.expect:
        assert result['counts']['chunks'] == args.expect
    assert not result['first'], result['first']
