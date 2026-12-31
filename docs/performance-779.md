# Server performance and terrain accuracy

**On this three-stop desktop route the median wait for a full view was 2.001 seconds on BAM and 3.903 seconds on the official Java 26.4.1 server.** BAM returned all 329 chunks at each stop and used substantially less resident memory. The two servers did not generate identical worlds.

[Aggregate run data](benchmark-779.json) · [Benchmark code](../tests/bam_community_bench.py) · [ARM64 workload report](arm64-779.md) · [Handoff](handoff.md)

## What the client experienced

The same automated client teleported into previously unvisited Overworld terrain. The clock starts just before it sends the command. It stops on the first or the last of the 329 requested chunk packets. Loading was confirmed against the complete coordinate set. The quiet interval used to confirm completion is excluded from these times.

| Measurement | Official Java | BAM | Sample |
| --- | ---: | ---: | --- |
| First delivered chunk | 0.802 s | 0.156 s | Median of nine moves |
| Complete view | 3.903 s | 2.001 s | Median of nine moves |
| Complete view, fastest to slowest | 3.602–4.758 s | 2.000–2.100 s | All nine moves |
| Total waiting across three stops | 12.266 s | 6.053 s | Median of three route sums |
| Delivered chunks per second during those waits | 80.5 | 163.1 | Median of 987 divided by each route sum |
| Server process peak RSS through final stop | 1,306.5 MiB | 351.0 MiB | Median of three high-water marks |
| CPU time across three stops, including settling | 35.35 CPU s | 13.90 CPU s | Median of three route sums |

For this workload, BAM reduced median full-view waiting time by **48.7%** and median peak RSS by **73.1%**. Peak RSS is a high-water mark from process start measured through the final view. It includes the JVM for Java, excludes the client and excludes final shutdown. It is not a recommended memory limit. CPU time includes all server threads and the post-arrival wait for a quiet clock. Do not divide that CPU figure by the shorter client waiting time to infer utilization.

### Full-view time by destination

Coordinates are chunk coordinates. The three entries in each cell are seconds in run order.

| X, Z | Java | BAM |
| --- | --- | --- |
| 181, −137 | 4.5545, 4.7578, 4.5074 | 2.1001, 2.0514, 2.0506 |
| −251, 261 | 3.9027, 3.6024, 3.7518 | 2.0004, 2.0014, 2.0006 |
| 340, 195 | 3.8712, 3.9053, 3.7597 | 1.9998, 2.0000, 2.0012 |

Generation, lighting, compression, batch pacing, network delivery and client acknowledgement all affect this measurement. It does not isolate the terrain algorithm or measure rendering. Java and BAM differ in AI, simulation and other background work. Neither process was tuned for peak throughput. A repeated two-second arrival does not establish a limit on how quickly BAM can calculate terrain internally.

## How close were the worlds?

The packet decoder compares all 24 sections at each coordinate. Block-state agreement counts a position when **either** side has a non-air block there. It excludes pairs of air, cave air and void air. A whole chunk is exact only if every raw block state matches, including air variants. Biomes are compared by registry name. Height error uses the received surface heightmap. These checks do not compare entities, block-entity data, lighting or scheduled updates.

| Comparison | Occupied-state agreement | Entire block-state chunks identical | Identical biome volumes | Mean absolute height difference |
| --- | ---: | ---: | ---: | ---: |
| BAM versus Java, same run number | 99.8690% | 1,446 / 2,961 (48.83%) | 2,961 / 2,961 | 0.0357 blocks |
| Java versus Java, all three pairs | 99.8773% | 1,897 / 2,961 (64.07%) | 2,961 / 2,961 | 0.0269 blocks |
| BAM versus BAM, all three pairs | 100% | 2,961 / 2,961 | 2,961 / 2,961 | 0 blocks |

There were **987 unique chunk coordinates**, each seen three times per server. In 91,793,988 occupied comparisons, 120,278 block states differed between BAM and Java. Java repeats differed at 112,623 of 91,797,890 occupied positions. BAM’s occupied-state mismatch rate was about **0.0083 percentage points** above the Java repeat rate. The difference in exact chunks was much larger, about **15.23 percentage points**. One extra plant is enough to disqualify an otherwise identical chunk.

Repeatable BAM output on this fixed route does not establish universal determinism. Java runs can differ after decoration and simulation. The route used **one seed** and repeated the same stops, so these observations are correlated. They do not establish statistical equivalence. Earlier, broader [five-run holdouts](holdout-779.md) exposed larger differences, particularly in the Nether, jagged peaks and dense vegetation. Later [scheduling work](scheduler-779.md) and [seed A tests](seed-a-779.md) narrowed some gaps. Those tuned sites should be treated as regressions when adding new holdouts.

## How the comparison was run

* **Machine.** Linux AMD64, Ryzen 7 7800X3D, roughly 30 GiB usable RAM. Each server inherited the same four logical CPUs, 2, 3, 4 and 5, on four distinct physical cores. The packet client ran outside that set. The desktop was shared, without exclusive CPU isolation or fixed clocks. Both server types ran at low priority, one at a time. A separate TV archive transfer overlapped some trials.
* **Versions.** Protocol 779, official Java 26.4.1 bundle, OpenJDK 25.0.5.1, BAM engine snapshot `55c6ab0` compiled in release mode with Blood 0.0.26. The JSON includes full executable and bundle hashes. The Java reference harness uses four active processors, Serial GC, 256 MiB initial heap and 1,536 MiB maximum heap. BAM uses four runtime threads, four chunk workers and the [desktop fixture settings](../tests/bam_session.py). The Java heap cap and native process RSS are different quantities.
* **Route.** Three fresh server processes and worlds for each implementation. Order was Java/BAM, BAM/Java, Java/BAM. Seed 34, Creative, Peaceful, view 8, simulation 3, compression threshold 512, loopback and one synthetic operator. The spawn view was loaded before the first teleport. All three destination sets were disjoint. No pre-generated destination or shared save was used.
* **Scoring.** The client stored packet captures under the ignored build directory after timing. The scorer decoded both implementations using the same [protocol reader](../tests/beichen_dimensions.py). Every run must deliver the expected coordinates without duplicates. The performance comparison excludes setup, startup, client login and world shutdown. Launch times in the JSON include differences in preparation and readiness checks and are diagnostic only.

## Lever response in a loaded chunk

On the same desktop, one client used a floor-mounted lever in a loaded
chunk. Both servers returned the alternating powered and unpowered state
and acknowledged every action. The measured interval ends when the
client decodes the first matching block update, even if the acknowledgement
arrives later.

| Response time on loopback | Official Java | BAM |
| --- | ---: | ---: |
| Median | 25.618 ms | 0.101 ms |
| 95th percentile | 47.037 ms | 0.188 ms |
| Slowest | 50.247 ms | 0.326 ms |
| Measured transitions | 144 / 144 | 144 / 144 |

The [probe](../tests/bam_interaction_bench.py) ran three fresh processes
per server with the same four-CPU restriction and alternating order as the
terrain test. Each session discarded four warm-up clicks and timed 48 more,
spacing inputs by 100 to 149 ms after the previous reply. The 95th percentile
uses nearest rank over all 144 measured samples per server.
[Raw response times](lever-779.json) are in milliseconds.

BAM [polls for input between simulation ticks](../engine/apps/bam/main.blood#L970)
and [changes the lever in the interaction handler](../engine/pkg/xb_server/use_on.blood#L1621).
That can produce a response before the next 50 ms tick. This timing
difference may itself matter for compatibility. The experiment checks
state transitions and acknowledgements, without rendering, a second
observer, network distance or a connected redstone circuit. It cannot
establish equivalent neighbor-update ordering or faster whole-tick simulation.

## What happened on the TV box?

The development target was a four-core ARM64 Android TV box running Debian 13, 1.89 GiB RAM, no swap and a 1.8 GHz CPU cap. The following are [earlier BAM-only flight results](arm64-779.md) at view 8 and simulation 3. No official Java server was benchmarked on this device.

| Speed | TPS | p95 tick work | Mean view delivered | Ticks over 50 ms | Catch-up |
| --- | ---: | ---: | ---: | ---: | ---: |
| 22 blocks/s | 20.001 | 30.49 ms | 94.62% | 0 / 280 | 0.53 s |
| 36 blocks/s | 20.000 | 41.06 ms | 78.91% | 6 / 280 | 2.69 s |

The nearest nine chunks stayed available in these windows. Peak RSS was 322.7 MiB for the flight workload. On the final ARM64 build, a separate 64-tick join sample recorded 20.0 TPS, 10.9 ms p95 work and zero over budget. It loaded 329 chunks and unloaded 280 on view shrink. A short join cannot predict extended flight, heavy redstone, many players or thermal stability.

## Reproduce it

Follow [setup](handoff.md#setup-and-first-launch) and prepare the private game data. Use Linux with `/proc`, enough free disk for six temporary packet captures and a new directory under `build/`. Check CPU topology first and replace the example CPU list with four allowed CPUs on distinct physical cores.

```bash
lscpu -e=CPU,CORE
nice -n 19 ionice -c 3 python3 -B tests/bam_community_bench.py \
    build/terrain-trial --cpus 2 3 4 5 --rounds 3
nice -n 19 ionice -c 3 python3 -B tests/bam_interaction_bench.py build/lever-trial.json --cpus 2 3 4 5
```

Review the terrain `results.json` and lever timing JSON before sharing them. Keep the captures, generated game data and all worlds private. To score the terrain again, rerun the terrain command with `--resume` on the same machine with the same build and parameters. Do not mix captures from different revisions or routes.
