# Specialist navigation and target selection in 26.4.1

## Method

An instrumented protocol 779 client followed live actors in disposable
seed-34 worlds at view 8 and simulation 3. The supplied official Java
server ran locally. Both native ARM64 builds ran on the four-core TV box,
with a 1.8 GHz maximum. The separate LAN playtest stayed online in Creative
and Peaceful while these private arenas used Survival and Normal difficulty.

The [encounter probe](../tests/bam_specialists.py) resets the actors and
time of day between trials. The client measures displacement from spawn,
swings, projectile type and owner, guardian event 21, and when a wall
appears during a pursuit. The two villagers start five blocks from a
stationary zombie in separate trials. One has an opaque wall between them.
For aquatic tests the probe fills an enclosed pool and gives the player
water breathing. Resistance and fire resistance let the client observe
multiple attacks. A swing or charge signal alone does not prove damage.

The [score](../tests/bam_specialists_report.py) classifies the following
observable decisions. These thresholds were chosen after reviewing the
Java and previous BAM captures, before testing the new build.

| Group | Observations |
| --- | --- |
| Spiders | Ignore a player in open daylight, pursue at night, climb a new three-block wall and swing within reach. |
| Villagers | Reach 12 blocks of separation from a visible zombie. Stay on the correct side of a wall in the occluded trial. The hidden control alone cannot distinguish a stroll from panic. |
| Flying hostiles | Cross a new wall during a vex charge. Observe an elevated blaze's three fireballs at roughly 0.3 s spacing. Check movement without firing from a high ghast start and two shots about three seconds apart from a level start. |
| Aquatic hostiles | Drowned leave a dry player alone in daylight, pursue at night, and descend and swing underwater in daylight. Guardians signal a beam at range with sight and stop behind cover. |

The open vex run was variable. One Java vex approached within one block,
the other wandered away. This case stays in the [trial data](specialists-779.csv)
with the match column blank. All other decisions agreed in both Java trials.
Two samples cannot establish the full range of Java behavior. Agreement
here is narrower than identical navigation, attack timing or damage.

## Implementation

- Ground navigation now lets spiders press against a nearby wall without
  authorizing a direct charge over an open drop. Cave spiders use the same
  daylight checks. Villagers stagger threat scans, check sight and dimension,
  and use bounded ground paths to escape.
- Drowned filter players by water contact in daylight and sample loaded
  cells for shelter. Guardians patrol short water segments and charge a
  visible target with a warmup, target metadata and a cancellable beam.
- Vexes steer in three dimensions, coast past a dive and can pass through
  blocks within loaded terrain. Ghasts drift independently of their aim.
  A ghast must start targeting within four vertical blocks. An actor that
  changes altitude during a trial may legitimately acquire a target later.
  The projectile carries its owner's ID through the existing fireball path.
- New target searches run on the first tick, then alternate by entity ID
  and actor age. The default selector interval is measured in half-rate
  updates. Retaining an existing target does not wait for another search.

The work covers these observed encounters. It does not establish parity
for other aquatic species, villager work and sleep schedules, all aerial
attack patterns, light from individual torches or prolonged multiplayer play.

## Observed outcomes

BAM release `1fc7219729dd` met **7 of 15** scored decisions in one
attempt per course. Release `348429bbb829` matched **28 of 30** in two
attempts per course. These are counts for this suite. The trial list
deliberately targets known weak areas, so a percentage of overall game
parity cannot be inferred from these counts.

| Courses | Previous | Revised | Observations on the revised build |
| --- | ---: | ---: | --- |
| Spiders | 2/4 | 8/8 | Both species ignored the player in open daylight. A spider climbed the new wall and swung in both trials. |
| Villagers | 1/2 | 4/4 | A visible zombie caused flight to 13.98 blocks, compared with 13.90 and 14.78 on Java. Neither run passed through the wall. |
| Flying hostiles | 1/4 | 6/8 | Both vexes crossed the wall. Blazes emitted three shots about 0.30 s apart. Level ghasts emitted shots about three seconds apart. |
| Aquatic hostiles | 3/5 | 10/10 | Drowned ignored dry daylight targets but pursued wet ones. Guardians signalled two beams per open trial and none behind cover. |

Both high-start ghasts drifted down before firing. The original
two Java ghasts never entered the four-block vertical band and never fired.
Following a high-start discrepancy on the preliminary build, we ran **four additional Java trials**
on two fresh worlds. Two ghasts entered the band and fired. The other two
stayed above it and did not fire. The final score still uses the two
original Java controls. Firing after a descent does occur in Java, though
the timing distribution remains unverified. The band entry times below use the first received position within four vertical blocks,
which may precede acquisition. They cannot identify the exact target tick.

| High-start control | First entry in seconds | Fireballs in seconds |
| --- | ---: | --- |
| Extra Java A1 | 3.747 | 4.847 |
| Extra Java A2 | None | None |
| Extra Java B1 | 0.898 | 1.899 and 4.898 |
| Extra Java B2 | None | None |
| Revised BAM 1 | 0.900 | 1.951 and 4.950 |
| Revised BAM 2 | 1.751 | 3.750 |

First swings still came earlier in several BAM trials. Times are measured
from the spawn packet on the observing client, using loopback for Java and
an SSH tunnel for ARM64. They include acquisition, navigation and tracking.

| First swing | Java runs (s) | Revised BAM runs (s) |
| --- | --- | --- |
| Cave spider at night | 3.35, 3.25 | 2.80, 1.95 |
| Spider climbing | 5.50, 5.50 | 4.35, 4.20 |
| Drowned in water | 8.90, 8.95 | 8.55, 7.50 |

The new build does not reproduce the spread of every movement path. For
example, the two revised vexes both approached the player in open air.
Only one Java vex did so. The random choices are not synchronized.

## TV box load

Each [load profile](../tests/bam_mob_load.py) used a separate arena, one
moving player, four workers, a 1.8 GHz ceiling, view 8 and simulation 3.
An obstacle ring with four exits surrounded the player on land. Each eight
actors added two spiders, one cave spider, one vex, one villager, two
zombies and one skeleton. The pool had three drowned per guardian.
The 64-mob samples include 62 actors sending position updates on land
and 63 in water. Two stationary villagers on land and one stationary
guardian underwater remained in the population.

| Arena | Mobs | TPS | p95 work | Peak work | Swings | Arrows or beams |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Land | 16 | 20.00 | 11.465 ms | 30.501 ms | 71 | 20 |
| Land | 32 | 20.00 | 10.301 ms | 27.718 ms | 101 | 40 |
| Land | 64 | 20.00 | 12.231 ms | 27.355 ms | 194 | 80 |
| Pool | 16 | 20.00 | 11.743 ms | 30.743 ms | 9 | 23 |
| Pool | 32 | 20.00 | 9.174 ms | 24.427 ms | 11 | 47 |
| Pool | 64 | 20.00 | 11.256 ms | 27.336 ms | 51 | 95 |

Each row covers 600 consecutive server ticks. Movement and both attack
types were required in each leg. The probe checks the actor roster, drains
buffered clocks before starting, and rejects a dead observer. All six legs
had 20 health throughout with Resistance V, and all 3,600 ticks stayed
under 50 ms of work. The longest start-to-start interval was 52.535 ms.
Maximum resident memory was 296.07 MiB and peak device temperature was
62.2 °C. All four cores remained available. The mob simulation runs on
the main thread and did not need to saturate all cores in these scenes.

The full sessions averaged 19.31 TPS on land and 18.98 underwater. They
include a pause at game age 69 of 4.15 and 4.13 seconds respectively,
before the arena was ready at age 120. The earlier ground tests showed a
similar gap. Its cause is unresolved. These are short single-player tests
in generated arenas, not a stress test combining flight through new terrain
with combat.

### Failures that affected the measurement

The first mixed-land test counted extra server clocks queued during setup.
We discarded those timings and repeated the test. In a separate failed
underwater trial, attacks stopped at the highest population. A repeat
with health tracking confirmed that the player died. The magic component
of the guardian beam had been given an empty mitigation profile. This
incorrectly discarded Resistance and enchantment protection. The damage
type itself already skips armor. BAM now preserves the profile and tests
both a protected and an unprotected player through a full charge.
Only the final fixed executable is included in the tables.

## Blood 0.0.26

The active engine, sampler, probes and workshop use Blood 0.0.26.
The test-only `verify` dependency is locked to the same release. Only
replaying the archived upstream patch sequence uses its historical
0.0.25 compiler. The [upstream release notes](https://github.com/anomalyco/blood/releases/tag/v0.0.26)
describe the migration. Its rewrite preview proposed no automatic edits.
The upgrade required direct dependencies for NBT in loot, math in the
column sampler and the compatibility package in the lighting tests.

On this Fedora host a 23.1.8 Clang driver initially loaded 23.1.6 libraries.
Blood warned about a possible loop-vectorization miscompile. The release
uses signed Fedora 23.1.8 packages extracted under `.tools/`. The launcher
and C driver select matching shared libraries, including when the compiler
filters the environment. An isolated release and the two final builds
completed without that warning. Both architectures have the same source
manifest. A separate default ARM64 build reproduced the clean executable
byte for byte.

Validation included the following overlapping selections.

- All 51 focused checks passed, including protected and unprotected guardian
  hits, ordinary pursuit, a drop with a missing bridge and projectile tracking.
- All 128 AI, mob and lighting checks, 171 world generation checks and 47
  protocol gameplay checks passed. The optional saved-surface census had
  no data directory and returned early. The latter gameplay selection also
  passed after the final protection fix.
- The workshop and noise preview passed source checks. Registry generation
  reproduced the checked-in metadata byte for byte across 37,840 states
  and 1,311 blocks. The AMD64 executable passed two loopback joins in the
  same temporary world with a save and restart between them.
- Targeted lint exited successfully. Its 22 advisory findings refer to
  pre-existing declarations or loops in four files. No warning was suppressed.

This is a focused upgrade check. It does not cover every backend, optional
dataset or game mechanic.

## Reproduce

Start with the [reference setup](reference.md). Set `BOX` to the SSH
destination and `OLD` and `NEW` to local paths for the matching staged
executables. The level ghast was recorded separately on Java and on the
older build. Pass both captures for each of those roles to the scorer.
For a fresh comparison each role can instead use a single full capture.

```sh
out=$(mktemp -d build/specialists.XXXXXXXX)
python3 -B tests/bam_specialists.py "$out/java.json" --reference --repeat 2
python3 -B tests/bam_specialists.py "$out/before.json" --host "$BOX" --exe "$OLD"
python3 -B tests/bam_specialists.py "$out/after.json" --host "$BOX" --exe "$NEW" --repeat 2
python3 -B tests/bam_specialists_report.py --java "$out/java.json" --before "$out/before.json" --after "$out/after.json" > "$out/outcomes.csv"
python3 -B tests/bam_mob_load.py "$out/land.json" --host "$BOX" --exe "$NEW" --profile land --obstacles --seconds 30
python3 -B tests/bam_mob_load.py "$out/water.json" --host "$BOX" --exe "$NEW" --profile pool --seconds 30
python3 -B tests/test_bam_specialists.py
scripts/blood --frozen test xb_mobs -k 'BAM specialist'
```

Keep the raw actor paths, runtime files, saves and local reports out of Git.
