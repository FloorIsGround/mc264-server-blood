#!/usr/bin/env python3
"""Check 26.4.1 brewing matches, rejected inputs and completed bottles against Java."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess

from bam_probe import evaluate, options
from reference import BUNDLE_DIGEST, ROOT, digest


def reference(folder):
    with TemporaryDirectory(dir=folder) as temp:
        report = Path(temp)/'brewing.txt'
        with report.open('x') as out:
            subprocess.run([ROOT/'tests/compat/check.sh', '--brewing'], stdout=out,
                           check=True, cwd=ROOT, timeout=180)
        rows = report.read_text().splitlines()
    ingredients = {}
    mixtures = {}
    for line in rows:
        parts = line.rsplit('[STDOUT]: ', 1)[-1].split()
        if parts[0] == 'ingredient':
            _, key, allowed = parts
            assert key not in ingredients
            ingredients[key] = int(allowed)
        else:
            op, bottle, potion, item, result, effect, left, duration = parts
            assert op == 'mix' and ingredients[item]
            key = bottle, potion, item
            assert key not in mixtures
            mixtures[key] = result, effect, left, int(duration)
    assert len(ingredients) == 1686 and sum(ingredients.values()) == 22
    assert len(mixtures) == 3 * 48 * 22
    assert sum(row[3] > 0 for row in mixtures.values()) == 292
    return ingredients, mixtures


def trials(ingredients, mixtures):
    for name, allowed in ingredients.items():
        yield dict(op='place', slot=3, stack=dict(item=name)), str(allowed)
    for (bottle, potion, item), (result, effect, left, duration) in mixtures.items():
        slots = {0:dict(item=bottle, potion=potion), 3:dict(item=item), 4:dict(item='minecraft:blaze_powder')}
        initial = f'{bottle} x1 p{potion}'
        final = f'{result} x1 p{effect}'
        remains = '-' if left == '-' else f'{left} x1 p-'
        # First tick accepts the input. An ordinary brew takes the next
        # 400 ticks. Verify the last in-progress tick and the output.
        ticks = [1, 400, 401]
        wanted = [(1, duration, initial, f'{item} x1 p-'),
                  (400, int(duration > 0), initial, f'{item} x1 p-'),
                  (401, 0, final, remains)]
        yield dict(op='brew', slots=slots, ticks=ticks), wanted


def parse(raw):
    states = []
    for entry in raw.split(' ; '):
        header, items = entry.split(' items=')
        values = dict(pair.split('=', 1) for pair in header.split())
        bottle, second, third, ingredient, fuel = items.split('|')
        assert second == third == fuel == '-'
        states.append((int(values['t']), int(values['brew']), bottle, ingredient))
    return states


def main():
    args = options(ArgumentParser(description=__doc__))
    fingerprint = digest(args.exe)
    cases = list(trials(*reference(args.output.parent)))
    totals, errors, examples = Counter(), Counter(), {}
    for spec, expected, raw in evaluate(args, 'brew', cases):
        if spec['op'] == 'brew':
            actual = parse(raw)
            key = 'recipe' if expected[0][1] else 'unchanged'
        else:
            key = 'ingredient'
            actual = raw
        totals[key] += 1
        if expected != actual:
            errors[key] += 1
            if len(examples.setdefault(key, [])) < 6:
                examples[key].append(dict(input=spec, expected=expected, blood=actual))
    assert digest(args.exe) == fingerprint and sum(totals.values()) == len(cases)
    with args.output.open('x') as out:
        json.dump(dict(binary=fingerprint, bundle=BUNDLE_DIGEST, cases=totals,
                       differences=errors, examples=examples), out, indent=2)
        out.write('\n')
    for op, total in totals.items():
        print(op, total-errors[op], '/', total, 'matched')
    if args.check:
        assert not errors, 'Compare examples in the output report'


if __name__ == '__main__':
    main()
