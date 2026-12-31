# Seed A and movement sounds in 26.4.1

## Why the order matters

The [original survey](holdout-779.md) found six locations where even
BAM's closest match was further from Java than any pair of Java runs.
[The first scheduler change](scheduler-779.md) addressed four of them.
We used the two remaining windows on seed `250748728133048522` to
choose this change. These locations are now regression cases. Testing
unseen seeds is still necessary to measure how well this generalizes.

A separate instrumented Java run recorded the order and writes of nearby
decorators along the same six-stop route. Replaying the order in BAM gave
zero pre-decoration block differences in both areas. The final 329
columns matched exactly at the fixed site. The peaks had one extra leaf
litter block at (-1342, 95, -450). The features that ran in both engines
took the same number of random draws. Entries missing from the BAM trace
had no Java writes. This isolates order as a major cause of differences.
The ordinary server never reads Java traces.

The [BAM planner](../engine/pkg/xb_worldgen/decoration_wave.blood) still
starts at the player, selects three adjacent tickets and expands square
rings after a distant move. Each request opens up to nine decoration
passes in increasing X then Z. The positive side arrives last in that
traversal. Three aligned opening tickets now advance the next strip on
that side. From ring seven, two or more tickets pointing that way can
open the same edge from both ends. A stable tie break fixes admission
order before parallel execution. Seed, biome and target coordinates
are absent from these rules. Local deliveries and flight prediction
keep their earlier priorities.

## Independent runs on the TV box

The previous build `219ecae18289` and candidate `1c4a647ab60c`
visited all six sites with view 8, simulation 3 and four workers.
Both used fresh saves at the stock 1.8 GHz cap. Each site covers 329
full-height chunks. The percentages below count full-state disagreements
among positions occupied in either world. The reference interval uses
all ten pairs of five unmodified Java 26.4.1 runs per location.

| Center chunk | Java interval | Old BAM mean | New BAM mean | New BAM interval | Inside |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixed (193, -317) | 0.02390% to 0.03302% | 0.04110% | 0.03320% | 0.03123% to 0.03632% | 3/5 |
| Peaks (-80, -24) | 0.16842% to 0.34553% | 0.43637% | 0.37140% | 0.32060% to 0.41776% | 1/5 |

Previously both sites were above every Java pair. Now both ranges
overlap, though both BAM means still exceed the largest Java pair.
Positions where Java agreed unanimously and BAM differed fell from
1,941 to 1,066 at the fixed site and from 25,522 to 16,577 in the peaks.

Across [all six stops](seed-a-779.csv), the pooled mismatch fell from
0.95536% to 0.93852%. Java repeats measured 0.79597%. Individual
comparisons inside their respective reference intervals rose from
14 to 18 out of 30. The other four stops kept their previous mismatch
rates. All 1,974 biome volumes matched. The four Overworld sites on
both ARM64 builds reproduced the corresponding desktop mismatch rates
in every pairing.

## Timing at 1.8 GHz

The teleport route averaged 19.962 TPS, previously 19.966. Eight of
1,501 ticks exceeded 50 ms and the worst took 192.65 ms. The candidate
used eight outstanding terrain jobs and four workers. The regular
playtest stayed online, with a connection observed during the route.
Both isolated runs completed without failed saves.

A separate flight through new terrain on seed 34 used 30 seconds
per speed. Server TPS uses tick timestamps during each leg. Coverage
measures the share of the full view already received. A nearby miss
means any of the nine closest chunks was missing.

| Blocks/s | TPS | p95 tick work | Over 50 ms | Mean coverage | Nearby misses | Mean cores |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 22 | 20.001 | 32.12 ms | 6/580 | 95.19% | 0/600 | 2.95 |
| 36 | 20.000 | 32.14 ms | 3/580 | 68.31% | 0/600 | 3.42 |

The full flight session peaked at 63.9 °C and 344.48 MiB resident.
The faster leg needed 5.86 seconds to fill the view after stopping.
The reload check recovered the marker placed at the start. The kernel
reported no time above 1.8 GHz during the probes.

## Desktop checks

The four-worker AMD64 sampler compared all 16 Overworld windows with
the same five Java controls each. All 16 ranges overlapped, previously
14. Individual comparisons inside the observed interval rose from 43
to 48 out of 80. Five site means improved, ten were unchanged and one
rose slightly (C's old-growth pine taiga, 1.11061% to 1.11145%). This
is a separate check from the ARM64 capture.

On 12 other recorded jumps on seed `-7428164053`, relative ordering
agreement for overlapping decorators went from 94.497% to 94.440%.
Better block agreement at the two target sites does not imply a
uniform improvement in ordering.

## Footsteps

The original player path emitted a sound for nearly every grounded
position packet and sent it to the walker, whose client already plays
the local step. Mob steps were synchronized to age and checked velocity
even when a wall prevented motion. BAM now accumulates distance per
actor. A mob uses its actual displacement after collision resolution.
Slimes and magma cubes use a single takeoff event. Explicit dimensions
keep steps local to the source world.

The [two-client check](../tests/bam_footsteps.py) records stone step
packets in a disposable world, including their sound category and
fixed-point positions. The listener stands beside the 19-block
round trip. Both clients stay connected through every phase.

| Phase | Old BAM walker / listener | New BAM walker / listener | Java walker / listener |
| --- | ---: | ---: | ---: |
| Out, 50 moves | 50 / 50 | 0 / 5 | 0 / 5 |
| Return, 38 moves | 38 / 38 | 0 / 6 | 0 / 6 |
| Idle | 0 / 0 | 0 / 0 | 0 / 0 |
| Crouching | 40 / 40 | 0 / 0 | 0 / 0 |
| Creative flight flag with ground bit set | 15 / 15 | 0 / 0 | 0 / 0 |

The ARM64 candidate matched all 11 Java step positions and used
the player sound category. The test validates packets. It does not
measure how a particular client or audio device mixes sound. Separate
Blood tests cover a walking zombie, a second zombie pushing against a
wall and a slime taking off. The generic support-block sound mapping
is still approximate for some materials and mob species.

## Reproduction

Use the prepared private runtime and approved reference environment.
Set `BOX` to the test host, `binary` to its staged ARM64 binary on the
workstation and `sampler` to the matching AMD64 column executable. The
Java runs below use loopback and disposable worlds. The ARM64 probes
use a private listener, synthetic profiles and a separate save.

```sh
set -eu
umask 077
out=$(mktemp -d build/seed-a-check.XXXXXXXX)
seed=250748728133048522
python3 -B tests/bam_holdout_replay.py "$out/trace" "$seed" --record \
    --site untargeted --site jagged_peaks
python3 -B tests/bam_holdout_replay.py "$out/trace" "$seed" \
    --score "$out/ordered.json" --exe "$sampler"
python3 -B tests/bam_footsteps.py "$out/java.json" --reference
python3 -B tests/bam_footsteps.py "$out/arm.json" --host "$BOX" \
    --exe "$binary" --against "$out/java.json"
python3 -B tests/test_bam_holdout.py
```

For the six-stop server comparison, follow the [two-build procedure](scheduler-779.md#verify-a-new-release)
using the single seed above for both versions and the CSV report.
Use speeds 22 and 36 for the flight check.
