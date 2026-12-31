# Decoration order in Blood & Metal

## Latest view-8 comparison

The [seed A follow-up](seed-a-779.md) includes all 16 Overworld windows
and two timed ARM64 flights. The [first square-ring comparison](scheduler-779.md)
covers the four targets on B and C. Local views still use the original
distance rule. The results below document its development and the independent
checks for saved boundaries.

## Initial planner

The [Blood planner](../engine/pkg/xb_worldgen/decoration_wave.blood) ranks
requests before workers start generating chunks. Every full chunk needs
up to nine decorators in the surrounding 3 by 3 area. Two decorators
can change each other's inputs if their centers are at most two chunks
apart on both axes. The scheduler records the first admission of each
decorator, so workers can finish in any order.

For a fresh, stationary view, the player gets the first request. Three
neighbors follow, chosen by the estimated bucket order of Java's player
tickets. A 65 by 65 tracking square fits an 8,192-slot table. A distant
move can touch enough old and new tickets to grow that table to 16,384.
We estimate the union of the squares and remember the larger size until
the player leaves that dimension. No ticket table is allocated for this.

The next requests favor proximity to those four positions. The score
is squared distance from the viewer plus four times the smallest squared
distance to one of the four. Lower scores go first, with ties by Z then X.
The multiplier was selected using the small Java traces. This approximates
the order in which work becomes ready. It cannot predict the exact timing
of Java workers, ticket collisions or all previous visits.

The live server scans a bounded window. It retains flight prediction,
multi-viewer fairness, acknowledgement pacing and center-first delivery.
A failed submission never reserves a decorator. Previously saved terrain
is loaded as before. The 4-core profile retains four workers, eight
terrain jobs and shared in-progress terrain. No Java process runs on the TV box.

## Fresh seeds

See the [view-8 holdout report](holdout-779.md) for five Java runs per seed
on sites that did not inform the scheduler. The earlier survey below measures
changes on the sites used to tune the ordering model.

## Four-seed survey

The two Java recordings for each of 268 sites come from the
[26.4.1 survey](worldgen-parity.md). Each fresh 7 by 7 sample has
81 decorator origins and 720 potentially overlapping pairs. The order
score counts the fraction of those pairs with the same relative order
in the native sampler and Java, against both recordings. Block comparisons
use the same single Java reference for the old and new native schedules.

| Measurement | Previous order | New order | Java against Java |
| --- | ---: | ---: | ---: |
| Overlapping pairs in the same order | 91.17% | 93.30% | 92.89% |
| Different block states | 1,645,676 | 1,243,941 | 1,595,871 |
| Exact chunks out of 13,132 | 5,971 | 6,863 | 7,830 |
| Same state at occupied positions | 99.6083% | 99.7038% | 99.6202% |
| Mean absolute height error, blocks | 0.251 | 0.204 | 0.260 |

There were 25,844 order disagreements in 385,920 comparisons, down
from 34,062, a **24.13% reduction**. Every sampled biome volume matched. Block differences
fell at 199 sites, rose at 27 and stayed unchanged at 42. These sites
informed the model. A higher average than a Java repeat on one metric
does not establish a perfect match. The generator never reads the
recordings or the test coordinates.

| Dimension | Chunks | Exact before | Exact now | Occupied match now |
| --- | ---: | ---: | ---: | ---: |
| Overworld | 11,172 | 4,376 | 5,205 | 99.7112% |
| Nether | 980 | 619 | 678 | 99.4960% |
| End | 980 | 976 | 980 | 100.0000% |

## View 8 on the TV box

Two new Java worlds and two disposable ARM64 worlds each received the
same six long teleports on seed 34. The Java observer recorded decorator
entry without inspecting block writes. Each destination delivered 329
new chunks. The longer jumps exposed the larger ticket table, which
informed the final planner. Java used two logical processors, simulation
distance 5 and a 1.5 GiB heap. The TV box used simulation distance 3.
Both ran Creative and Peaceful.

| Measurement | Previous ARM64 | New ARM64 | Java against Java |
| --- | ---: | ---: | ---: |
| Predicted pair order agreement | 92.22% | 92.68% | 97.87% |
| Different states against Java run 1 | 437,397 | 414,023 | 329,852 |
| Different states against Java run 2 | 427,349 | 414,033 | 329,852 |
| Exact chunks against run 1 | 938 | 971 | 1,355 |
| Exact chunks against run 2 | 913 | 950 | 1,355 |
| Occupied match against run 2 | 99.3377% | 99.3581% | 99.4886% |

The order row compares predicted admissions to observed Java starts.
The other rows use decoded client packets. The new server and the
independent desktop probe agreed on all 194,052,096 block states,
all biome volumes and all measured heights. No Java order was supplied.

| Center chunk X, Z | Different states before | Different states now | Java repeat |
| --- | ---: | ---: | ---: |
| 67, -91 | 15,700 | 14,372 | 9,081 |
| 53, 195 | 382,368 | 370,795 | 306,290 |
| -90, 48 | 13,118 | 12,581 | 3,446 |
| -137, -2 | 4,711 | 6,034 | 2,408 |
| 238, 143 | 6,590 | 6,681 | 5,197 |
| -211, -357 | 4,862 | 3,570 | 3,430 |

The per-site table uses Java run 2. The native packet captures used
builds `5d700969d5c5` and `49528aa22a39`. The credits and packaging changed
in `6a0c00e9cbec`. The renamed BAM release `6c68fae2b504` uses
the same planner. Both its ARM64 and AMD64 generation probes were
byte-identical to the tested probes. I repeated all six teleports on
the release build. The 1,974 chunks matched the intermediate ARM64
build on every block state, biome and measured height. Seventy-seven
raw packet payloads differed outside those comparisons.

The bamboo jungle alone accounts for about 90% of the new differences. Two sites regressed. The wider
view shows a smaller gain than the small survey. The next useful
comparison would track which neighboring chunks are ready beyond
the first four tickets during a continuous flight.

## Trees at a saved boundary

A clipped birch was reproduced in seed 34 at X 1160, Z 1023. The trunk
was five logs tall, starting at Y 77. The top crossed into another region
at Z 1024. The north chunk (72, 63) had no disk record, while the south
chunk (72, 64) had already been saved. The north side sent to the player
matched all 98,304 states of a fresh, north-first view. The old south
side had air at all 21 positions where the same tree placed leaves.
Recreating the entire south chunk would have changed 1,039 blocks.

The [generator](../engine/pkg/xb_worldgen/crown_edges.blood) now records
the actual leaf placements outside a tree's home chunk, along with a
trunk and a source leaf that must still be present. It uses the existing
tree placements without drawing any extra random numbers. Pending groups
are bounded to 8,192 words per source and travel with the source chunk
as `bam:canopy_v1` in Anvil. New data-backed chunks enter the dirty save
queue even when a lighting change never marks them dirty.

When both sides are resident, the [server](../engine/pkg/xb_server/crown_edges.blood)
checks each group once. It adds leaves only if the entire target group
is air and the source checks pass. Existing blocks, liquids and partially
occupied groups are left alone. A consumed group is retired even if a
placement was blocked, so trimming the crown later does not trigger a
replay. The normal block update path updates heights, clients and light.

This fixes missing leaf sections when a generated tree meets a previously
saved boundary. It does not reconstruct arbitrary branches, infer which
empty cells were deliberately cleared before first contact, or recreate
a clipped tree in two previously saved chunks that have no placement
record. The repair never replaces a whole chunk.

The [ARM64 regression](../tests/bam_canopy.py) creates three sessions in
one disposable world. It saves the south side first, sets aside the test
world's north region, then requests the tree from the north. The previous
server produced the correct trunk with **0 of 21** crossing leaves.
The fix delivered **21 of 21** exact leaf states and retained all 21 after
another restart. The [Blood test](../engine/pkg/xb_server/crown_edges_tests.blood)
also covers a removed trunk, a blocked destination, a later trim and
invalid metadata. All 294 packets in six fresh 7 by 7 checks matched
the previous build byte for byte.

To repeat after staging a build with `scripts/install-arm64 "$BOX"`, use
a new output path. Only the private SSH probe world is modified.

```bash
scripts/build amd64 columns
python3 -B tests/bam_canopy.py "$BOX" build/birch-check.json
```

## River house at X 864

The seed-34 playtest screenshot was taken around (857, 65, 450). A village
house crosses from chunk (53, 27) into (54, 27). Eight older snapshots
contained the same eastern record and no western record. That eastern record
was still byte-identical after decompression on the playtest server.
The snapshots cannot identify which exact generator first wrote it.

On the TV box, release `98afdc35690f` generated the full building in a fresh
world. All 1,120 states in X 862 through 875, Y 63 through 70 and Z 435
through 444 matched the independent desktop probe, both fresh and after a
clean save and restart. The second session restored all 49 requested columns.

A separate disposable world received only a copy of the old eastern record.
It restored one column and generated 48. The western wall matched fresh
generation and all 960 eastern cells in the sample were air. This reproduced
the missing 122 blocks exactly, including the roof, door and bed.
The live world was left intact. The server cannot tell an old empty area
from a player's deliberate demolition by inspecting air alone.

The [river house regression](../tests/bam_village_seam.py) checks fresh
generation and reopening in private worlds. It never reads a live save.

```sh
python3 -B tests/bam_village_seam.py "$BOX" build/river-house.json
```

## Regression checks

The [serial replay](../tests/bam_schedule.py) compares complete packets
from four workers to a single worker given the same admissions. It also
reports which raw states changed during packet preparation. On the
four seed-34 sites below, all 196 packets per mode matched serial output
for the previous order, the fresh wave and the jump. Requiring raw
states to equal finished packets failed for 630 states on the previous
build and the same 630 with the old order on the new build. The fresh
wave had 645 such changes and the jump had 630. They were bubble
columns, fence connections and removal of unsupported vegetation.

The [portability check](../tests/beichen_architecture.py) compared 24 fresh
windows across all three dimensions. All 1,176 packet payloads including
light and their submission order matched on ARM64 and AMD64. The two-viewer
ARM64 check also passed dimension changes, view changes, saved blocks and
reconnection in the saved dimension.

## Reproduce

Use the [setup guide](../README.md#build-and-run) and the two history
captures per seed in the [survey](worldgen-parity.md). Use empty output
paths. The TV commands require a staged executable, an SSH destination
in `BOX` and the operator's accepted EULA. All probe worlds are disposable.

```bash
scripts/build amd64 columns
scripts/build arm64 columns
d=build/parity-779
exe=build/bam-columns-amd64
for seed in 34 1 -903298721 481516234200017; do
    python3 -B tests/bam_decoration_order.py "$d/first-$seed" "$d/second-$seed" \
        --exe "$exe" --output "$d/order-$seed.json"
done
for mode in pool wave jump; do
    python3 -B tests/bam_schedule.py "$d/serial-$mode.json" --exe "$exe" \
        --order "$mode" --verify-stream --survey "$d/native-34" \
        --sites old_growth_spruce_taiga bamboo_jungle basalt_deltas end_highlands
done
python3 -B tests/beichen_architecture.py "$BOX" "$d/portability.json" \
    --local "$exe" --arm build/bam-columns-arm64 --radius 3 --order wave
for run in java1 java2; do
    python3 -B tests/bam_decoration_views.py "$d/$run"
done
python3 -B tests/bam_decoration_views.py "$d/tv" --host "$BOX" \
    --exe build/bam-arm64
python3 -B tests/bam_decoration_order.py "$d/java1" "$d/java2" \
    --views --arm "$d/tv" --exe "$exe" --output "$d/jumps.json"
```

For an A/B run, record the previous staged executable in a separate
folder and supply both folders to `--arm`. The packet comparison uses
the second Java folder as its block reference. Reverse the two Java
folders for the other comparison. See the [flight results](preview.md)
for tick timings and view coverage.
