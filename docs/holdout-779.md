# Blood & Metal against five Java repeats per seed

The [follow-up scheduling comparison](scheduler-779.md) checks the four sites
on B and C. The [seed A comparison](seed-a-779.md) covers the remaining
two sites. The figures below remain the original baseline.

On December 29, 2026, BAM exceeded the observed Java mismatch range at **6 of
24 fresh sites**. All six were in the Overworld. At each one, even BAM's closest
match to Java differed more than the two most dissimilar Java runs. The other
18 ranges overlapped, including three sites where all six worlds matched exactly.
Every biome volume matched in every comparison.

| Sample | Chunks | Java vs Java mismatch | BAM vs Java mismatch | Java exact chunks | BAM exact chunks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Overworld | 5,264 | 1.0486% | 1.1883% | 39.08% | 27.85% |
| Nether | 1,316 | 2.4886% | 3.0278% | 46.84% | 42.01% |
| End | 1,316 | 0.0012% | 0.0006% | 99.94% | 99.97% |
| All | 7,896 | 1.2483% | 1.4466% | 50.51% | 42.23% |

Overall, the gap was **0.1983 percentage points**. Omitting one seed at a time
left a gap of 0.1733 to 0.2299 points. Mean absolute surface height differences
were 0.709 blocks between Java runs and 0.780 between BAM and Java.
The sample deliberately includes dense vegetation and basalt deltas. These
rates describe the selected windows and will depend on the mix of biomes.

| Seed | World seed | Java mismatch | BAM mismatch | Sites above range |
| --- | ---: | ---: | ---: | ---: |
| A | `250748728133048522` | 0.7960% | 0.9661% | 2/6 |
| B | `-121397808138497950` | 2.2633% | 2.5087% | 2/6 |
| C | `500284125708159366` | 1.4609% | 1.7432% | 2/6 |
| D | `-342770968181141871` | 0.5602% | 0.6680% | 0/6 |

## Sites above the observed Java range

Ranges are mismatch percentages. Coordinates identify the central chunk in X, Z order.
The last column counts positions where all five Java runs agreed and BAM differed.

| Seed | Target | Center | Java vs Java | BAM vs Java | BAM differences |
| --- | --- | --- | ---: | ---: | ---: |
| C | Jagged peaks | -72, 216 | 0.3620 to 0.5159 | 0.5950 to 0.7148 | 27,131 |
| A | Jagged peaks | -80, -24 | 0.1684 to 0.3455 | 0.3982 to 0.4625 | 28,392 |
| B | Old-growth pine taiga | -16, 128 | 0.3636 to 0.5326 | 0.5533 to 0.6994 | 15,895 |
| B | Bamboo jungle | -200, -200 | 1.5144 to 1.7415 | 1.7583 to 1.9931 | 51,591 |
| C | Fixed location | 193, -317 | 0.0358 to 0.0677 | 0.0807 to 0.1066 | 3,519 |
| A | Fixed location | 193, -317 | 0.0239 to 0.0330 | 0.0376 to 0.0511 | 2,305 |

## What to investigate

1. **Sculk in the jagged peaks windows.** The two widest separations came
   from seeds C and A. At (-1105, -52, 3472) in C, every Java run sent sculk
   and BAM sent deepslate. Against four agreeing Java references, differences
   involving a block name containing `sculk` averaged 21,708.6 for BAM versus
   5,706.2 for held-out Java. That accounts for about 79% of the excess at C's
   peaks. Trace the order of underground decoration in this window first.
2. **Basalt and blackstone in the Nether.** Every basalt-delta site had
   overlapping ranges. Yet the four sites together contributed 163,626 of
   the 375,800 extra disagreements against the matched four-run references
   (43.5%). Nearly all this net difference involved basalt or blackstone.
   Seed C had the largest mean gap here, 4.471% versus 3.386%. Repeating BAM
   would help separate persistent differences from an unusual run.
3. **Vegetation and underground features.** Seed B's bamboo jungle showed
   changes in jungle leaves, vines and bamboo. Its pine taiga included
   cave vines and moss. The fixed locations had smaller but distinct signals.
   Seed A's differences included stone variants, while C's included kelp and
   seagrass. The most frequent changes are in the [site results](holdout-779.csv).

The block groups above describe what changed. They do not identify which
generator or scheduling decision caused the difference. In particular, seed B's
fixed mangrove swamp had the highest mean BAM mismatch (6.364%), but Java
itself spanned 5.284% to 6.344% and BAM spanned 6.058% to 6.652%.

## Why a lower rate can happen

At the End highlands on seed C, four Java runs and BAM matched exactly.
Java run 4 differed at 143 positions in two chunks, all involving chorus
plants or flowers. That affected four of the ten Java pairs but just one
of the five BAM pairs. BAM's mean error there was therefore half the Java
repeat error. The average reflects how often each observed outcome appeared.

## Matched controls

BAM's mean error was higher at all 20 Overworld and Nether sites. At 11 of
those sites its mean even exceeded the highest Java error. Only six met the
stricter rule requiring every BAM comparison to exceed every Java comparison.

Across the five choices of held-out Java run, the average number of disagreements
against the four remaining references was 890,441 for BAM and 514,641 for Java,
or 112.8 and 65.2 per sampled chunk. BAM had more disagreements in every fold
and on every seed. Separately, at **752,804 positions in 3,332 chunks**, all
five Java runs agreed and BAM differed. Treat those coordinates as diagnostic
leads. Some of them could still be ordinary Java variation.

## Follow-up on seeds B and C

Two **additional** Java runs recorded each decorating chunk, its block
writes and the column at generation completion. These diagnostic runs
remain separate from the five stock repeats. A desktop BAM probe rebuilt
the same area using the recorded order. It received no Java block states
or random values. Reapplying the captured writes independently reproduced
all 2,632 Java columns, so the recordings cover the measured changes.

The four neighborhoods per seed included 3,310 decorating chunks in total.
There were 38 earlier neighbors beyond the immediately required areas.
All 298,287,104 pre-decoration states matched Java in both native builds.
For the 237,174,784 finished states inside the eight windows, the measured
differences were as follows.

| Window | Before | After |
| --- | ---: | ---: |
| B, old-growth pine taiga | 130 | 0 |
| C, bamboo jungle | 6 | 0 |
| C, old-growth pine taiga | 5 | 5 |
| Other five windows combined | 0 | 0 |
| All eight | 141 | 5 |

A planted azalea at (-198, -14, 2067) supported a mineshaft walkway but
should have failed the solid-render test for placing a rail. Drawing a
random number there shifted subsequent mineshaft and plant placement.
In the jungle, a bush replaced persistent leaves placed by a ruined
portal. Protecting persistent foliage keeps the original species and
allows nearby trunks to update leaf distance. The tests also cover
overlapping trunks, blocked vines, source water and flowing liquids
under sculk, basalt columns, and fortress blocks protected from lava pools.

Only chunk (-64, 136) still differed. Four stone blocks became dripstone
blocks and one air block became pointed dripstone on BAM. Of 134,687
named Java feature calls in the visible chunks, 1,696 had no matching
native step and none of those wrote any blocks. Of the remaining 132,991
calls, only the dripstone cluster and pointed dripstone calls in this
chunk had different random draw counts.

The sculk at (-1105, -52, 3472) was part of an interaction between a
neighboring patch and an ancient city. Chunk (-70, 217) placed a vein
just above the location. A later structure pass from (-69, 216) converted
the deepslate beneath it. Both jagged peaks and both basalt-delta
windows matched exactly when ordered. That also happened on the previous
build. This points to scheduling as a major source of discrepancies
when BAM chooses its own order.

The [replay tool](../tests/bam_holdout_replay.py) runs the original route
on the local reference server and checks four view-8 windows per seed.
The diagnostic order is only used by the test. The game server runs its
own scheduler. Keep the raw recordings local.

```sh
set -eu
out=$(mktemp -d build/ordered.XXXXXXXX)
for seed in -121397808138497950 500284125708159366
do
    python3 -B tests/bam_holdout_replay.py "$out/$seed" "$seed" --record
    python3 -B tests/bam_holdout_replay.py "$out/$seed" "$seed" --score "$out/$seed.json"
done
```

### TV box without order replay

The staged ARM64 server `b3ead85df8ab` ran both entire routes independently
at view 8 and simulation 3 with four workers. We compared 3,948 chunks to
the original ARM64 run and to the ten frozen stock Java worlds for B and C.
Both new sessions shut down cleanly with no failed region saves.

On B, only two taiga chunks changed. Every one of the 130 changed positions
went from disagreeing with all five Java worlds to matching all five. Twelve
were air variant changes, leaving 118 improvements to the occupied-position
metric. On C, no sampled block states changed. For instance, at
(-388, 66, -1855) both independent ARM runs already had jungle leaves.
The five Java repeats there included three unchanged jungle leaves, one
jungle leaf with a shorter distance and one oak leaf.

Across these two seeds, mismatches moved from 2.13967% to 2.13955%,
compared with 1.87648% between Java runs. All 3,948 biome volumes still
matched. The same four of twelve sites exceeded the strict threshold.
These targeted corrections have a much smaller effect than changing
decoration order. A single candidate run per seed cannot establish how
often each outcome occurs.

To rescore a new installed build, use a separate output directory and set
`baseline` to the original complete capture directory and `binary` to the matching
local executable. The candidate must
use the same settings as the original ARM server. The comparison verifies
the plan and bundle digests before reading the five original Java views.

```sh
set -eu
candidate=$(mktemp -d build/candidate.XXXXXXXX)
for seed in -121397808138497950 500284125708159366
do
    python3 -B tests/bam_holdout.py "$candidate" "$seed" --host "$BOX" --new-build --exe "$binary"
    python3 -B tests/bam_holdout_score.py "$baseline" --candidate "$candidate" --seed="$seed"
done
```

## How to read the comparison

The [plan](../tests/bam_holdout.json) fixes the four new seeds, all 24 chunk centers,
route, build and separation rule. None of these sites trained the decoration
scheduler. We kept every site, including exact ties. The first target is
chunk (193, -317) regardless of biome. The other five use climate survey
targets. A 329-chunk window can contain several biomes and features. A target
label identifies a neighborhood, and a disagreement there may be underground.

Each seed had five fresh, unmodified 26.4.1 Java servers on desktop loopback
with four visible processors and a 1.5 GiB heap limit. The ARM64 TV box ran one
fresh BAM world per seed in a separate SSH-tunneled instance with four workers,
eight terrain lanes and shared terrain. We verified the installed executable
against the frozen SHA-256 in the plan. All six servers per seed used Creative,
Peaceful, view 8 and simulation 3. An automated client visited the same six
disjoint windows in the same order at Y=210. We excluded the initial login view
and recorded the full chunk packets received at each destination.

Each comparison covers the same coordinates at full world height. There are
7,896 distinct sampled chunks, 47,376 received across the 24 worlds. Per site
we calculated ten Java pairs and five BAM against Java pairs. The error rate
is the fraction of differing block states, including properties, among positions
occupied on either side. Fluids count. Air versus another air variant only counts
in the exact chunk test. The surface metric is mean absolute difference of the
world surface heightmap, so it includes tree crowns and can hide changes under
the Nether roof. Biome comparisons use the names from each server's registry.

A site clears the strict threshold when **the lowest BAM mismatch rate exceeds
the highest Java pair rate**. Ties count as overlap. Per-site means give every
pair equal weight. Pooled rates divide summed mismatches by summed occupied
positions across the corresponding pairs. Sites and pairs share worlds. Five
repeats give an observed range, with no confidence level attached. We sampled
one BAM run per seed, so we cannot estimate BAM's own run-to-run variability.

For a second check, set aside one Java run and look only at coordinates where
the remaining four agree. Count disagreements with that consensus separately
for BAM and the held-out Java run, ignoring air-to-air changes. Average the
counts over all five choices of held-out run. This gives both sides the same
references. The separate five-run unanimity count can include outcomes that
would occur in a sixth Java run.

This measures the first visible world state. It does not isolate raw terrain
density, structure layouts, scheduling, fluid ticks, lighting or later gameplay.
The earlier [scheduler survey](decoration-order.md) used smaller areas and
different seeds. Differences between the two studies cannot measure a build
regression.

## Reproduce

See the [build and data instructions](../README.md#build-and-run) for the
private runtime, accepted EULA and ARM64 installation. Set `BOX` to the
SSH destination holding the matching executable. A different binary requires
its own plan and a separate experiment. Use an empty directory and leave
Python assertions enabled. Run one reference server at a time.

```sh
set -eu
umask 077
out=$(mktemp -d build/holdout-repeat.XXXXXXXX)
for seed in 250748728133048522 -121397808138497950 500284125708159366 -342770968181141871
do
    python3 -B tests/bam_holdout.py "$out" "$seed" --host "$BOX"
    for n in 1 2 3 4 5
    do
        python3 -B tests/bam_holdout.py "$out" "$seed" --java "$n"
    done
    nice -n 18 python3 -B tests/bam_holdout_score.py "$out" --seed="$seed"
done
python3 -B tests/bam_holdout_score.py "$out" --merge "$out/sites.csv" --pairs "$out/pairs.csv"
python3 -B tests/test_bam_holdout.py
```

The [site results](holdout-779.csv) include the most frequent block-name
transition among unanimous differences. The example coordinate comes from the
most affected chunk and can show a different transition. Equal block names can
indicate a property difference. The [pair counts](holdout-pairs.csv) reproduce
the rates without publishing packet captures. Import seed columns as text to
preserve all digits.

To reproduce the two block-group diagnostics from the local per-seed results,
sum the signed differences of the four-reference counts. Each transition
counts once even if both block names match the filter.

```sh
python3 -B - "$out" <<'PY'
import json
import sys
from pathlib import Path
def difference(site, include):
    changes = site['four_reference_pairs']
    def count(role):
        return sum(n for a,b,n in changes[role] if include(a) or include(b))
    return count('arm') - count('java')

plan = json.loads(Path('tests/bam_holdout.json').read_text())
sites = [json.loads((Path(sys.argv[1]) / (s + '.json')).read_text())['sites']
         for s in plan['seeds']]
print('C peaks, sculk', difference(sites[2]['jagged_peaks'], lambda x: 'sculk' in x))
print('Deltas, basalt or blackstone', sum(
    difference(s['basalt_deltas'], {'basalt', 'blackstone'}.__contains__) for s in sites))
PY
```
