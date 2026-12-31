# Command blocks, execution and bulk edits in 26.4.1

These tests cover dedicated-server behavior over protocol 779. The comparison
uses the supplied Java server with default features and disposable worlds.
The first desktop run matched all 173 observations. The ARM64 build
from `8164c6e` repeated all 173 successfully. The probes inspect packets and
reopen saved worlds.

| Probe | Observations per target | What it exercises |
| --- | ---: | --- |
| [Command blocks](../tests/bam_command_blocks.py) | 34 | Guest and Survival refusal, Creative operator edits, impulses, conditional output, repeating and automatic modes, disabling, feedback, redstone and reload |
| [Circuits](../tests/bam_command_circuits.py) | 18 | Turning chains, link limits, commands replacing their own source, auto changes from NBT, command-source permissions and success counts |
| [Fork limits](../tests/bam_command_limits.py) | 98 | World changes plus the list of translated confirmations in 49 cases, including nested branches, filtering and products |
| [Clone](../tests/bam_clone_data.py) | 13 | Masked, filtered, overlapping and moving copies, independent inventory contents, programs copied to a new origin and a cold restart |
| [Lighting](../tests/bam_fill_light.py) | 10 | Sky and emitted light in 6,200 cells per checkpoint, including holes, a copied lamp array, covering and uncovering the array, removal and restart |

## Command source and execution order

The [command block store](../engine/pkg/xb_block_entities/command_block.blood)
retains program text, mode flags, output and success metadata. The
[scheduler](../engine/pkg/xb_server/command_blocks.blood) samples power before
running any due commands and visits only indexed command blocks in a ticking
area. A command executes as a level-two block source. Selecting an operator
with `execute as` cannot confer permission to run `save-all`. Tests cover this
both directly and through `execute`. Ordinary players cannot edit programs.

The [execution plan](../engine/pkg/xb_server/execute_contexts.blood) builds
one layer of branches at a time before dispatching any affected world edits.
For two tagged cows and two tagged pigs the cross product first ran at
`max_command_forks = 5`. Four rejected it completely. Filtering out one cow
before the second selector let the remaining branch run at three. Both
nested and single-command forms followed this rule. The comparison sorts
feedback within each invocation to avoid relying on a particular order of
newly generated entity IDs. A separate circuit test checks that the sequence
limit counts chain links after the triggering impulse.

The original clone implementation failed 11 of the 13 observations. It
rejected permitted overlaps, omitted block-entity data and cleared skipped
blocks in a filtered move. [BAM's copy operation](../engine/pkg/xb_server/command_edits.blood)
captures the selected cells and their data first. Only selected source
cells are emptied. The copies are installed at their new coordinates.

## Lighting and timing

A single `fill -14 159 -14 23 159 14 obsidian` placed the 1,102 blocks
of the mob test platform. The original TV build took 4.19 s to reply to a
following ping and the observation window contained 1,459 light packets.
The updated TV build took 317 ms and the window contained 13 light packets.
The full mob test separately showed a 317 ms start-to-start gap during setup,
down from 4.24 s. Its 16, 32 and 64 mob legs all averaged 20.00 TPS, with
no tick over 50 ms of work in those legs. The remaining setup gap still
exceeds the 50 ms budget. The timed edit and the reply are on the same LAN.

BAM now records each cell's source change while the section counters are
current. With batch lighting on, it drains the propagation queues together.
The same path handles copies. Standard single-block actions are independent.

The Java client can compute light after a block edit without a complete
server delta. A new observer obtains a full authoritative column each time.
The comparison records SHA-256 over each channel in coordinate order, plus
spot values. On BAM, the observer watching the edits must also agree with
each new observer. Absent sky layers inherit from the layer above. Explicit
darkness stays dark. Server processing time, latency to a ping and tick
start intervals measure different things.

## Further checks

These cases leave the full command language open. In particular, check
command minecarts, high-frequency redstone edges, queued pulses across
unload, translated last-output details, arbitrary command results and
numeric stores, every selector and cross-dimensional copies. Some dispatch
paths still classify a text reply to determine success. The test does not
measure all intermediate light frames during a large edit.

## Reproduction

Use the [private test setup](rules-779.md#reproduce) and a matching staged
ARM64 executable. The command tests write only to new work directories.

```sh
set -eu
run=$(mktemp -d build/commands-check.XXXXXXXX)
for name in command_blocks command_circuits command_limits clone_data fill_light
do
    probe=tests/bam_$name.py
    python3 -B "$probe" "$run/$name-java.json" --reference
    python3 -B "$probe" "$run/$name-amd64.json" --exe build/bam-amd64 --against "$run/$name-java.json"
    python3 -B "$probe" "$run/$name-arm64.json" --exe build/bam-arm64 --host "$BAM_BOX" --distance 8 --against "$run/$name-java.json"
done
```
