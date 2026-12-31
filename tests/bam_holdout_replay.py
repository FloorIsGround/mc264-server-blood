#!/usr/bin/env python3
"""Replay a separate instrumented Java route using only coordinates and owner order."""
from argparse import ArgumentParser
from collections import Counter
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import struct
import subprocess

from bam_decoration_order import event_number
from bam_holdout import PLAN, capture
from bam_schedule import admission
from beichen_data import FULL
from beichen_dimension_columns import block_names
from beichen_dimensions import HOME
from beichen_generation_trace import diagnostic, events, key, terrain
from beichen_stage_diff import earlier_columns, read_native
from protocol import window
from reference import BUNDLE_DIGEST, digest, vanilla


DEFAULT_SITES = ('bamboo_jungle', 'old_growth_pine_taiga', 'jagged_peaks', 'basalt_deltas')


def targets(plan, seed, selected=DEFAULT_SITES):
    for (label, dim), center in zip(plan['route'], plan['seeds'][str(seed)], strict=True):
        if label in selected:
            yield label, dim, tuple(center)


def record(folder, seed, selected=DEFAULT_SITES):
    plan = json.loads(PLAN.read_bytes())
    sites = list(targets(plan, seed, selected))
    assert sites and len(sites)==len(set(selected))
    columns = {key(dim, *p) for _,dim,center in sites
               for p in admission(window(center, plan['distance']))}
    folder.mkdir(mode=0o700, parents=True)
    with TemporaryDirectory(dir=folder) as scratch:
        args = diagnostic(folder, columns, Path(scratch), history=True)
        with vanilla(seed=seed, distance=plan['distance'], simulation=plan['simulation'],
                     processors=4, diagnostic=args) as (addr, console):
            capture(folder, addr, console, seed, plan)
    for label, dim, center in sites:
        visible = window(center, plan['distance'])
        for p in admission(visible):
            for ext in ('.terrain', '.events'):
                assert (folder/(key(dim,*p)+ext)).stat().st_size > 0
        for p in visible:
            assert (folder/(key(dim,*p)+'.complete')).stat().st_size > 0
        print(seed, label, len(visible), 'completed', flush=True)
    with (folder/'trace.json').open('x') as out:
        json.dump(dict(seed=seed, plan=digest(PLAN), bundle=BUNDLE_DIGEST, sites=sites), out, indent=2)
        out.write('\n')


def serial(folder, exe, runtime, seed, dim, order):
    if len(order) > 512:
        raise ValueError('Too many connected owners for the stage sampler')
    with TemporaryDirectory(dir=folder) as scratch:
        inp = Path(scratch)/'owner.keys'
        out = Path(scratch)/'result.raw'
        inp.write_bytes(b''.join(struct.pack('>ii', *p) for p in order))
        subprocess.run(['nice', '-n', '18', exe, runtime, str(seed), inp, out,
                        dim.split(':')[-1], 'stages'], check=True,
                       env=dict(os.environ, BLOOD_THREADS='1'), timeout=300)
        with out.open('rb') as f:
            return read_native(f, order, 98304 if dim==HOME else 65536)


def inspect(folder, exe, runtime, seed, label, dim, center):
    visible = window(center, 8)
    assert len(visible)==329
    required = set(admission(visible))
    area = earlier_columns(folder, dim, required, [], history=True)
    def path(p, suffix):
        return folder/(key(dim, *p)+suffix)
    stamps = {p:event_number(path(p,'.events')) for p in area}
    assert len(set(stamps.values())) == len(area)
    order = sorted(stamps, key=stamps.get)
    initial, features, final = serial(folder, exe, runtime, seed, dim, order)
    low = -64 if dim==HOME else 0
    initial_errors = final_errors = 0
    actual = {}
    for p in order:
        actual[p] = terrain(path(p,'.terrain'))
        if actual[p] != initial[p]:
            initial_errors += sum(a!=b for a,b in zip(actual[p], initial[p], strict=True))
    del initial
    # Reconstruct each visible column independently. An incomplete event
    # record must never be counted as a discrepancy in the native generator.
    checks, differences, missing = Counter(), Counter(), Counter()
    skipped_writes = 0
    first = []
    for p in order:
        tick, sequence = events(path(p,'.events'))
        assert tick == stamps[p]
        for entry in sequence:
            for x,y,z,state in entry['writes']:
                target = x>>4, z>>4
                if target in visible:
                    actual[target][((y-low)<<8)+((z&15)<<4)+(x&15)] = state
            if p not in visible or not entry['name']:
                continue
            address = entry['step'],entry['index']
            n = features[p].get(address)
            name = entry['name'].removeprefix('minecraft:')
            checks[name] += 1
            # A feature omitted by the biome filter may have no effects.
            # Only compare random draws when both generators ran the step.
            if n is None:
                missing[name] += 1
                skipped_writes += len(entry['writes'])
            elif n[0] != entry['draws']:
                differences[name] += 1
                if len(first) < 16:
                    first.append([*p,name,entry['draws'],n[0]])
    names = cache(block_names())
    changed, examples = Counter(), []
    affected = 0
    for p in sorted(visible):
        full = terrain(path(p,'.complete'))
        if actual[p] != full:
            raise ValueError(f'Java event reconstruction diverged at {seed} {dim} {p}')
        if final[p] == full:
            continue
        affected += 1
        for i,(a,b) in enumerate(zip(full,final[p],strict=True)):
            if a != b:
                changed[names(a),names(b)] += 1
                if len(examples)<8:
                    examples.append([16*p[0]+(i&15),low+(i>>8),16*p[1]+((i>>4)&15),a,b])
                final_errors += 1
    print(label, len(area), 'owners,', initial_errors, 'terrain errors,', final_errors,
          'final errors,', differences.total(), 'draw differences,', missing.total(),
          'absent steps with', skipped_writes, 'Java writes', first[:1], flush=True)
    return dict(center=center, dimension=dim, chunks=len(visible), owners=len(area),
                cells=sum(len(final[p]) for p in visible), bare=initial_errors, ordered=final_errors,
                changed=changed.most_common(20), examples=examples, checks=checks,
                affected=affected, absent=missing, absent_writes=skipped_writes,
                draw_differences=differences, first=first)


def measure(folder, seed, output, exe, runtime, only=None):
    plan = json.loads(PLAN.read_bytes())
    meta = json.loads((folder/'trace.json').read_bytes())
    assert meta['bundle']==BUNDLE_DIGEST and meta['plan']==digest(PLAN) and meta['seed']==seed
    recorded = [site[0] for site in meta['sites']]
    sites = list(targets(plan,seed,recorded))
    assert plan['distance']==8 and meta['sites']==[[label,dim,list(center)] for label,dim,center in sites]
    if only and not set(only).issubset(recorded):
        raise ValueError('Requested site is absent from this trace')
    stamp = digest(exe)
    rows = {}
    for label,dim,center in sites:
        if not only or label in only:
            rows[label] = inspect(folder,exe,runtime,seed,label,dim,center)
    assert stamp==digest(exe) and rows
    with output.open('x') as out:
        json.dump(dict(trace=meta,binary=stamp,results=rows),out,indent=2)
        out.write('\n')


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('folder', type=Path)
    cli.add_argument('seed', type=int)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--record', action='store_true')
    mode.add_argument('--score', type=Path)
    cli.add_argument('--exe', type=Path, default=Path('build/bam-columns-amd64'))
    cli.add_argument('--runtime', type=Path, default=FULL)
    cli.add_argument('--site', action='append', choices=[label for label,_ in json.loads(PLAN.read_bytes())['route']],
                     help='Limit recorded or scored sites while retaining the full route')
    args = cli.parse_args()
    if not __debug__ or (args.score and args.score.exists()):
        cli.error('Use assertions and a new output')
    if args.record:
        record(args.folder.resolve(),args.seed,args.site or DEFAULT_SITES)
    else:
        measure(args.folder.resolve(), args.seed, args.score, args.exe.resolve(strict=True),
                args.runtime.resolve(strict=True), args.site)
