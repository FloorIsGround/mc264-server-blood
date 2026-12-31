#!/usr/bin/env python3
"""Compare the actual Blood enchantment code with the operator's 26.4.1 Java bundle."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess

from bam_probe import evaluate, options
from reference import BUNDLE_DIGEST, ROOT, digest


# Enchanting power can come from either shelf height. The space in
# between is empty, so each placed bookshelf should count.
BOOKS = [[x, y, z, 'minecraft:bookshelf']
         for y in (0, 1) for x in range(-2, 3) for z in range(-2, 3)
         if max(abs(x), abs(z)) == 2]
COUNTS = dict(compatible=43*43, applicable=1686*43, available=77*50, table=77*56+1609)


def query(line):
    line = line.rsplit('[STDOUT]: ', 1)[-1]
    op, a, b, rest = line.split(' ', 3)
    if op == 'compatible':
        return dict(op=op, existing=[a], target=b), rest
    if op == 'applicable':
        return dict(op=op, item=a, enchantment=b), rest
    if op == 'available':
        return dict(op=op, item=a, cost=int(b), options='#minecraft:in_enchanting_table'), rest
    if op == 'table':
        shelves, value = rest.split(' ', 1)
        count = int(shelves)
        assert 0 <= count <= len(BOOKS)
        return dict(op=op, item=a, seed=int(b), blocks=BOOKS[:count]), value
    raise ValueError(line[:90])


def profile(expected, actual):
    result = Counter()
    if expected.startswith('shelves='):
        def fields(row):
            return dict(x.split('=', 1) for x in row.split())
        a, b = fields(expected), fields(actual)
        for key in a:
            if a[key] != b.get(key):
                result[key] += 1
    return result


def check(args, reference):
    fingerprint = digest(args.exe)
    counts, errors, reasons, examples = Counter(), Counter(), Counter(), {}
    seen = set()
    cases = []
    for line in reference.read_text().splitlines():
        spec, expected = query(line)
        op = spec['op']
        key = tuple(line.rsplit('[STDOUT]: ', 1)[-1].split()[:4 if op == 'table' else 3])
        assert key not in seen, key
        seen.add(key)
        cases.append((spec, expected))
        counts[op] += 1
    assert counts == COUNTS, counts
    for spec, expected, actual in evaluate(args, 'enchant', cases):
        if expected == actual:
            continue
        op = spec['op']
        errors[op] += 1
        reasons.update(profile(expected, actual))
        if len(examples.setdefault(op, [])) < 8:
            detail = dict(spec)
            if op == 'table':
                detail['bookshelves'] = len(detail.pop('blocks'))
            examples[op].append(dict(input=detail, java=expected, blood=actual))
    assert digest(args.exe) == fingerprint
    return dict(binary=fingerprint, bundle=BUNDLE_DIGEST, cases=counts, differences=errors,
                fields=reasons, examples=examples)


def main():
    p = ArgumentParser(description=__doc__)
    args = options(p)
    target = args.output
    with TemporaryDirectory(dir=target.parent) as temp:
        ref = Path(temp)/'enchantment-reference.txt'
        with ref.open('x') as out:
            subprocess.run([ROOT/'tests/compat/check.sh', '--enchantments'], stdout=out, check=True,
                           cwd=ROOT, timeout=180)
        report = check(args, ref)
    with target.open('x') as out:
        json.dump(report, out, indent=2)
        out.write('\n')
    for op, total in report['cases'].items():
        print(op, total-report['differences'][op], '/', total, 'matched')
    if report['differences']:
        print('Differences', dict(report['differences']), dict(report['fields']))
    if args.check:
        assert not report['differences'], 'Compare examples in the output report'


if __name__ == '__main__':
    main()
