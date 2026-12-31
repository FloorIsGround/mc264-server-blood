# Ground navigation on Java 26.4.1 and native ARM64

## What changed

BAM's ground search ranks candidates by distance travelled, surface costs
and 1.5 times the remaining straight-line distance. Partial paths keep
the unweighted distance to the goal. The search checks cardinal directions
in north, east, south, west order and uses the two side checks to reject
diagonal corner cuts. It keeps up to 512 cached body checks per search
and allows 128 visited nodes per mob plan, up from 64. Starting a new plan
invalidates the cache. Replanning reuses the previous route's storage.

The planner checks the space occupied by the mob, including its head, and
uses the same juvenile scale as movement collision. Open gates allow passage.
A fire-sensitive mob pays extra to walk adjacent to magma, even diagonally
above a hot floor. The follower checks the next waypoint again before
steering. A visible player beyond an exhausted partial route no longer
causes a direct charge over the edge.

The [search tests](../engine/pkg/xb_ai/walk_grid_tests.blood) exercise
width, headroom, cache invalidation and hazards. The [movement tests](../engine/pkg/xb_mobs/ground_navigation_tests.blood)
block the next waypoint, then separately test a mob stopping above a gap
and pursuing after a bridge appears.

## Comparison

The [protocol probe](../tests/bam_navigation.py) uses a private world per
server, seed 34, view 8, simulation 3. A Survival client with Resistance V
waits ten blocks from a summoned zombie. The client disables natural spawns,
sets the time to midnight during setup and starts each pursuit on the
obsidian platform under Normal difficulty.
The client records movement until the first swing or 12 seconds. A swing
indicates an attack attempt. Health loss is not measured. The wall
and tunnel obstacles in the last three courses appear after the first
block of pursuit. Network and command timing can change the exact moment the barrier appears.

We recorded two trials per course on the official Java server using the
supplied 26.4.1 bundle. The old ARM64 release ran once and the new one ran
twice per course on the TV box. Each repetition uses a new actor in the
same arena, clearing old obstacles and actors between trials. The
[scorer](../tests/bam_navigation_report.py) was defined after inspecting
Java and the baseline, before receiving candidate results.

A route matches if the swing outcome agrees, the lowest and highest
observed positions each differ by at most 0.30 blocks and the lateral
crossing is within half a block of the same Java trial. Crossings are
interpolated at the obstacle center, at both barriers on the switchback
and at the first and last missing columns of the broken floor. On the impassable gap the half-block
limit applies to closest approach instead. The height tolerance accommodates
discrete packet samples near a jump peak. These are engineering tolerances,
not statistical confidence bounds.

The [per-course results](navigation-779.csv) also include continuous errors.
Each trace is resampled at 51 points evenly spaced along horizontal path
length. The path error is mean Euclidean separation in blocks. Timing is
measured from spawn or from the first observed horizontal displacement over
0.02 blocks (pursuit) until the first swing. Errors average all pairings of
BAM and Java samples. The two Java trials are compared directly. Routes
can satisfy the crossing rule while taking different lines to the obstacle.

## Observed results

Both Java trials agreed under the crossing and height rules on all 14 courses.
Release `0af7eb8afba3` passed 10 of 14 attempts. The new native build
`1fc7219729dd` passed **28 of 28**. These are observations on the chosen
courses, not an estimate of all mob behavior.

| Course | Old BAM | Revised BAM | Java |
| --- | --- | --- | --- |
| Open gate | Jumped onto adjacent stone | Straight through twice | Straight through twice |
| Magma | Crossed 2.49 blocks off center | 3.95 and 3.96 | 3.95 both times |
| Deep gap | Fell 89.40 blocks in the capture | Stopped 7.207 blocks away twice | Stopped 7.207 blocks away twice |
| Baby tunnel | Detoured 2.82 blocks sideways | Straight through twice | Straight through twice |

The table uses the first received position at or past each obstacle, rounded.
The score instead interpolates the crossing. The adult detoured at the low
roof on both servers. Both also went around a new wall during pursuit.

Mean path separation fell from 0.604 to **0.225 blocks**. Java's own two
attempts averaged 0.158 blocks apart. The largest remaining BAM differences
were the adult tunnel (0.987 blocks) and broken floor (0.943). Java also
varied on these courses (0.631 and 1.391). On the switchback the two Java
routes coincided while the new BAM routes averaged 0.335 blocks away.
BAM improved the long detour from 0.941 to 0.064 blocks. The path metric
worsened on five courses, including the switchback and newly added wall.
There are too few runs to tell how much of a change is repeatable.

Across the 13 courses with an attack, mean absolute error from first
movement to first swing fell from **0.477 to 0.183 seconds**. Counting from
spawn, first-swing error increased from **0.574 to 0.756 seconds**. Initial
movement was observed after 0.108 to 2.980 seconds for Java and 0.060 to
3.702 for revised BAM. Java ran on loopback and BAM used an SSH tunnel.
Acquisition, AI scheduling, movement tracking and network timing can all
affect the result.

These tests do not establish parity for flying, swimming, interaction
with closed doors, climbing, or long-range navigation across chunk loads.
Width has a synthetic regression. The 14 paired courses use walking adult
and baby zombies. The load test also includes archers.

## ARM64 under load

The [load probe](../tests/bam_mob_load.py) placed four walls around a
Survival player moving in a five-block-radius circle. The walls leave a
sight line but require an adult attacker to route around an end. The mix
was three zombies per bow-equipped skeleton. All four CPU cores were
available at the temporary 1.8 GHz ceiling. The process used four workers,
view 8 and simulation 3. The regular LAN service remained online during
the isolated trials. These measurements cover a single moving player in
prepared terrain. They do not test simultaneous high-speed world generation.

In 400 ticks at each population, both releases rounded to 20.00 TPS and
no measured tick exceeded 50 ms of work. The table reports game work per
tick, excluding the wait for the next tick.

| Mobs | Old p95 | New p95 | New max | New arrows | New swings |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 12.028 ms | 12.033 ms | 27.979 ms | 27 | 6 |
| 32 | 11.259 ms | 10.514 ms | 21.379 ms | 54 | 12 |
| 64 | 11.730 ms | 12.526 ms | 24.528 ms | 100 | 42 |

The new process peaked at 297.48 MiB resident and the box reached
58.1 °C. The longest measured tick interval was 51.136 ms. The full
session averaged 18.91 TPS including a 4.45-second gap at age 69, before
the arena was ready at age 120 and combat started at age 260. The old
build had a 4.25-second gap at the same age and averaged 18.95 TPS overall.
The cause of the pre-combat pause remains open.

All 13 [combat scenarios](mob-encounters-779.md) passed again in a
separate single run on the new build, scored against the existing Java
recordings. The probes verify outcomes, not exact tick-by-tick behavior.

A second run on the revised build extended each crowd size to 1,200 ticks
(60 seconds). All participants sent movement packets in every leg.

| Mobs | TPS | p95 work | Max work | Ticks over 50 ms | Arrows | Swings |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 20.00 | 12.219 ms | 30.782 ms | 0 | 80 | 10 |
| 32 | 20.00 | 11.278 ms | 24.115 ms | 0 | 160 | 9 |
| 64 | 20.00 | 13.663 ms | 53.821 ms | 1 | 320 | 117 |

The busiest leg had a 53.826 ms maximum start-to-start interval.
The long run reached 59.6 °C and 296.63 MiB peak resident memory.
The full session including a 4.45-second setup pause averaged 19.56 TPS.
CPU frequency counters showed no residency above 1.8 GHz during the trials.
The server had spare CPU capacity in this prepared arena. The four workers
are available for chunk tasks and a mob search runs on the simulation thread.
These figures do not imply that mob AI saturates all four cores.

## Release verification

The broader test selection passed 273 of 274 checks. The only failure,
the knockback packet assertion, also reproduced on the previous release's
source manifest. The old test discarded the immediate damage response and
looked for any mob's movement packet on the next tick. The corrected test
decodes the struck cow's impulse and verifies that its position advances.
It passed in a 41-check rerun. The ARM64 rebuild after this test change
was byte-identical to the executable used for all candidate measurements.

The live join verified protocol 779, four workers, view 8 and simulation 3.
The client received 329 chunks, then unloaded 280 when it reduced its view.
The playtest stays Creative and Peaceful. The combat probes run separately.

## Reproduce

Follow the [reference setup](reference.md) and use the prepared private
runtime. Set `BOX` to the SSH destination and `OLD` and `NEW` to local
paths for two distinct ARM64 executables already staged on the box, each
with its matching manifest and notices. Use new output paths for each run.
The probes use disposable saves and do not change the regular playtest.

```bash
out=$(mktemp -d build/nav.XXXXXXXX)
python3 -B tests/bam_navigation.py --reference --repeat 2 "$out/java.json"
python3 -B tests/bam_navigation.py --host "$BOX" --exe "$OLD" "$out/before.json"
python3 -B tests/bam_navigation.py --host "$BOX" --exe "$NEW" --repeat 2 "$out/after.json"
python3 -B tests/bam_navigation_report.py "$out/java.json" "$out/before.json" "$out/after.json" > "$out/routes.csv"
python3 -B tests/bam_mob_load.py --obstacles --host "$BOX" --exe "$OLD" "$out/old-load.json"
python3 -B tests/bam_mob_load.py --obstacles --host "$BOX" --exe "$NEW" "$out/load.json"
python3 -B tests/bam_mob_load.py --obstacles --seconds 60 --host "$BOX" --exe "$NEW" "$out/minute.json"
python3 -B tests/test_bam_navigation.py
python3 -B tests/bam_mob_encounters.py --host "$BOX" --exe "$NEW" "$out/combat.json"
scripts/blood --frozen test xb_ai xb_mobs -k 'BAM navigation' -k 'astar ' -k 'BAM pursuit'
```

Use `--check` with the route report to fail on any candidate mismatch.
Keep world data, raw captures and executables outside version control.
