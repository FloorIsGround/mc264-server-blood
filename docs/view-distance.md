# View distance on the four-core ARM64 TV box

**The TV box uses view 8 and simulation 3.** See the [current view-8 flights](preview.md) and the [earlier instrumented runs](#instrumented-follow-up). For all 14 settings use the baseline and [full measurements](view-distance.csv). The highest baseline view averaging 20.00 TPS was 11, with 36 slow ticks. Only 4 met every work deadline. None of the short flights prove an unlimited sustainable speed.

The hard limit in this version of the Blood server is 16. The old management script stopped at eight. The updated launcher accepts 3 through 16. The server and [stock Java check](../tests/beichen_java_views.py) agreed on the complete coordinates of the view at every tested radius, including 1,057 chunks at 16. The configured radius is a cap. Clients can ask for less.

## What counts as keeping up

- **Server TPS** uses the server's monotonic time between tick starts from ready through login, motion, waiting for the horizon, the final teleport home and verifying the saved marker. It excludes cold startup. A displayed 20.00 means rounding to two decimals. The count of ticks doing more than 50 ms of work and worst work time show stalls hidden by that average. A long tick-start interval can also include network polling.
- **Nearby** requires all nine chunks centered on the player's requested position at every sample, including the chunk underfoot. The flight test also checks the centers announced by the server. It checks for duplicate packets, unexpected sends, phantom unloads, corrections and incomplete final views.
- **Coverage** is the share of the desired Java window already delivered immediately before each position packet. Old chunks outside it give no credit. The fifth percentile shows the percentage present in at least 95% of samples. A newly crossed row is due immediately, so this is stricter than waiting for a later center acknowledgment. Catch-up includes a process sample and the network round trip just after movement stops.
- **Flight TPS** in the [CSV](view-distance.csv) uses the in-game clock packets seen during each leg. It can read slightly above or below 20 because it includes packet transit and spans about eleven seconds. Treat it as an estimate. The instrumented follow-up also matches world ages to timestamps recorded on the box itself.

## Controlled route

One fresh seed-34 world per distance, one stock-protocol guest over a private SSH tunnel. Creative, Peaceful, simulation three and compression threshold 512. Four Blood scheduler threads, four chunk workers, eight terrain tasks, shared generation, worker daylight, staged region writes, grouped light updates and paced ticks. The live listener was stopped during the tests. This is a single-player server workload. It excludes client rendering and multiplayer costs.

From the origin, fly at Y180 west for six seconds and southwest for six more at each speed, in order, without doubling back. Send 20 moves per second. Wait until the exact window arrives between legs, then continue into new terrain. Speeds were 12, 22, 36, 50, 60 and 70 blocks/s. That gives 1,440 samples and 3,000 blocks traveled per distance. The route is identical across distances. Each speed encounters different terrain, so the fastest passing **tested** speed is an observed bound for this route. The earlier [triangular route](preview.md#earlier-arm64-release-456397fbd0d7) crossed different terrain and revisited some already generated columns.

## Baseline

ARM64 release `456397fbd0d7`. All successful runs checked a newly delivered home column after it had been unloaded, a saved waxed marker, clean shutdown, level data, zero failed region saves and no remaining staged files. The pilot at 16 used an unwaxed bulb and failed its return assertion. Its exact returned state was not recorded. Oxidation is possible but unproven. The pilot is excluded from the comparison.

Allocator behavior matters on this device. The first attempt at 14 hit an arena allocation trap caching a wire frame. Virtual size at readiness was 1,245,432 KiB against the 1,250,000 KiB cap with only 305,704 KiB resident. Limiting glibc to eight arenas brought startup virtual size to 855,456 KiB and peak virtual size to 916,880 KiB on the successful repeat, with the original cap. Distances 4, 6, 8, 10, 12 and 16 used the original allocator defaults. The other runs used the eight-arena limit. This and thermal variation can affect close comparisons.

An earlier distance-13 run ended in an unexpected host reboot after more than half an hour of back-to-back tests. The primary had already saved and stopped, and the interrupted world was disposable. The previous boot's available logs did not identify a cause. The retry and remaining runs used cooldowns plus an independent two-second temperature and memory monitor. The two completed baseline runs with this monitor peaked at 78.6 °C (13) and 77.2 °C (15). The monitor stops the isolated test at 80 °C or under 512 MiB available. Successful repeats do not establish long-term stability.

The final two speed columns give the fastest tested speed without any nearby miss and the fastest also averaging at least 90% of the requested view. Speeds are in blocks/s. The 90% criterion is a practical comparison chosen for this review. The last column is time in seconds to complete delivery after stopping at 50 blocks/s.

| View | Chunks | Run TPS | Slow / ticks | Worst ms | Peak MiB | Nearby | Mean ≥90% | Catch-up s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 81 | 20.000 | 1 / 1,754 | 64.1 | 265.2 | 50 | 22 | 1.0 |
| 4 | 117 | 20.000 | 0 / 1,809 | 43.9 | 288.8 | 50 | 36 | 1.3 |
| 5 | 157 | 20.000 | 3 / 1,861 | 70.9 | 278.6 | 50 | 36 | 1.6 |
| 6 | 213 | 20.000 | 4 / 1,951 | 59.3 | 312.0 | 50 | 36 | 2.4 |
| 7 | 265 | 20.000 | 9 / 2,029 | 70.2 | 302.4 | 50 | 36 | 3.2 |
| 8 | 329 | 19.974 | 24 / 2,153 | 123.3 | 332.6 | 50 | 36 | 4.1 |
| 9 | 401 | 19.980 | 22 / 2,326 | 97.7 | 329.4 | 50 | 22 | 5.2 |
| 10 | 473 | 20.000 | 20 / 2,490 | 87.6 | 371.0 | 50 | 22 | 6.7 |
| 11 | 557 | 20.000 | 36 / 2,667 | 85.0 | 362.7 | 50 | 22 | 8.3 |
| 12 | 637 | 19.985 | 40 / 2,826 | 109.2 | 395.8 | 50 | 22 | 9.4 |
| 13 | 733 | 19.965 | 64 / 3,010 | 129.5 | 409.6 | 50 | 22 | 10.7 |
| 14 | 841 | 19.974 | 66 / 3,234 | 131.8 | 395.2 | 50 | 22 | 12.5 |
| 15 | 945 | 19.959 | 92 / 3,447 | 119.6 | 425.5 | 50 | 22 | 14.2 |
| 16 | 1,057 | 19.934 | 104 / 3,638 | 121.1 | 473.2 | 50 | 22 | 15.8 |

All 14 distances had at least one nearby miss at both 60 and 70 blocks/s. At 50 the client clock estimates ranged from 19.96 to 20.06 TPS. This sweep covered 42,000 blocks and 20,160 movement samples, with 47,546 new columns counted during the flights and settling periods. There were no corrections. At view 16 the four cores averaged 92.2%, 92.7%, 92.2% and 92.1% busy across the device from readiness to shutdown. Server work alone used 3.75 cores on the 50 blocks/s leg.

A faster average on one larger view does not imply increasing the radius accelerates the game. At 10 and 11, pacing recovered small overruns, while some lower settings had individual long delays. View 4 alone stayed below 50 ms of work on every tick of the six-speed run. At 16 the worst tick spent 112 ms retiring chunks. The slowest single light installation took 91 ms. Both can exceed the tick budget on their own.

## Instrumented follow-up

The new Blood build `ddc305b0432f` widens the view-to-block conversion before multiplication in mob tracking. The old eight-bit multiplication overflowed at 16 × 16. The candidate also limits asynchronous retirement to eight clean, unreferenced Overworld chunks per tick. Deferred chunks must still be clean and free of tickets when revisited. Saves and simulation continue normally. Only bounded test runs with tracing enabled collect the per-tick data. Timestamps are emitted at shutdown.

These are server measurements between the first and last clock packets received during each leg. They exclude the edges of each leg. A value slightly above 20 reflects pacing recovery within a finite interval. View 8 uses the same six speeds as the baseline. At view 10, each leg lasted 30 seconds, with a different route through fresh terrain. View 16 repeated the first four baseline legs. The shorter and longer runs, allocation settings and thermal conditions differ. The results cannot isolate the contribution of unloading alone.

| View | Blocks/s | Flight TPS | Slow / ticks | Worst ms | Mean coverage | Nearby misses | Catch-up s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 12 | 20.000 | 2 / 220 | 69.4 | 98.0% | 0 / 240 | 0.12 |
| 8 | 22 | 20.000 | 2 / 220 | 84.6 | 96.2% | 0 / 240 | 0.45 |
| 8 | 36 | 20.000 | 5 / 220 | 76.4 | 90.1% | 0 / 240 | 1.11 |
| 8 | 50 | 20.000 | 0 / 220 | 35.1 | 68.0% | 0 / 240 | 4.15 |
| 8 | 60 | 20.000 | 0 / 220 | 40.5 | 41.1% | 79 / 240 | 5.32 |
| 8 | 70 | 20.000 | 0 / 220 | 44.8 | 37.6% | 83 / 240 | 6.81 |
| 10 | 22 | 20.000 | 3 / 580 | 63.7 | 96.6% | 0 / 600 | 0.54 |
| 10 | 36 | 20.000 | 3 / 580 | 60.0 | 78.6% | 0 / 600 | 4.88 |
| 10 | 50 | 20.000 | 3 / 580 | 65.5 | 43.7% | 0 / 600 | 7.73 |
| 16 | 12 | 19.877 | 3 / 220 | 118.1 | 96.9% | 0 / 240 | 0.25 |
| 16 | 22 | 20.058 | 4 / 220 | 61.9 | 94.8% | 0 / 240 | 2.52 |
| 16 | 36 | 20.000 | 2 / 220 | 89.2 | 79.7% | 0 / 240 | 8.00 |
| 16 | 50 | 20.000 | 6 / 220 | 60.3 | 64.5% | 0 / 240 | 15.70 |

At the selected view of 8, the updated server averaged 20.00 TPS through the full test. There were 13 ticks above 50 ms out of 2,160, compared with 24 of 2,153 before. Peak work fell from 123.3 to 84.6 ms and peak RSS from 332.6 to 308.0 MiB. The 50 blocks/s leg used 3.69 CPU cores. At 60 blocks/s the clock held but 79 samples lacked a nearby chunk, 40 of those directly underfoot. Each timed leg was 12 seconds. For regular exploration, 22 blocks/s kept 96.2% of the requested window on average. At 36 it averaged 90.1% with about a second of catch-up.

View 10 maintained 20.00 TPS through all three longer legs. It had 12 slow ticks out of 2,449 across the complete run. Even at 50 blocks/s the nearby nine arrived on every sample, but only 43.69% of the full view arrived on average. This is why the nearby-only speed should not be used as the sustained draw-distance recommendation.

At view 16, the complete repeat averaged 19.987 TPS, with 43 of 2,141 ticks over budget. Its worst tick spent 87.79 ms receiving generation results. A single light installation took 80.94 ms at chunk (-24, -6). In the slowest simulation step, retirement took 18.30 ms. The fastest leg kept the nearest nine but took another 15.7 seconds to complete the horizon. Further work should measure cross-chunk lighting when installing generated columns, particularly in the signed westbound test area. The four-core machine is already busy. Increasing worker count alone does not shorten that operation.

All runs used Creative and Peaceful with one guest. Per-speed terrain coverage is delivered client data, not a rendered frame rate. No multi-hour stability claim follows from these measurements.

## How to repeat

The [operator instructions](lab.md#comparing-view-distance) describe the paused service and restore guard. Use a new label for each run. The per-frame results and console logs stay in the private build folder. Each run uses a disposable world. All three commands below start from this checkout.

```sh
python3 -B tests/beichen_java_views.py
scripts/compare-distance "$BOX" "$LAN_IP" all-views --trace 3 4 5 6 7 8 9 10 11 12 13 14 15 16
scripts/compare-distance "$BOX" "$LAN_IP" bounded --trace --smooth-unload 10 16
```
