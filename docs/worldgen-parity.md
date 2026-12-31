# Blood & Metal world generation

## Fresh seeds at view 8

The [five-repeat comparison](holdout-779.md) tests the ARM64 server against
20 fresh Java worlds on four additional seeds. Six of 24 sites exceeded the
observed Java mismatch range. All sampled biome volumes matched.

## Current generation order

The [decoration ordering report](decoration-order.md) supersedes the
independent scheduling results below. On the same 13,132 chunks,
6,863 matched Java exactly and 99.7038% of occupied positions matched.
The report also compares six view-8 teleports on the TV box. The
original survey below records the radial baseline and its reproduction
steps. Ordered replay and terrain generation are unchanged.

## 26.4.1 validation, December 29

The four-seed test matched the supplied Java server on **every sampled biome
volume**. Raw terrain and the completed block states also matched at the same
generation order. With independent scheduling, **99.6083%** of positions occupied
in either world held the same block and properties. Two independent Java runs
matched at **99.6202%**. Exact chunk counts and the Nether show a larger gap.

These measurements describe the tested generation paths. They cannot establish
a percentage for gameplay, other seeds, custom data packs or upgraded worlds.

| Dimension | Sampled chunks | Exact biome volumes | Exact block volumes | Exact between Java runs | Occupied match | Java repeat | Height error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Overworld | 11,172 | 11,172 | 4,376 | 6,142 | 99.6231% | 99.6230% | 0.294 |
| Nether | 980 | 980 | 619 | 711 | 99.2436% | 99.4723% | 0.000 |
| End | 980 | 980 | 976 | 977 | 99.9932% | 99.9980% | 0.003 |
| All | 13,132 | 13,132 | 5,971 | 7,830 | 99.6083% | 99.6202% | 0.251 |

Each view contains 49 full-height chunks. The comparison covers 57 Overworld,
five Nether and five End targets per seed. All 67 naturally observed biome IDs
occurred. The Void was absent. This is a deliberately broad biome sample with
equal target counts per seed. It does not weight areas by their frequency.
The height metric is mean absolute error in top occupied Y, in blocks.
It includes vegetation. The Nether roof can mask large underground differences.

| Seed | Occupied match | Independent Java repeat | Entire chunks identical out of 3,283 |
| ---: | ---: | ---: | ---: |
| 34 | 99.6334% | 99.6170% | 1,613 |
| 1 | 99.6975% | 99.7287% | 1,595 |
| -903298721 | 99.6404% | 99.6015% | 1,442 |
| 481516234200017 | 99.4633% | 99.5370% | 1,321 |

## How to read the results

- Java runs in disposable loopback worlds using the operator's 26.4.1 bundle,
  protocol 779 and data version 5141. The reference process uses two logical
  CPUs and a maximum 1.5 GiB heap. The native sampler uses the private
  runtime data prepared from the same bundle.
- The [Java observer](../tests/compat/GenerationTrace.java) records the terrain
  before decoration, the order of the source chunks, their writes, and the
  completed chunks. The reconstruction checks these writes against all
  13,132 recorded final chunks before scoring the native generator.
- [Ordered replay](../tests/beichen_stage_diff.py) supplies the seed, dimension,
  source coordinates and visit order to Blood. It includes earlier nearby work
  from spawn or travel. Blood creates its own terrain and placements. No Java
  block array is fed into generation. Across 268 views this matched
  **2,027,814,912** raw states in 9 by 9 windows and **1,226,702,848**
  decorated states in their 7 by 7 interiors. These are counts of comparisons.
  The larger windows can overlap. Earlier recordings without complete history
  are outside this total.
- The table uses the **independent** four-worker sampler and decoded client
  packets. It submits center-first requests with eight outstanding tasks and
  uses no Java order. Each comparison counts a match only at the same position
  with the same full state. Shared empty sky is excluded from the occupied
  metric. Whole-chunk equality also distinguishes the three air states.
  There were 1,645,676 differing cells versus 1,595,871 between Java runs.
  The Java repeat height error was 0.260 blocks.
- The full comparison ran on AMD64 with sampler `e773b3d6e3d7`. The
  four-core TV box ran the same 268 complete 7 by 7 windows with ARM64
  sampler `5de722593f22`. All **13,132 packets** matched byte for byte
  across CPU targets, including light. Each view began with a fresh cache.
  The test compared the native sampler outputs using identical request
  order, independently of the Java scoring. This establishes portability
  for the measured path. Player movement and updates can change live results.
  Three runs at the same request order (serial and two worker-pool runs)
  produced matching bytes for 1,046 requests, including a 752-request route
  through cache retirement.
- A separate [same-order delivery check](../tests/bam_schedule.py)
  compared 52 windows before and after packet preparation. Of 211,943,424
  states, 5,063 differed. The differences were 2,738 water to bubble column
  updates, 1,944 fence connections, 275 End exit fountain edits and 106
  unsupported plants. No other state pairs appeared. This check exposes
  finishing work that the raw stage comparison does not measure.

## What differs in independently delivered terrain

The overall occupied score gives frequent materials more weight. This
[per-block comparison](../tests/bam_materials.py) takes each block of a
given type in the first Java recording and checks its exact state and
coordinates in each other run. The denominator here is the Java count.
The last two columns separately count blocks in the other run that have
no exact match in the first. A different property at the same coordinate
can count as both a missed and an unmatched state.

| Block family | Java count | Exact native | Exact Java repeat | Unmatched native | Unmatched Java repeat |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bedrock | 10,086,772 | 100.000% | 100.000% | 0 | 0 |
| Cave air | 571,286 | 99.423% | 99.439% | 4,203 | 4,303 |
| Water | 17,446,847 | 99.834% | 99.862% | 26,685 | 24,285 |
| Lava | 1,899,627 | 99.903% | 99.920% | 863 | 907 |
| All ore blocks | 5,044,674 | 99.316% | 99.396% | 34,091 | 29,979 |
| Diamond ore, both forms | 268,256 | 99.904% | 99.938% | 284 | 193 |
| Ancient debris | 1,473 | 99.932% | 100.000% | 0 | 0 |
| Basalt | 1,986,708 | 97.615% | 98.761% | 46,948 | 25,589 |
| Grass blocks | 1,262,813 | 99.259% | 99.290% | 9,125 | 8,938 |
| Short grass | 169,474 | 88.548% | 87.161% | 19,485 | 21,522 |
| Logs | 203,776 | 75.820% | 77.242% | 48,874 | 45,367 |
| Leaves | 1,360,238 | 78.322% | 79.022% | 290,510 | 274,460 |
| Bamboo | 66,808 | 76.151% | 76.409% | 14,822 | 14,930 |

For example, 267,999 of 268,256 reference diamond ore blocks matched
with both location and stone type intact. There were 257 misses and
284 unmatched native placements. In contrast, 47,388 reference basalt
positions differed, against 24,609 between Java runs. Matching the
controlled tree or ore algorithm alone cannot guarantee the same final
locations under different decoration orders.

Ore includes all 18 observed identifiers ending in `_ore`. The diamond
row is a subset and ancient debris is separate. Logs and leaves use
the `_log` and `_leaves` suffixes, including naturally placed logs and
those used in structures. Cave air measures only the `cave_air` state.
It is not a measure of all cave volume. The two Java traversals give
one comparison per seed, so their difference provides context rather
than a statistical bound on the expected variation.

## Independent checks

| Test | Result |
| --- | --- |
| Density interpolation | All 2,752,512 values in 36 columns matched across all dimensions |
| Trees | 204 cases, all 26,113 changed states, shape and random stream position matched |
| Ores | 2,048 cases, all 495,090 changed states and random stream positions matched |
| Other configured features | 96 cases and 24,823 changed states matched |
| Flower selection and reefs | 24,576 flower samples and 256 reef cases with 7,060 changed states matched |
| Villages | 40 layouts and 5,252 pieces across 150 candidate cells, checked by fingerprints including junctions |
| Ancient cities, trial chambers and trail ruins | 158 starts, 35,032 pieces and 69,748 ordered junctions matched across 450 candidate cells |
| Abandoned camps and outposts | 158 starts, 456 pieces and 596 junctions matched across 972 candidate cells |
| Strongholds | All 768 locations and 117,636 rooms matched on six seeds |
| Shipwrecks, ocean ruins and buried treasure | 236, 220 and 54 starts respectively, with 1,708 matching pieces |
| Overworld portals, igloos, huts, desert and jungle temples | 722, 29, 3, 9 and 15 starts respectively, no sampled piece mismatch |
| Ocean monuments and woodland mansions | 72 monuments with 2,325 recorded pieces, 12 mansions with 6,841 pieces |
| Nether ruined portals and End cities | 726 matching portals, 178 cities with 8,746 matching pieces |

The six-seed checks add 0 and -99991. Counts cover candidate placement,
acceptance, planning and specific placement tests. A matching layout does
not guarantee every block survives later decoration, updates or player edits.

[Block entity verification](../tests/bam_contents.py) matched all 1,543 initial
loot positions, tables and seeds, plus occupant counts for 32 bee nests.
A room at (-16, -34, -1326) on the large seed placed a chest which the
next structure carved away. The audit lists the discarded marker and verifies
the final replacement against Java. The live server already required the
surviving block to be a chest.

At shutdown 1,525 Java loot entries remained and five nests had different
occupancy from generation. The 40 End crystals matched, including yaw.
All 177 chest minecart horizontal positions and loot seeds matched. Ninety
also had exactly the same stored height as the recorded generation position.
Of the other 87, 85 settled by 0.4375 blocks and two had other Y offsets.
The server now uses the middle of the rail block at generation and the
vehicle code places the cart on the rail at the first tick. A separate
lifecycle test checks both heights, unloading, reopening and deferred loot.

## First animal groups

The separate [population check](../tests/beichen_population.py) uses
a 21 by 21 chunk square at seed 34. It finds the 33 columns whose first
random draw can start a group. It compares the species and random follow
range bonus with 54 farm animals from the stopped Java world. Only 43
animals had no recorded movement, so exact position and yaw are checked
for those 43.

| Input to the same native population code | Matches from 54 | Extra animals | Exact stationary position and yaw |
| --- | ---: | ---: | ---: |
| Fresh terrain | 47 | 3 | 36 / 43 |
| Original saved Java terrain, empty entity store | 53 | 0 | 43 / 43 |
| Diagnostic copy with one dirt block changed to grass | 54 | 0 | 43 / 43 |

The first two rows measure unmodified inputs. The third is a controlled
experiment. One sheep from the Java save had dirt underneath it at
(-56, 70, 28). Changing that one cell to grass on a disposable copy
restored a sheep at (-56, 71, 28) with the missing traits. None of the
other 53 animals changed. The loaded column differed in exactly one
state, and all four original region files retained their hashes. This
shows why a later save can reject an earlier spawn. It cannot establish
how that dirt block got there.

Five chunks account for all changes between the two native population
runs. A separate terrain probe found identical biome volumes and different
trees and ground cover in each. For example, a fresh sheep position at
(-118, 69, 3) is occupied by an oak log in the saved world. The sample
covers chickens, cows, pigs and sheep. Behavior after spawning and other
species still need independent checks.

## Remaining variation

The original twelve targeted Overworld windows improved from 96.85% to
99.4291% occupied match, from 6 to 186 fully identical chunks out of 588,
and from 1.49 to 0.532 blocks of height error. The [earlier report](worldgen-184.md)
includes official release links and the older method. Use the
[inspector](../tests/beichen_inspect.py) to examine the actual mismatches.

- The original bamboo jungle and giant spruce windows now score 97.3506%
  and 99.7163% respectively. In eight independent seed-34 Java recordings,
  11,333 positions in the jungle agreed across Java but differed in the
  native delivery. Bamboo, leaf clusters and undergrowth account for most
  of these differences. Five new traversals with full generation history
  matched at all 25 ordered views of both forests, Ice Caves, the iceberg
  and Deep Dark. One earlier partial-history jungle recording still differs
  at 18 leaf and plant cells along its western edge. A still older recording
  lacks final snapshots and is unsuitable as a final-state check.
- Basalt deltas were especially sensitive to order. The largest-seed
  example had 60,950 differing states in a 49-chunk view, against 32,261
  between Java runs. That gap remains open.
- Sorting equal distances by X first reduced total Overworld differences
  by 16,872 in the original capture and 11,041 in the repeat. Some forest
  areas regressed, total first-run height error increased, and the Nether
  added 2,581 differences. The server retains the measured center-first
  order with Z then X tie breaks. Processing entire square rings first
  increased differences on both initial test seeds.
- Restoring partially saved structure references can change which overlapping
  mineshaft is applied first. The diagnostic `--stored-references` reproduces
  two observed histories at chunk (88, -104) on seed 34. This is separate
  from normal fresh generation. Legacy upgrades, arbitrary generator data,
  ongoing fluids, entity behavior and all-seed parity remain unproven.

## Reproduce

Run [setup and game data preparation](../README.md#build-and-run) first.
Use a new private output directory for each run. The Java launcher needs
the accepted local EULA and its checked library files. Keep the reference
runs sequential. Each pair of full sweeps can take substantial time and
disk space. Use just the first seed for a shorter pass.

```bash
scripts/build amd64 columns
scripts/check worldgen
d=build/parity-779
mkdir "$d"
exe=build/bam-columns-amd64
tests/compat/check.sh --terrain-scout > "$d/targets.log"
for seed in 34 1 -903298721 481516234200017; do
    for run in first second; do
        python3 -B tests/beichen_survey.py "$d/$run-$seed" --seed "$seed" \
            --record "$d/targets.log" --history
    done
    python3 -B tests/beichen_survey.py "$d/second-$seed" --exe "$exe" \
        --output "$d/native-$seed"
    python3 -B tests/bam_parity.py "$d/pair-$seed.json" --measure \
        "$d/second-$seed" "$d/first-$seed" "$d/native-$seed"
    python3 -B tests/bam_contents.py --exe "$exe" --check \
        --pair "$d/second-$seed" "$d/native-$seed" "$d/contents-$seed.json"
done
python3 -B tests/bam_parity.py "$d/combined.json" --merge "$d"/pair-*.json
groups=()
for seed in 34 1 -903298721 481516234200017; do
    groups+=(--group "$d/second-$seed" "$d/first-$seed" "$d/native-$seed" "$d/pair-$seed.json")
done
python3 -B tests/bam_materials.py "$d/materials.json" "${groups[@]}"
python3 -B tests/beichen_streamed.py --travel --exe "$exe" --output "$d/streamed.json"
JAVA_TOOL_OPTIONS=-Dvillages.details=true tests/compat/check.sh --jigsaws > "$d/layouts.log"
JAVA_TOOL_OPTIONS=-Dvillages.details=true tests/compat/check.sh --landmarks > "$d/landmarks.log"
python3 -B tests/bam_jigsaws.py --exe "$exe" --layouts "$d/layouts.log" \
    --landmarks "$d/landmarks.log" "$d/plans.json"
```

## Check both architectures

The [packet check](../tests/beichen_architecture.py) runs the two native
samplers independently, compares complete packets and records stream
hashes. The 49-chunk mode gives each view a new process. This keeps the
request order and cache lifetime consistent with the desktop sweep.
Only the target coordinates, seeds, game data and native code go to
the TV box. The comparison leaves the playtest world alone. For a shorter
sample, choose radius 0 to test each center.

```bash
scripts/build arm64 columns
for seed in 34 1 -903298721 481516234200017; do
    python3 -B tests/beichen_architecture.py "$BOX" "$d/arm-$seed.json" \
        --local build/bam-columns-amd64 --arm build/bam-columns-arm64 \
        --radius 3 --survey "$d/native-$seed"
done
```

## Explore differences

The seed-34 inspector uses a separate set of 14 targeted sites. With
the existing eight local reference recordings, create another offline
HTML report with the following command. Use a new output filename.

```bash
python3 -B tests/beichen_inspect.py --exe build/bam-columns-amd64 \
    --runs 8 "$d/inspect.html"
```

For a fresh checkout, first record the baseline with
`python3 -B tests/beichen_worldgen_audit.py --reference --output "$d/audit.json"`.
Then run `python3 -B tests/beichen_worldgen_orders.py --record NAME`
once per independent control. Use `same`, `back` and `repeat-1`
through `repeat-5`. These commands use fixed recording names under
`build/beichen/`. Keep existing recordings if present. Choose
`--runs 3` to use just the baseline, same order and reverse order.

Existing local reports are under `build/beichen/gen779/trials/307/`.
The files `combined.json`, `materials.json`, `block-entities.json`, `jigsaws.json`,
`eight.json`, `schedule.json`, `streamed.json` and `inspect.html` are
private diagnostics. The inspector includes eight Java controls. These
files and the game data are unnecessary for running the server binary.
