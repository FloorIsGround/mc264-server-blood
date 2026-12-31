# Scheduling decoration after a long jump

The [seed A follow-up](seed-a-779.md) measures the next build on the
remaining two outliers and checks all 16 Overworld windows on the desktop.

The December 29 ARM64 candidate `219ecae18289` brought all four targeted
sites inside the [observed Java range](holdout-779.md#how-to-read-the-comparison)
at least once. The previous build `b3ead85df8ab` was outside at all four.
**Five of 20 individual comparisons landed inside.** Every target improved
on average, but all four means still exceeded the highest Java pair rate
at the corresponding site.

## Independent server results

The two builds each visited the same six destinations on seeds B
(`-121397808138497950`) and C (`500284125708159366`) on the four-core TV box.
Both used fresh worlds, view 8, simulation 3, Creative and Peaceful.
Each destination contains 329 full-height chunks. The controls are five
fresh Java 26.4.1 worlds per seed. Each percentage is the fraction of
differing block states among positions occupied on either side.
Lower values mean closer agreement.

| Location | Java range | Previous BAM minimum | New BAM range | New BAM mean | Within range |
| --- | ---: | ---: | ---: | ---: | ---: |
| B, bamboo jungle | 1.5144% to 1.7415% | 1.7583% | 1.6882% to 1.9299% | 1.8431% | 1/5 |
| B, old-growth pine taiga | 0.3636% to 0.5326% | 0.5522% | 0.5049% to 0.7109% | 0.5962% | 1/5 |
| C, fixed ocean site | 0.0358% to 0.0677% | 0.0807% | 0.0631% to 0.0814% | 0.0701% | 2/5 |
| C, jagged peaks | 0.3620% to 0.5159% | 0.5950% | 0.5009% to 0.7474% | 0.6375% | 1/5 |

The [12-site results](scheduler-779.csv) include all control windows.
A site's range counts as separated only when its smallest BAM error exceeds
all ten Java pair errors. Each interval is an observed minimum and maximum.
The observations share worlds, so the intervals are not confidence limits.

- Across all 3,948 chunks, the pooled BAM mismatch rate went from 2.13955%
  to 2.13341%. Java repeats measured 1.87648%. The number of positions
  where all five Java runs agreed and BAM differed fell by 4,329.
- Exactly matching chunks rose from 1,481.2 to 1,499.8 per Java comparison.
  All 3,948 biome volumes matched. Mean mismatch improved at five sites,
  was unchanged at four and increased at three. The largest increase was
  the bamboo jungle on C, from 3.4171% to 3.4691%.
- The two full teleport sessions averaged 19.99952 and 19.98327 TPS.
  Respectively 23 of 1,361 and 22 of 1,201 ticks took more than 50 ms.
  Both sessions saved cleanly. These include rapid full-view changes and
  dimension travel.

## Continuous flight on the TV box

An automated client flew a continuous route on seed 34, with 30 seconds
per speed, through new terrain. The server used four workers, eight
outstanding terrain jobs, shared terrain, background saves, batched lighting
and paced ticks. The private instance ran alongside the playtest listener.
The client waited for the view to fill before moving to the next speed.
TPS uses the server's tick timestamps between the first and last clock
updates during each leg. Cores used is the process CPU time divided by wall
time. A nearby miss means at least one of the closest nine chunks was absent.

| Scheduler | Blocks/s | TPS | p95 ms | Over 50 ms | Mean view coverage | Nearby misses | Cores used |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Previous | 22 | 20.000 | 28.97 | 4/580 | 95.93% | 0/600 | 2.59 |
| Previous | 36 | 20.000 | 36.71 | 5/580 | 79.59% | 0/600 | 3.40 |
| Previous | 50 | 20.011 | 34.56 | 4/560 | 38.43% | 50/600 | 3.36 |
| Square rings | 22 | 20.000 | 29.71 | 0/580 | 96.23% | 0/600 | 2.59 |
| Square rings | 36 | 20.000 | 36.02 | 1/580 | 79.79% | 0/600 | 3.41 |
| Square rings | 50 | 20.000 | 33.41 | 0/580 | 38.09% | 66/600 | 3.33 |

The new build averaged 19.99998 TPS for the complete run. Three of
2,192 ticks took longer than 50 ms, with a peak of 63.42 ms. The previous
run averaged 19.99997 TPS with 16 slow ticks out of 2,185. One run per
build cannot isolate the cause of that timing difference. The candidate
peaked at 353.6 MiB RSS and 71.3 °C. Device-wide core utilization averaged
81.9%, 80.0%, 80.3% and 80.4%. The home marker survived unloading and
reloading. There were no save failures or missing chunks underfoot.

**36 blocks/s** was the highest tested speed with uninterrupted coverage
of the nearest nine in this run. At 50 blocks/s the server clock held, but
the client had only 38.09% of the requested window on average. It needed
another 5.51 seconds to fill the window after stopping.

## Stock frequency check

The box rebooted unexpectedly during an additional seed A run after the
completed scheduler and flight comparisons. The previous boot log showed
boost enabled up to 2.1 GHz. It ended abruptly without a shutdown entry,
a recorded kernel panic, a thermal shutdown or an out-of-memory kill.
The last sample received before the interruption was 70.2 °C with
1,107,572 KiB available. The Wi-Fi driver needed a reload on the next
boot. That explains part of the delay in reaching the box again. The
reset cause is unknown.

After restoring the previous playtest, we kept the same governor and
temporarily capped the shared four-core policy at 1.8 GHz. The frequency
counters accrued no additional time at any of the three turbo steps
during the repeat. The on-disk boost setting remained 2.1 GHz.
We repeated the isolated candidate flight on the same route.

| Cap | Blocks/s | Server TPS | Mean view coverage | Nearby misses | Underfoot misses | Mean cores |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.8 GHz | 22 | 20.000 | 92.96% | 0/600 | 0/600 | 2.95 |
| 1.8 GHz | 36 | 20.000 | 68.67% | 0/600 | 0/600 | 3.51 |
| 1.8 GHz | 50 | 20.013 | 30.14% | 264/600 | 62/600 | 3.24 |

The full run averaged 19.99998 TPS and peaked at 64.2 °C. Nine of
2,259 ticks exceeded 50 ms. The clock can temporarily catch up between
two timing packets. At 50 blocks/s, performance was limited by chunk
delivery. The nearest nine stayed present throughout both slower legs.
The runs had different starting temperatures and were separated by a
reboot. They cannot isolate an overclock, power or board fault.

The stock retry of seed A then completed all six stops and saved cleanly.
The kernel counters attributed 91.2% of frequency residency to 1.8 GHz in
the flight session and 89.2% during the seed A retry. Neither session
registered any time above that step. The seed A route peaked at 65.8 °C,
averaging 19.966 TPS with a worst tick of 177 ms. One completed retry is
insufficient to establish long-term stability or identify the reboot cause.

## Other seeds

Two other seeds were kept out of policy selection. The new desktop
sampler reproduced all five measured ARM64 mismatch rates at each
of the four target sites and each Overworld location in the seed A retry.
On seed A, the fixed location and jagged peaks remained outside the
observed range. At the fixed location, the smallest BAM mismatch was
0.03912% compared with a Java maximum of 0.03302%. In the peaks the
corresponding values were 0.37861% and 0.34553%. The other two windows
overlapped. This is why four improvements on B and C do not clear the
entire original study.

We checked seed D's four Overworld windows on the desktop only. All
four still overlapped the Java ranges. No further boosted stress test
was attempted after the reboot.

## How the scheduler changed

A complete chunk needs the nine decoration passes centered in its 3 by 3
neighborhood. BAM assigns their order on admission, so the four workers can
finish in any order. A player still receives the center first, and the server
still waits for the client's batch acknowledgments.

The [planner](../engine/pkg/xb_worldgen/decoration_wave.blood) keeps the
original opening requests. For a distant move that expands the player's
ticket table, the remaining requests advance by square rings around the
viewer. Inside each ring the score combines squared distance to the viewer
and squared distance to the nearest of the four opening requests. Beyond
ring three, the starting point on each edge moves toward the negative end
of that edge. This models the tendency of Java's decoration strips to
advance along positive X or Z. Equal scores break by Z then X.

The [Overworld queue](../engine/pkg/xb_server/stage9_bridge.blood) still
stores requests in radial delivery order. A ring can span 136 entries
of that queue at view 8. A single stationary viewer after a distant move
can therefore look ahead up to 192 entries, allowing for jobs already in
flight. This only changes which job goes next. It does not increase the
worker count, the number of outstanding jobs or the send budget. Flight
prediction and competing viewers keep their prior scan limits.

A separate Java recording on seed `-7428164053` covered 12 distant jumps
at view 8 and simulation 3. Predicted agreement on the relative order of
overlapping decorators rose from 92.22% to 94.50% there. A square ring
alone improved this metric but left the four targeted block mismatch
rates unchanged. Changing the order within each ring mattered.

We used the four target sites to evaluate variants, so the result measures
these locations. The scheduler uses the viewer's position and relative
distances. It never
reads a reference recording, a list of target coordinates or the world seed. The standalone
flights test the cost of playing on this build. Continuous movement uses
the existing flight predictor, while the six-destination routes also
exercise the new admission order.

A desktop replay also compared single-worker and four-worker packet output
for 196 columns using the same admissions. All packets matched. This tests
worker independence separately from agreement with Java.

## Verify a new release

Use [the private runtime and ARM64 setup](../README.md#build-and-run).
The frozen study directory must contain the original five Java worlds'
packet captures and the original ARM comparison per seed. The following
commands use two separately staged binaries and fresh output directories.
Set `BOX` to the SSH destination, `frozen` to the study directory, and
`old` and `new` to local copies of the two ARM64 executables. Each flight
uses its own disposable world and verifies a block after unloading it.

```sh
set -eu
umask 077
out=$(mktemp -d build/wave-test.XXXXXXXX)
for version in before after
do
    binary=$old
    if [ "$version" = after ]; then binary=$new; fi
    for seed in -121397808138497950 500284125708159366
    do
        python3 -B tests/bam_holdout.py "$out/$version" "$seed" \
            --host "$BOX" --new-build --exe "$binary"
        nice -n 18 python3 -B tests/bam_holdout_score.py "$frozen" \
            --candidate "$out/$version" --seed="$seed"
    done
    python3 -B tests/beichen_view.py "$BOX" 8 "$out/$version-flight.json" \
        22 36 50 --seconds 30 --trace --smooth-unload --exe "$binary"
done
python3 -B tests/bam_schedule_report.py "$out/before" "$out/after" \
    "$out/sites.csv" -121397808138497950 500284125708159366
python3 -B tests/test_bam_holdout.py
```
