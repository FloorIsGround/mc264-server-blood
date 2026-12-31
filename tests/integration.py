#!/usr/bin/env python3
"""Run the block and entity scenarios on separate empty worlds, preserving the live instance."""
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from blocks import check_blocks
from boats import exercise as check_boats
from commands import check_commands
from containers import exercise as check_containers
from churn import check_churn, check_pacing
from entities import exercise as check_items
from entities_animals import exercise as check_animals
from entities_interact import exercise as check_interaction
from farming import check_farming
from local import ROOT, server
from locate import check_locate
from protocol import exercise
from power import check_power
from power_pulse import check_pulses
from reference import arm64, digest
from travel import check_travel
from support import check_support
from signs import check_signs


def check_all(host, trace):
    @contextmanager
    def test_world():
        if host:
            with arm64(host, digest(ROOT / 'build/workshop-arm64')) as (address, _):
                yield address
        else:
            with TemporaryDirectory(dir=ROOT / 'build') as temp, server(temp, 2) as address:
                yield address

    with test_world() as address:
        exercise(address, trace, True)
    for test in (check_commands, check_locate, check_blocks, check_power, check_pulses,
                 check_support, check_signs, check_containers, check_items, check_animals,
                 check_interaction, check_boats, check_farming, check_travel):
        with test_world() as address:
            test(address, trace)
    with test_world() as address:
        check_churn(address)
        check_pacing(address)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--arm-host', help='Installed ARM64 build on SSH host, otherwise local AMD64')
    parser.add_argument('--trace', type=Path, help='Write the protocol, block, entity and travel traces')
    args = parser.parse_args()
    if args.trace:
        with args.trace.open('w') as output:
            check_all(args.arm_host, output)
    else:
        check_all(args.arm_host, None)
