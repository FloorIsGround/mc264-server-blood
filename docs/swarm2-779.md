# Second gameplay comparison for Java 26.4.1

Starting from revision `0fa6f36`, the [packet course](../tests/bam_swarm2.py)
uses the same steps against the official server and standalone ARM64 servers
on the TV box. Separate worlds use seed 34, server view 8 and simulation 3.
BAM uses four terrain workers at a 1.8 GHz CPU cap. The short courses check
specific differences. They cannot estimate the percentage of the game that
matches Java.

| Area | Previous matches | Revised matches | What was measured |
| --- | ---: | ---: | --- |
| Facing | 5/11 | 11/11 | Pitch and yaw at exact values, open ranges and across the 180 degree boundary, including duplicate and combined options |
| Effect flags | 1/2 | 2/2 | Speed from a beacon sets the ambient flag. Speed from a command keeps it clear. |
| Air and health | 3/10 | 10/10 | A dry axolotl loses two health and a wet one restores 6,000 air. Turtles recover air underwater. Dolphins can drown. |
| Conversion | 3/10 | 10/10 | Piglins, piglin brutes and hoglins convert after tick 300. Their replacements start at 20, 20 and 40 health. Immunity resets the counter. NoAI suspends it. |
| Ladder statistics | 1/2 | 2/2 | A two-block trip registers 200 cm up and zero down. |
| Abrupt disconnects | 0/5 | 5/5 | Recover both the real input and three carried diamonds from each of four workstations and the personal grid. |
| Two-player targeting | 3/8 | 8/8 | Skip a nearer player whose data fails a selector, test negative predicates and check explicit and default limits. |
| **Total** | **16/48** | **48/48** | Includes positive and negative controls. |

The initial ARM64 binary was `13dfcc0d589f`. The revised binary came from
`55c6ab0` and has SHA-256 prefix `3f85067cb4dc`. The TV playtest kept its
existing world. All course runs used disposable saves.

## How the checks work

The operator creates the arena and uses commands to set the scenario.
Unprivileged guests move items using menu clicks. The observer records
dropped item stacks after a guest socket closes without a close packet.
The disconnect course covers anvils, stonecutters, enchanting tables,
grindstones and the two-by-two player grid. A preliminary 750 ms wait
occasionally missed items on Java, so both final runs allowed 1.65 seconds.
The preceding [course](swarm-779.md) covers the separate crafting table.

Air starts at -19 for respiration checks. The client observes health,
the exact full-air reset and whether air is recovering or depleted.
Remaining air varies with the number of ticks before the query. Native
tests check individual ticks. To see both the original and replacement
entities in the conversion check, the timer starts at 292. A value of
300 can make Java replace the mob before the observer sees the original.

A second control with each mob at five health added three checks for
replacement health. The other 37 observations were unchanged in both
the Java and pre-change ARM64 runs.

The [Java gameplay fixture](../tests/bam_swarm2_java.json) and
[two-player fixture](../tests/bam_swarm2_targets_java.json) contain the
server bundle digest and observations. The raw local game bundle, generated
worlds and server logs stay outside the repository.

## Repeat the comparison

Use the [setup instructions](../README.md) to prepare the local data and
a privately bound test machine. Set `BAM_HOST` to its SSH address. The
reference steps use the locally supplied bundle and accepted EULA.

```bash
set -eu
mkdir -p build
out=$(mktemp -d build/gameplay2.XXXXXXXX)
scripts/check source
scripts/blood --frozen test xb_commands -k 'BAM batch2' --timeout 600
scripts/blood --frozen test xb_server -k 'BAM batch2' --timeout 600
scripts/build arm64 server
scripts/install-arm64 "$BAM_HOST"
python3 -B tests/bam_swarm2.py "$out/java.json" --reference --distance 8
python3 -B tests/bam_swarm2.py "$out/targets.json" --reference --distance 8 --targeting
python3 -B tests/bam_swarm2.py "$out/box.json" --distance 8 --host "$BAM_HOST" \
    --exe build/bam-arm64 --against "$out/java.json"
python3 -B tests/bam_swarm2.py "$out/players.json" --distance 8 --host "$BAM_HOST" \
    --exe build/bam-arm64 --targeting --against "$out/targets.json"
```

## Review

Ten high-reasoning workers took separate assignments with at most three
active at once. Work covered workstation disconnects, rotation ranges,
axolotl behavior, saved air, conversion timers, ambient flags, turtle
and dolphin respiration, ladder statistics, the personal crafting grid
and entity data filters. Desktop builds and Java checks ran one at a time.

Review caught a 4,800-point natural spawn value for axolotls, a duplicate
test registry, a selector fixture type error and a mutation of a borrowed
conversion record. A minecart control exposed a match for `raft` in the
`minecraft` namespace. The recorder now checks boat and raft suffixes.
All 21 new native tests passed. Both targets used Blood
0.0.26 and identical source manifests. AMD64 passed a restart check and all 48 new
observations. ARM64 also repeated the prior batch's 33 observations with
no regressions. The guest join on the playtest measured 20.0 TPS and
10.9 ms p95 tick work over 64 samples. This short check does not measure
performance under sustained load.

The last worker finished about 14½ minutes after the trial began. The
combined build, comparison and playtest restart took about 27 minutes
from setup. No matched sequential trial was run. These timings do not
establish a parallel speedup.
