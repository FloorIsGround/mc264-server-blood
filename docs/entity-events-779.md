# Entity updates in Java Edition 26.4.1

The tests used the operator's official 26.4.1 server on the desktop and native
ARM64 builds on the four-core TV box at 1.8 GHz. Each ran a disposable seed-34
world at view 8 and simulation 3. A protocol 779 client measured the packets
it received. Rendered frames were outside the test.

The [report](../tests/bam_entity_report.py) checks both deaths, the crater
and fuse sequence, the hostile gaze route and passive pitch. Java passed
5/5 checks, the previous build passed 0/5 and the new ARM64 build passed
10/10 across two runs. The AMD64 build from the same Blood 0.0.26 source
manifest passed a separate join, save and restart test on the desktop.

## Death and TNT

The [event probe](../tests/bam_entity_events.py) killed a cow by command,
then used flint and steel on one of two adjacent TNT blocks with a pig nearby.
A 7 by 7 dirt platform spanned two chunks with an obsidian floor underneath.
For 196 positions the probe compared the last live block state against a new
connection's chunk data, including both TNT positions. Random blast rays and
the short fuse can change crater sizes. The relevant comparison is live
versus reloaded in the same trial.

| Build | Cow death to removal | TNT ignited | Visible changes | Stale cells |
| --- | --- | --- | --- | --- |
| Java | 1.005 s | 2 | 148/148 | 0 |
| BAM 348429bbb829 | Immediate | 1 | 1/96 | 95 |
| BAM fab450605f71 trial 1 | 0.949 s | 2 | 149/149 | 0 |
| BAM fab450605f71 trial 2 | 0.968 s | 2 | 148/148 | 0 |

Java sent event 3, dying pose and zero health, then event 60 and removal.
The previous build removed both actors immediately and omitted health.
Existing viewers now retain only the dying representation for 20 game ticks.
No new viewers acquire a dead actor. Vehicles still disappear immediately.
The server resolves combat, loot and credit on the original tick.

The old blast path discarded the world's pending changes before the normal
block update flush. The fix leaves them queued and primes TNT hit by a
blast with a 10 to 29 tick fuse, preserving the initiating owner. A chain
uses a single tracker reconciliation per blast.

## Look direction

The [gaze probe](../tests/bam_gaze.py) slowed a zombie and a cow. The player
moved from level ground up two blocks, down four and back to level.
Error is the largest wrapped difference between a received angle and the
eye-to-eye direction for that run's actual positions. The cow can look away.
Its check rejects sustained unrelated pitch and allows a glance at the player.

| Build | Maximum zombie head yaw error | Maximum zombie pitch error |
| --- | ---: | ---: |
| Java | 1.41° | 1.37° |
| BAM 348429bbb829 | 13.85° | 26.54° |
| BAM fab450605f71 trial 1 | 1.41° | 0.64° |
| BAM fab450605f71 trial 2 | 1.03° | 1.27° |

BAM sends head yaw separately from walking direction, even when stationary.
Head-only updates leave the relative position baseline intact. Ground mobs
relax their gaze when they lose sight. Creative visitors can attract glances
without becoming combat targets. The existing flight controllers are separate.

## TV box load

The [land obstacle profile](../tests/bam_mob_load.py) mixed zombies, skeletons,
spiders, cave spiders, villagers and vexes. One client moved through the
arena on Normal. Each step lasted 600 ticks. These are single 30-second
samples with the separate LAN playtest online.

| Actors | Moving | TPS | p95 work | Maximum work | Longest interval |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 16 | 20.00 | 11.101 ms | 47.773 ms | 50.714 ms |
| 32 | 31 | 20.00 | 9.505 ms | 28.328 ms | 50.771 ms |
| 64 | 64 | 20.00 | 12.962 ms | 29.624 ms | 50.975 ms |

No tick in those samples required more than 50 ms of work. Intervals include
waiting between ticks. A separate 4,170.722 ms gap at world age 69 occurred
before the arena was ready at age 120. The first measured leg began at 320.
All 89 region writes succeeded. This workload does not measure large TNT chains,
terrain streaming during flight or multiplayer capacity.

## Reproduce

Set `BOX` to the trusted TV box, `NEW` and `OLD` to local paths for the
staged executables and `out` to a new private output directory.
Keep all captures and game files outside Git.

```bash
mkdir -p "$out"
for probe in bam_entity_events bam_gaze; do
    python3 -B "tests/$probe.py" "$out/java-$probe.json" --reference
    python3 -B "tests/$probe.py" "$out/before-$probe.json" --host "$BOX" --exe "$OLD"
    python3 -B "tests/$probe.py" "$out/after-$probe.json" --host "$BOX" --exe "$NEW" --repeat 2
done
python3 -B tests/bam_entity_report.py \
    --java "$out/java-bam_entity_events.json" "$out/java-bam_gaze.json" \
    --before "$out/before-bam_entity_events.json" "$out/before-bam_gaze.json" \
    --after "$out/after-bam_entity_events.json" "$out/after-bam_gaze.json"
python3 -B tests/bam_mob_load.py "$out/land.json" --host "$BOX" --exe "$NEW" --profile land --obstacles --seconds 30
```
