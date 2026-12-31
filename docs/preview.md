# Blood & Metal release comparisons

> Historical record from before the public handoff. Earlier build IDs,
> estimates and references to a live test machine are preserved for context.
> Use the [current handoff](handoff.md) for setup and project status.

Blood & Metal builds directly from the [Blood engine](../engine/README.md).
The test box runs native ARM64 code with local data prepared from the
operator's 26.4.1 bundle. Java and the stock client run on the workstation.

## Blood & Metal release `fab450605f71`

The [entity checks](entity-events-779.md) cover death animation timing,
TNT ignition, live crater updates, head direction and a mixed land arena.
Both ARM64 trials delivered every block change before reconnecting. The
TV box averaged 20.00 TPS at 16, 32 and 64 actors. The playtest retained the
seed-34 world, Creative, view 8 and simulation 3 and now runs on Normal.

## Blood & Metal release `348429bbb829`

The [specialist comparison](specialists-779.md) covers aquatic targeting,
climbing, village threats, flight and projectile timing. The ARM64 release
retained the existing world and settings. The AMD64 release from the same
sources passed an isolated join, save and restart.

## Blood & Metal release `1fc7219729dd`

The [navigation comparison](navigation-779.md) covers narrow openings,
drops, obstacles placed during pursuit and magma avoidance. The new build
met the route criteria in both runs of all 14 courses. The TV box averaged
20.00 TPS with up to 64 attackers in the obstacle arena. The playtest
kept its existing world, view 8, simulation 3 and Peaceful difficulty.

## Blood & Metal release `0af7eb8afba3`

The [mob comparison](mob-encounters-779.md) covers pursuit, ranged movement,
darkness, jumps, food following and the tick cost of active attackers.
The live upgrade retained the seed-34 world, Creative, Peaceful, view 8
and simulation 3. Hostile testing used disposable Normal-difficulty worlds.

## Blood & Metal release `1c4a647ab60c`

The [seed A and footsteps checks](seed-a-779.md) cover the two remaining
Overworld outliers, a two-client walk and view-8 flight at 1.8 GHz.
The playtest retained the same world and settings. After the upgrade a
guest loaded all 329 chunks at view 8 and unloaded 280 at view 2.

## Blood & Metal release `219ecae18289`

The December 29 playtest upgrade retained the existing seed-34 world and
the temporary 1.8 GHz CPU cap. A guest loaded all 329 chunks at view 8 and
unloaded 280 after reducing the view. The [scheduler study](scheduler-779.md)
compares isolated builds, including fresh teleports and 30-second flights.

## Blood & Metal release `98afdc35690f`

The [canopy repair](decoration-order.md#trees-at-a-saved-boundary) keeps
tree crowns together when old and new chunks meet. The reported birch
on the primary server gained all 21 expected leaves across Z 1024.
All 21 were still present after a restart. The original north chunk,
previously absent on disk, now has an Anvil record.

The same fresh-world route and settings as the previous release produced
**19.99998 TPS** overall. The center stayed loaded at all speeds. The
four cores averaged 81.3%, 80.8%, 80.0% and 80.6% utilization. All
speeds use 24-second legs. Each nearby check covers the closest 3 by 3.

| Blocks/s | TPS | p95 work ms | Ticks over 50 ms | Nearby misses | Mean coverage | Settle s | Mean cores |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22 | 20.003 | 27.44 | 0 / 460 | 0 / 480 | 96.00% | 0.42 | 2.60 |
| 28 | 20.000 | 29.98 | 0 / 460 | 0 / 480 | 94.40% | 0.30 | 3.00 |
| 32 | 20.000 | 33.53 | 1 / 460 | 0 / 480 | 81.28% | 2.57 | 3.44 |
| 36 | 20.000 | 45.37 | 14 / 460 | 0 / 480 | 73.64% | 4.07 | 3.64 |
| 50 | 20.000 | 35.42 | 3 / 460 | 4 / 480 | 47.53% | 4.64 | 3.53 |

The server staged 4,867 chunk saves with no failures, up from 3,946.
The save writer handled 1.29 GB of region images, up from 1.11 GB.
The final sample had 526 resident chunks versus 333 previously. This
single comparison warrants a longer test of memory and write volume.
Peak RSS was 378.3 MiB, peak temperature was 70.2 °C and the worst tick
took 81.37 ms. The home marker survived unloading and loading again.
See [the five matched runs](decoration-flights.csv) for the complete numbers.

## Blood & Metal release `6c68fae2b504`

The [decoration planner](decoration-order.md) uses the viewer’s first
chunk requests to rank the surrounding terrain. New views and teleports use it. Movement still
uses flight prediction. Each test used a disposable world on the four-core
box with seed 34, view 8, simulation 3, Creative, Peaceful, four terrain
workers and eight outstanding jobs. The playtest listener was paused.
One protocol client moved 20 times a second through fresh terrain for
24 seconds per speed, turning southwest halfway through each leg.
Each view finished loading before the next leg began.

| Blocks/s | TPS | p95 work ms | Ticks over 50 ms | Nearby misses | Mean coverage | Settle s | Mean cores |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22 | 20.000 | 25.93 | 1 / 460 | 0 / 480 | 96.27% | 0.34 | 2.54 |
| 28 | 20.000 | 28.33 | 1 / 460 | 0 / 480 | 94.85% | 0.30 | 2.91 |
| 32 | 20.000 | 31.86 | 3 / 460 | 0 / 480 | 83.19% | 2.24 | 3.44 |
| 36 | 19.998 | 41.98 | 8 / 460 | 0 / 480 | 74.07% | 3.86 | 3.62 |
| 50 | 20.000 | 34.22 | 2 / 460 | 6 / 480 | 48.03% | 4.50 | 3.51 |

The server's clock averaged **19.99998 TPS** over the entire run.
18 of 2,976 ticks exceeded 50 ms. The longest
tick took 74.94 ms. Peak memory was 371.9 MiB and the highest
sampled temperature was 69.6 °C. The four cores averaged
81.3%, 80.7%, 80.2% and 80.7% busy across the device. The server
process averaged up to 3.62 cores on the flight legs. Workers reported no
duplicate terrain or decoration work.
The save worker staged 3,946 chunks without failures. The server restored
233 chunks and the home marker survived unloading and reloading.

The [matched flights](decoration-flights.csv) include the earlier radial
baseline, two intermediate builds and this release. On all three runs
with the new planner before canopy repair, 28 blocks/s was the highest speed tested with
over 90% mean coverage and no nearby misses. The fifth percentile
of coverage there ranged from 90.27% to 90.88%. At 50 blocks/s the
mean ranged from 48.03% to 49.09%. The center stayed loaded at every speed.
Average TPS alone hides both late ticks and missing distant chunks.
The [measurement guide](view-distance.md) explains the coverage metrics.

To compare repeats, supply the local raw reports to
`python3 -B tests/beichen_view_report.py --compare OUTPUT.csv RUN1.json RUN2.json`.
The exporter requires matching speed schedules, server profiles and routes.
The private records are under `build/beichen/gen779/release-{321,322,323,325,326}/extended/flight.json`.
Only the aggregate CSV is in the repository.

## ARM64 release `5d700969d5c5`

The [primary profile](handoff.md) uses view 8, simulation 3 and four
workers. A separate, empty seed-34 world ran the flight route while
the ordinary listener was stopped. A single test player sent 20 moves
per second, first west, then diagonally southwest. Each leg continued
from the last endpoint into new terrain. The server completed each
view before the next leg. The [measurement guide](view-distance.md)
defines the time and coverage columns.

### Longer run, 24 seconds per speed

| Blocks/s | TPS | p95 work ms | Ticks over 50 ms | Nearby misses | Mean coverage | Settle s | Mean cores |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22.0 | 20.000 | 25.36 | 1 / 460 | 0 / 480 | 96.20% | 0.33 | 2.55 |
| 28.0 | 20.000 | 31.31 | 0 / 460 | 0 / 480 | 94.91% | 0.26 | 2.92 |
| 32.0 | 20.000 | 31.68 | 0 / 460 | 0 / 480 | 83.07% | 2.29 | 3.42 |
| 36.0 | 19.996 | 45.33 | 12 / 460 | 0 / 480 | 74.12% | 3.90 | 3.61 |
| 50.0 | 20.000 | 32.64 | 3 / 460 | 3 / 480 | 49.30% | 4.51 | 3.51 |

The longer run averaged **20.000 TPS**. Including login, view
changes, settling and the return home, 20 of 2,969 ticks used more
than 50 ms of work. The peak was 76.63 ms. The longest gap between
tick starts was 76.64 ms. Peak resident memory was 369.1 MiB
and the highest recorded temperature was 69.6 °C. Device CPU use
averaged 80.8%, 80.8%, 80.0% and 80.6% on the four cores.
The save worker staged 3,902 chunks with no failures. The
server restored 233 chunks across the run. The marker at home
survived unloading and reloading.

At 28 blocks/s the fifth percentile of coverage was 90.88%. At 32 it
fell to 64.44%. The nearest 3 by 3 stayed complete through 36 blocks/s.
At 50 blocks/s the player missed one neighboring chunk in three samples.
The center always arrived. The longest tick was on the 36 blocks/s leg.
It took 25.3 ms on generation, 18.7 ms on saving, 28.6 ms on game work
and 4.0 ms on networking. The spike included several kinds of work.

### Matched run, 16 seconds per speed

| Blocks/s | TPS | p95 work ms | Ticks over 50 ms | Nearby misses | Mean coverage | Settle s | Mean cores |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22.0 | 20.000 | 27.06 | 0 / 300 | 0 / 320 | 95.55% | 0.07 | 2.51 |
| 36.0 | 20.033 | 32.96 | 1 / 300 | 0 / 320 | 87.48% | 1.11 | 3.51 |
| 50.0 | 20.000 | 28.74 | 1 / 300 | 0 / 320 | 63.78% | 5.90 | 3.48 |

The shorter run averaged **20.000 TPS**. Including login, view
changes, settling and the return home, 5 of 1,416 ticks used more
than 50 ms of work. The peak was 74.61 ms. The longest gap between
tick starts was 74.62 ms. Peak resident memory was 348.2 MiB
and the highest recorded temperature was 65.7 °C. Device CPU use
averaged 78.2%, 75.8%, 76.4% and 78.0% on the four cores.
The save worker staged 1,680 chunks with no failures. The
server restored 232 chunks across the run. The marker at home
survived unloading and reloading.

This shorter route passed all 960 nearby samples but still spent
5.9 seconds settling the horizon at 50 blocks/s. The worst tick used
65.7 ms on generation. Each speed traversed different terrain on each
route. The measured speed is a guide for this device and workload.
A TPS average does not guarantee the whole horizon or a steady frame time.

Both runs used [the flight probe](../tests/beichen_view.py) with
`--smooth-unload --trace --arenas 8`. The box measured processing time and
the interval between tick starts. The leg statistics cover complete
intervals bounded by world time packets. Timing starts at the ready signal
and includes login, flight, catch-up and returning home. The raw
files are `build/beichen/gen779/release-321/{flight,extended}/flight.json`.

### World and client checks

The [four-seed comparison](worldgen-parity.md) separates controlled
generation from the ordinary four-worker request order. The sampled raw
and decorated states matched when source order and earlier work were held
constant. Independent delivery matched **99.6083%** of occupied positions
compared with **99.6202%** between Java runs. Differences remain at the
scale of individual chunks.

The river at (-1430, 119, 781) exposed a lost skylight layer. The server
omitted completely bright sections near terrain and during some updates.
The Java light engine could keep shadows there. The fix sends the bright
layers needed around the column and includes explicitly selected updates
even when they only remove shadows. It still skips the empty bright space
far overhead on initial delivery.

Build 284 produced 1,102 dark surface cells out of 12,544 on the
first river visit. Build 321 produced zero. After travel, view changes
and reloading the saved area, all 1,161,216 repeated checks were bright.
The Java light engine replayed eight checkpoints at three batch sizes.
These are repeated samples of the same route. A deliberately incomplete
stream failed at 78 cells in each pass. The stock 26.4.1 client also
rendered the saved river correctly at the reported camera position in rain
and clear weather on an isolated software display. The check does not
cover every modded renderer or underground block light.

A two-player route checked 18 travel steps, isolated visibility, edits,
cross-dimension unloads and the saved dimension on login. The Eye Spy
test stayed at zero in the old grid location and directly above the
portal. Entering the actual chamber granted the advancement once.
Entering the library afterwards kept the same progress count.
An earlier broad location check could grant Eye Spy outdoors.
Previously earned advancements remain in player data.

### Live client

After deployment the stock Java 26.4.1 client connected directly to the
LAN listener on 25565 as a synthetic guest. It rendered the plains,
showed the previous server brand in F3 and displayed the biome and
performance panels. The panel read 20.0 TPS, p95 9.3 ms and zero over-budget
ticks in its last 64 samples. That is a short stationary reading. The
flight measurements above cover the moving player.

The workstation used an isolated X display and software rendering.
Audio and Realms were outside the test. A missing Realms translation
produced a warning in the minimal client profile. There were no
client errors or disconnects during the check. The test client was
closed and another guest verified the listener and view changes.

### Gameplay comparisons

- **Player movement** matched 26 Java states, with an additional clean
  reconnect check. A short Speed bottle expired, milk removed an ordinary
  bottle, and a stronger temporary effect returned to the remaining weaker
  effect. Stopping sprint with the key held worked independently of the
  speed modifier. A 600-tick countdown refresh did not restart the effect.
- **Visibility** matched seven skeleton decisions on distance, armor,
  invisibility and skulls. A matching head reduced detection range.
  A wrong head did not. The combat tests now observe arrow entities and
  their direct and originating attackers, including strays, bogged,
  parched and an enchanted skeleton. Color, effect type and duration,
  burning and source checks passed. Exact random spread, damage rolls
  and full pathfinding equivalence remain unverified.
- **Potion data** matched all 41 effects and all 48 base potion types
  against the 26.4.1 registry. Delivery checks matched 13 controlled
  splashes, a downward item throw and two aquatic effects. Five poison
  cases matched all 34 health changes and 38 magic damage events.
  The first poison tick of a bogged arrow respected damage immunity.
  Resistance and absorption applied to later hits.
- **Native regression tests** passed 47 protocol 779 scenarios with all
  optional inputs supplied. The placement test exercised 2,979 cases.
  The Java codecs decoded 657 configuration and play packets, including
  158 entity spawns, and validated 372 metadata fields. A codec pass checks
  the representation. It cannot establish AI or gameplay parity.

A [farm animal comparison](worldgen-parity.md#first-animal-groups)
matched 47 of 54 original animals by species and follow range on fresh
terrain. Replaying the same population code on a copy of the saved Java
terrain matched 53 of 54. Both runs used an empty entity store. The single remaining sheep
returned in a separate one-block experiment. These figures are distinct
from the packet decoder results.

See the [test guide](../tests/compat/README.md#bam-tests)
for the paired protocols. These combat tests cover selected mob behaviors,
enchanted equipment and potion delivery. The Survival sequence in the
[handoff](handoff.md) remains a separate milestone.

### Enchanting and brewing checks

[Repeat the comparisons](../tests/compat/README.md#enchanting-and-brewing)
using the same source manifest as the deployed binary. The native probe
matched the supplied 26.4.1 Java library on both ARM64 and AMD64.

| Comparison | Exact results |
| --- | ---: |
| Ordered enchantment pairs, including self-pairs | 1,849 / 1,849 |
| Enchantment applicability and primary-item flags | 72,498 / 72,498 |
| Available enchantment lists for costs 1 through 50 | 3,850 / 3,850 |
| Table cost, clue and complete selection for all three buttons | 5,921 / 5,921 |
| Brewing ingredient acceptance | 1,686 / 1,686 |
| Successful mixes, including bottle and remainder | 292 / 292 |
| Non-recipes that leave the input unchanged | 2,876 / 2,876 |

The comparisons use all 43 enchantments and all 1,686 items. The native
table test includes the shelf cap, disabled choices, signed seed wraparound
and book-specific selection. Brewing cases cover 48 potion types, three
containers and 22 reagents. The native stand also reached the expected
progress at ticks 1, 400 and 401. The Java library supplied recipe
outputs without starting a world.

Separate regression runs passed all 14 world-core tests and 190 tests in
AI, combat, lighting, player, mob, survival and game-rule behavior,
including selected enchantment tests in menus, loot and advancements. These
runs check code paths that can overlap with the larger generation suite.
They leave end-to-end enchantment effects, custom components, anvil and
grindstone interactions, and extended Survival play as follow-up work.

## Earlier releases

The following results come from the former patch series. The original
[workshop](status.md) uses its own save format.

## Earlier ARM64 release `ddc305b0432f`

The managed primary uses view eight and simulation three. The
[distance sweep](view-distance.md) compares all settings from 3 to 16
and uses server-side timestamps on the follow-up runs. See the
[world generation audit](worldgen-parity.md) for the matched Java
sites and remaining differences. The flight measurements below
describe earlier releases and different routes.

## Earlier ARM64 release `456397fbd0d7`

Patches 164 through 182 cover world generation, the four-core flight
scheduler, per-phase tick timing and fluid updates. Tests use the
[private 26.4.1 bundle and runtime](lab.md#local-runtime-and-tests).

| Blocks/s | Route | Samples missing a nearby chunk | Busy ticks over 50 ms | Peak work | Mean cores | New chunks |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 21.75 | Short | 0 / 1,040 | 1 / 1,103 | 53.91 ms | 1.50 | 696 |
| 58 | Long A | 0 / 1,171 | 0 / 1,239 | 38.54 ms | 3.41 | 2,134 |
| 58 | Long B | 0 / 1,171 | 0 / 1,240 | 37.44 ms | 3.40 | 2,141 |
| 60 | Long | 0 / 1,131 | 0 / 1,202 | 42.39 ms | 3.43 | 2,062 |
| 63 | Long | 2 / 1,077 | 0 / 1,150 | 41.33 ms | 3.45 | 1,969 |
| 66 | Long | 18 / 1,029 | 0 / 1,103 | 38.18 ms | 3.47 | 1,893 |

All six trials averaged 20.00 TPS on the server's monotonic clock. At
60 blocks/s, the four cores averaged 89.1%, 88.2%, 88.6% and 88.4% busy
across the device during the trial. The process peaked at 269.8 MiB RSS.
There were no corrections, failed saves or missing chunks in the nearest
3 by 3. At the outer edge of the 117-column view, up to 65 columns had
yet to arrive. A clear area underfoot does not imply a full view at
that speed. The longest interval between tick starts was 57.50 ms at
60 blocks/s. The single slow tick in the short control spent 24.55 ms
on generation results, 21.40 ms on game work and 7.95 ms on networking.
The observed rate is specific to this device, route, seed and profile.

The long flights at 63 and 66 blocks/s failed the strict streaming
check and the comparison script returned failure as designed. Both kept
the column underfoot. The highest speed tested that passed both the
server clock and terrain criteria was 60 blocks/s. The 58 blocks/s runs
provide a repeat check slightly below that threshold.

### Isolated flight tests

The TV box has four ARM64 cores. Each trial used a fresh seed-34
Overworld with view four, simulation three, Creative, Peaceful, one
protocol guest, worker daylight and the previous grouped region writer.
All measurements below use the same three-leg route and change direction
twice. A long trial triples each leg, covering approximately 3,388 blocks.
The primary listener stopped during the comparisons.

The original release kept the nearest nine chunks available at 33.5
and 48 blocks/s. At 60 blocks/s the game clock stayed near 20 TPS but
130 of 378 samples lacked at least one nearby chunk and 11 had no
chunk underfoot. At 72 and 80 blocks/s even the center went missing
for long stretches.

The first scheduler comparison used a fixed lead of two on the short
60 blocks/s route. Four physical cores served all configurations. These
are measurements from the intermediate ARM binary `99dafe721dcd`.

| Generation tasks | CPU cores in use | Samples missing a nearby chunk | Missing underfoot |
| ---: | ---: | ---: | ---: |
| 4 | 2.46 | 79 | 23 |
| 6 | 2.95 | 9 | 0 |
| 8 | 3.23 | 0 | 0 |

A task that waits for another chunk's shared data can yield to another
ready task. The maximum in-flight queue is two waves. Direction is
estimated from three recent center changes, with resets on teleports
and view changes. Only generation priority changes. The usual center
and near-neighbor order, client feedback, multi-player sharing,
cancellation and view limits still apply.

### Slow ticks and ice

The phase timer identified 73.46 ms of scheduled work in a 78.65 ms
tick. A grouped lighting update processes all changes from a completed
block update before propagating and publishing light. In the paired
fluid replay the receiver saw 52 light packets with individual updates
and 27 after grouping. The sampled block and sky channels were identical
and the water and lava cases matched Java through tick 60. This reduces
packet traffic. The matched short flight alone did not establish a
reduction in peak simulation time. The largest scheduled phases were
35.91 ms with individual lighting and 38.20 ms with grouping.

A repeat of the long 58 blocks/s flight with `ed55073a660c` exposed a
separate 2.80 s random-tick stall and a group of 16,019 block changes.
Accelerating random ticks in that area reproduced a burst with 11,581
brittle ice changes. Scattering blue ice throughout open water created
many extra water reactions. The corrected feature checks sea level,
water and the adjacent packed ice face first, then grows from connected
blue ice. Across 49 fresh chunks centered at (-30, 41), blue ice counts
changed from 25,081 to 496 versus 709 in the supplied Java control.
Iceberg shape and natural terrain differences remain.

Fluid slope checks now share a bounded cache of the cells, directional
walls and drop tests encountered within a single side-spread decision.
The cache is discarded before the next decision. Paths tied for the
shortest distance still qualify. No tick rate, simulation distance,
random tick speed or fluid rule was reduced for the flight tests.

An isolated stress replay used the same three ocean views and random
tick speed 36 on both builds. The largest group of live block changes
fell from 11,581 to 12. The client received 17,645 brittle ice changes
on the previous generator and 28 on this one. The longest game step
fell from 1,068.49 ms to 15.82 ms. The test applies to newly generated
terrain. Old frozen oceans are not automatically rewritten.

### Tree checks

The two reported cameras were at (1080, 79, -1456) facing north and
(849, 92, 3093) facing south. The giant conifer used a starting radius of
zero as its maximum width. Jungle branches made the same mistake with
a radius offset and left exposed wood. Corrected the giant trunk taper,
branch paths, crown layers and treatment of overlapping neighboring
vegetation. A merged log can replace tree-replaceable plants without
letting leaves or vines overwrite an existing trunk.

The changes also cover acacia forks, azalea bending and flowering,
dark and pale oak branches, jungle bushes, cherry forks and hanging
leaves, all three poplar colors, mangrove root fans, soil, leaf distance
states and decorators. The [replay procedure](lab.md#replaying-the-tree-cases)
checks all 51 standing and fallen tree configurations on four seeds.
The Java and Blood results agreed on placement success, changed block
states and the next random value in 204 of 204 cases. These include
203 successful placements and one correctly rejected tall mangrove.
A nested pale moss patch is exercised using the supplied Overworld
generator. These direct feature tests do not establish world parity.
Natural tree density, biome boundaries, surrounding features, in-game
sapling growth and live bee contents are separate concerns.

Both 49-chunk windows were generated in either order with identical
desktop output. On ARM, every spruce and jungle log and leaf position
checked matched the corresponding desktop generator. Natural distributions
still differ from Java. At Y84 and above, the conifer window had 925
spruce leaf cells versus 679 in Java, with 589 shared positions. The
jungle had 9,377 high jungle leaf cells versus 5,763 in Java.

The stock 26.4.1 client viewed both camera positions in daylight in
a private copy of the current world. The upgrade took a complete,
checksum-verified snapshot of 76 files before refreshing the corrected
stands. Of 201 existing columns reviewed against the old generator, 107
had changed tree blocks and were selected for regeneration. The two
columns with a spawner or chest stayed intact. Only the selected
locations and timestamps in four Anvil headers were cleared. The rest
of each file was verified byte for byte. Other explored forests keep
their original terrain. The release does not run a general save migration.

The initial native test selection passed 121 cases, failed one outdated
litter test and required the VM for two random tape tests. After passing
the lowest changed soil position to the litter fixture, all nine cases
in that file passed. Both randomized tests passed in the VM with two
seeds each. The final build passed all 16 focused native cases, Blood
check, lint and a clean replay of the 19 patches. The reports under
`build/beichen/speed163/`, `speed167/`, `speed178/`, `speed-edge178/`,
`speed182/` and `flight182/` are local to this checkout.
The final LAN guest loaded both forest sites on the deployed build.
The server listens on 25565. The 25566 and private test listeners are off.

## Previous ARM64 release `ebe23c4aef5b`

Runtime changes through patch 162 and regression tests through 163.
The [comparison script](lab.md#measuring-saves-while-flying)
ran on the four-core TV box with a single automated guest, Peaceful,
Creative, view four, simulation three and four chunk workers. Each
trial used a separate seed-34 world and a private listener. The LAN
world was stopped while timing. The flight speed was 21.75 blocks/s.

To isolate the writer, the previous binary first ran direct, worker,
worker and direct in that order. Direct saves averaged 19.37 and 19.42
TPS while moving. Both controls spent more than 50 ms on 78 ticks.
The background runs averaged 19.95 and 19.96 TPS and had zero such
ticks. The new comparison below uses the same deadline pacing across
all four trials, including the direct control.

| Flight | Moving TPS | Busy ticks over 50 ms | Peak game-thread save | Longest tick work | Longest start interval | Staged MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct, 52 s | 19.805 | 77 of 1,094 | 89.68 ms | 95.44 ms | 95.44 ms | n/a |
| Worker, 52 s | 19.999 | 0 of 1,103 | 11.22 ms | 34.58 ms | 55.11 ms | 300.5 |
| Worker grouped, 52 s | 20.001 | 1 of 1,103 | 10.53 ms | 71.96 ms | 71.97 ms | 120.0 |
| Worker grouped, 156 s | 20.001 | 0 of 3,182 | 10.88 ms | 49.13 ms | 55.01 ms | 319.6 |

The moving rate uses the first and last world clock packets during
movement. Arrival jitter can put a reading just above 20. Across
3,181 start intervals, the server measured 159.05008 s in the long
trial (19.99999 TPS). Nine intervals exceeded 52 ms and one exceeded
55 ms. In the shorter grouped trial the one over-budget tick spent
70.24 ms inside the game step and 1.52 ms in the save pump. The cause
within the game step is still open.

Grouping cut staged region bytes by 60% on the short route. The long
flight staged 2,148 chunk saves in 295 region files with zero failures
and no direct fallback. It generated 2,469 chunks and restored 166.
The guest received and forgot 2,696 columns, recovered its edit, and
settled at 117 resident with zero pending. No position correction or
missing chunk in the nearest 3 by 3 occurred in 3,118 movement samples.
Up to 20 columns on the outer view were still streaming. Peak RSS
was 266.5 MiB. Travel averaged 1.59 CPU cores across the process.
This measures one guest on this route. Higher speeds, multiple players,
manual saves and external chunk payloads need separate timing.

All 75 selected native cases, Blood check and lint passed. The restored
primary served the 49 to 117 to 49 guest check on 25565. The stock
26.4.1 client on the private instance showed the repaired shoreline
and newly generated western forest in daylight and at night. See the
local reports under `build/beichen/write-compare-v1/`, `build/beichen/saves-ebe2/`
and `build/beichen/flight163/`.

### Shoreline and forest plants

Patches 162 and 163 check the support block under each randomly scattered
plant using the 26.4.1 block tags. A second check after neighboring
features merge catches lost soil and incomplete two-block plants. The
same validation runs on restored Overworld chunks. Only changed columns
are marked dirty for repair. Their heights and block counts are rebuilt
and stale lighting is discarded before publication. This also removes
unsupported ground plants deliberately suspended by an editor. A normal
server upgrade takes a world snapshot first. No full world rewrite is
needed.

For seed 34, the two sample windows span chunk X 1 through 4 and
-133 through -130, both at chunk Z -2 through 1. The old desktop
generator had 89 invalid states in 18 of 32 columns, including 53 firefly
bushes, 12 dead bushes, 18 short grass blocks and six broken tall grass
halves. The patched generator and Java both had zero in these samples.
The ARM wire check matched all four valid firefly and three dead bush
positions with Java. This is a placement check for those species in
these areas. Wider terrain and vegetation differences remain.

A region copied from the original LAN world reproduced floating firefly
bushes at (44, 64, 4), (47, 65, 5) and (44, 63, 8). The test read the
repaired region on disk before shutdown and checked the new packets on
restart. Water at (44, 62, 8) was preserved. Fresh generation also
removed the dead bush at (-2099, 68, -16). A separate edit to a new
world survived eviction and restart, and its deletion was saved on
shutdown.

## Previous ARM64 release `fe047f05f794`

This release ran on port 25565 with runtime patches 01 through 158.
The following patch, 159, changes three test cases only. The service
passed both a fresh LAN login and a second login after a clean restart.
The checks read 34 registries and 807 tag memberships, expanded from 49
to 117 chunks and released 68. The largest batch on the initial login
was 32 even when the guest requested 64. After the restart it was eight.

The initial native run passed 64 of 67 selected tests. One expected a
64-column burst and two counted the initial waiting frames incorrectly.
Patch 159 checks the new 32-column ceiling, the 200th-frame recovery and
a single stall increment per frame across repeated polls. All 67 selected
cases passed on the rerun. No production code changed after deployment.
Blood check and lint passed for the release entry point.

The isolated stock client exposed a problem the first inventory
comparison missed. The server sent the right slots, then validated the
Nether chest against the Overworld on the next tick. The earlier build
`4b630d9f1959` sent a premature close for menu 1. On the release build
the chest stayed open across two clock updates and reopened with the
same contents. A stock client also transferred a gold block into its
hotbar, verified the change after reopening and returned to spawn.
All 30 bastion inventories on the preceding build had matched the Java
opening payloads after correcting the ordering of two chest halves.

The official codecs decoded 5,043 packets and checked 875 entity fields
in the release's bastion, dimension and blaze recordings. All metadata
referred to known entities. The global spawn, three respawn packets and
biomes matched Java. Occupied blocks matched at 99.9928% in the Nether,
100% in the End and 99.6264% on the Overworld return, each over 49
columns. This is a sample of one route. The desktop generator's strict
fortress chest check matched 10 of 11 states in three separate areas.
The western chest now faces correctly. At (933, 60, 544) on the
basalt control, the native chest faces east and Java's faces south.
The preceding build had matched that one. The selected block is a chest
on both sides.

### Four-core travel

The primary uses the same thread budget of four for terrain workers
and the rest of Blood's scheduler. `BAM_SHARE_TERRAIN=3` shares base
columns and decoration records. `BAM_WORKER_SKY=1` prepares sky light
off the game thread. Rechecking one signed travel route on the preceding
build produced identical terrain and 161,980,416 matching values in each
light channel across 1,521 columns with and without sharing.

| Work shared | CPU seconds, forward order | CPU seconds, reverse order |
| --- | ---: | ---: |
| None | 221.03 | 223.62 |
| Base and decoration | 195.66 | 196.40 |
| Base only | 200.30 | 202.53 |
| Decoration only | 202.79 | 203.46 |

CPU totals are for the private ARM process. The first pair's median
time per complete view was 4.22 s without sharing and 4.03 s with both.
A connected LAN player affected the reverse control. Avoid using its
wall-clock time to project throughput.

The release flew at 21.75 blocks/s for 1,040 movement samples. The
nearest 3 by 3 stayed loaded with zero corrections. The guest received
900 columns and forgot 900, then recovered the edit at home. The last
view settled at 117 resident, zero pending, after 695 new columns and
176 restored. Peak RSS was 250.0 MiB. Up to 20 chunks at the edge had
yet to arrive during movement. Of 1,069 ticks, 78 took longer than 50 ms.
Saving accounted for 102.37 ms of the longest 105.06 ms tick. The
optional region image writer passed native tests and stayed off for
that deployment until the controlled ARM comparison above.

The seed-34 Java control at (-1, -1) differed from a separate Java
recording by 12 cells across 49 columns. These differences involved
quartz ore, blackstone, gravel and soul sand. The other repeated view
at (-4, -10) matched exactly. Native mismatch totals are unchanged.

## Previous LAN preview `ec0435fe1686`

Patches 01 through 132 ran on the four-core ARM64 box in creative mode
on Peaceful at view distance four. This release has Nether fortresses,
the `/fortress` preview command, corrected End portal arrivals, updated
Nether fungi, scheduled ticks, breeding, blaze fireballs and falling
blocks. Later terrain and lighting experiments use separate binaries.

### What matched Java

* The official 26.4.1 codecs read 47,692 clientbound packets from 31
  recordings and checked 5,170 entity metadata fields. All metadata had
  a known entity. All 17 view changes, 34 registry orders, 807 numeric tag
  memberships, 70 block observations and two sets of 605 sky and emitted
  light samples matched. Placing, mining, workstations, redstone and
  fluid comparisons passed. A two-player run kept edits and player
  dimensions separate across disconnect and restart.
* The private Java server and ARM server produced matching Nether entry,
  return and End positions. Three queued Overworld fall packets no longer
  moved the End view center. It stayed at (6, 0), with 117 loaded columns
  and the complete 25-block obsidian floor. A separate stock client test
  on the preceding build `e1c6849ce4c8` also rendered the End and the
  Nether fortress, including its blaze spawner.
* Both Nether bridge chests matched the original sealed seeds and the
  two Java inventory payloads. After opening and two restarts, the saved
  chests held four and nine occupied slots. Previously the save had
  restored the old loot seeds even though the client saw the right items.
  The visit test checked the floor and headroom at (-69, 67, -133).
* All 427 timer checks and 543 falling-block checks matched. The first
  gravity run reported seven early landings. Java was frozen before login
  while the ARM test initially froze after login. With the same stopped
  clock before either player loaded the saved area, all seven landing
  times agreed. The comparison also checked saved velocity and identity,
  anvil impact damage, and removal packets.
* On the seed-34 bridge view the native generator matched all 37,932
  fortress states and 53,919 of 53,940 cells inside the structure bounds.
  Other seeds have larger differences, especially in basalt deltas.
  The 441-column Overworld region matched 99.4498% of occupied cells.
  Mean absolute surface height error was 0.555 blocks, with all 441
  biome columns matching. Only 17 complete block columns were exact.
  Loading 49 columns directly from the reference save matched all 49.

### ARM streaming and timing

The first delivered block states, biomes and heights matched the desktop
Blood build at all 147 positions on the three-dimension route. The
return-trip comparison detected 21 additional water blocks and five
additional lava blocks in the 42 revisited columns. First delivery and
a later simulation state are recorded separately.

A route through 12 cold regions and back touched 1,521 unique chunks.
The server finished with 117 loaded and zero pending. It restored the
edited home chunk, used a median of 3.19 cores between cold stops and
peaked at 249.2 MiB resident memory. Median time to receive a complete
new 117-chunk view was 4.78 seconds. Nine of 1,300 ticks exceeded 50 ms.
The worst was 95.58 ms including 35.48 ms of saving. Lighting took 8.27
of 8.72 seconds spent installing chunks, with a maximum of 67.96 ms for
a single column.

With lava stopped, worker and serial Nether lighting agreed at all
3,612,672 delivered values and 819,200 independently checked interior
positions. The Overworld comparison agreed at 31,309,824 values in
each channel. The latter uses `--before-flow` because an unfrozen run
produced two additional water blocks on return at Y=-21 in chunk (0, 1).
The light bytes matched even in that run.

## ARM64 candidate `a80e52ae0bc8`

Patches 01 through 148 ran on the TV box on a private port. The
Overworld comparison matched 99.4606% of cells occupied by either
generator in a 441-chunk square. Mean absolute height error was 0.5422
blocks. All 441 biome columns and 27 complete block columns matched.
Three additional seeds agreed with Java on the global spawn, including
the two wooded locations that differed on the preceding build.

### Bastions

The four bastion families contributed 99,292 selected structure blocks
and 30 chest positions. All these positions and states matched the
reference in both generation orders and on ARM. The saved comparisons
checked all 37 chest and spawner records across these sites and a basalt
control. All 83 persistent piglins in the four Peaceful worlds matched
the expected equipment, handedness and follow-range draws. This says
nothing about a full survival encounter. The reference and native
servers paired entities with players at different times.

The ordinary preview visit arrived at (154.5, 73, 153.5) facing a
chest. Opening and reopening each chest matched only 22 of 30 Java
inventory payloads. Four paired chests returned their two banks of 27
slots in reverse order from either approach. Debris distribution was
also wrong. These measurements predate patches 149 and 151.

In a separate test of stationary piglins, both servers included
entities at exactly 32 and 48 blocks at requested distances two and
three. After changing the requested distance, the Java capture waited
for a 0.125-block move to update the set. Blood reconciled it with the
window immediately. The comparisons check the final set in both
directions and retain the intermediate observations.

### Continuous flight and lighting

In a frozen 1,521-chunk comparison, the game thread and worker daylight
paths delivered identical terrain and 161,980,416 matching light values
per channel. Both ended at 117 resident chunks, zero pending and 71
restored, including the edit at home. Game-thread lighting time fell
from 7.82 s to 1.18 s. The worst lighting work at (60, -34) fell from
64.10 ms to 27.16 ms. With simulation enabled, worker lighting and
three generation workers, a full cold view took a median 4.78 s and
peak memory was 243.04 MiB. Four of 1,300 ticks exceeded 50 ms.

Continuous flight uses 20 movement packets per second through three
connected legs, crossing negative coordinates with no pause at the
corners. The 117-chunk target changes as the player enters a new chunk.
The missing count includes the new outer edge before a movement is
sent. Each row is a single fresh run on this build.

| Blocks/s | Terrain workers | Moves | Missing in nearest 3×3 | Peak missing in full view | Ticks over 50 ms | Worst tick | Saving in that tick |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 21.75 | 3 | 1,040 | 0 | 20 | 74 / 1,072 | 108.07 ms | 101.39 ms |
| 33.5 | 3 | 677 | 0 | 48 | 67 / 720 | 95.62 ms | 82.92 ms |
| 33.5 | 4 | 677 | 0 | 28 | 85 / 696 | 119.16 ms | 99.69 ms |

No movement correction or stale column was delivered. Each flight
released the old views and recovered its edit on return. An independent
compiler comparison over 147 columns produced identical bytes for all
four runs. Generic ARM64 took 18.917 s and Cortex-A53 took 18.705 s
(medians, order generic, A53, A53, generic). This small 1.12% gain
applies to that generator test.

## Private ARM64 candidate `89761d01f724`

Patches 01 through 137 added Nether fossils, outer End islands and chorus
plants, improved initial herd positions and pointed `/fortress` down the
outgoing bridge. The regular player landed at the same coordinates with
180 degrees of yaw. The earlier stock client screenshot had shown the
closed end of the crossing at zero degrees.

The ARM packets matched the desktop generator in both orders at all 245
positions in five Nether views. All 90 fossil-related states matched
Java. Two distant fortresses still differed at 47 and 1,324 selected
structure cells. In another three seeds, all 441 live columns matched
the desktop server. The combined check failed because the global spawn
heights were 74 instead of 78 and 74 instead of 69 in two forests.
The four End windows, including the central island, had no Java block
or height differences across 196 columns.

### Worker daylight

The Overworld test alternated the order of three pairs on the same
binary. Emitted light ran on workers in both modes. Each comparison
included the opening view, a lamp, removal, two new views and a return.
All 31,309,824 values in each light channel agreed in every pair. With
game ticks frozen, median installation time on the game thread for all
these views fell from 710.0 ms to 101.3 ms.

A separate run at normal speed covered 1,521 unique chunks, using a
four-thread pool with three terrain workers. Worker daylight cut the
time spent applying light on the game thread from 7.91 s to 1.26 s.
Ticks over 50 ms fell from ten to four out of 1,300. Both runs took
about 4.82 seconds to receive the complete new view. The slowest chunk
in each run was (60, -34). Its sky extends down to Y=-20 and it contains
two consecutive all-air sections. This build still used the serial
lighting fallback for that shaft.

The worker count comparison below kept worker daylight enabled and
ran in the order 4, 3, 3, 4 on fresh worlds. Results are medians of
the two run medians, with late ticks counted across both runs. Both LAN
listeners stayed online and were idle at the start.

| Terrain workers | Average CPU cores between stops, median | Complete 117-chunk view | Ticks over 50 ms | Longest tick |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 3.08 | 4.81 s | 9 / 2,601 | 83.29 ms |
| 4 | 3.76 | 4.20 s | 28 / 2,227 | 100.93 ms |

Each normal run ended with 117 resident columns, no pending sends and
the edited home restored. The first frozen long route
retained all 1,521 chunks, so it failed before it could compare light.
The release timer was still tied to simulation time. Patch 143 switches
it to the server frame count. The native regression checks that released
chunks and light storage disappear while the simulation stays stopped.

## Earlier ARM64 candidate `59bfbbde622a`

Patches 01 through 112 include the automatic portal index, corrected
bucket updates, active springs, combat equipment and emitted light on
Overworld workers. This was a **private test build**. The stock client
entered the Nether, walked through the generated exit and returned to
the original frame at (9, 152, 9). A supported End portal worked. Falling
through an unsupported End portal stalled for 30 seconds, then the player
fell into the void. The isolated login could respawn and return to the End.
The older LAN release was retained while this case was investigated.

`tests/beichen_crossing.py` now exercises the moment after respawn, before
the client acknowledges the new position. In that interval three old
falling positions moved the server's view center from (6, 0) to (0, 0)
even though the destination was still (100.5, 49, 0.5). The platform left
the 117-column window. The Java reference kept the platform loaded.
Successful packet decoding alone missed this failure.

### Java and client checks

| Check | Matched / checked |
| --- | ---: |
| View changes, including sizes 2 through 10 | 17 / 17 |
| Registry orders and numeric tag memberships | 34 / 34 and 807 / 807 |
| Block state checks after travel and reload | 70 / 70 |
| Light and sky samples, with lamp and after removal | 605 / 605 twice |
| Placement, inventory and block entities | 356 / 356 |
| Mining, drops and tool wear | 128 / 128 |
| Crafting and furnaces | 145 / 145 |
| Redstone observations and sound cues | 323 / 323 |
| Water, lava and bucket actions | 782 / 782 |
| Animal interactions across two viewers and reconnect | 12 / 12 |
| Shield, armor, damage feedback and item drop groups | 10 / 10 |

The Java codec check decoded 39,044 packets, including 4,160 entity
metadata fields, in 23 traces. Both directions of a negative-coordinate
portal survived a restart without duplicate frames. The initial fluid
sample waited for a new observation of each of the 13 sources. Waiting
only for click acknowledgements had collected one value before the
block change arrived.

The seed-34 generator matched 99.4498% of blocks in the occupied union
across 441 Overworld chunks. The separate stock dimension route matched
99.8018% of occupied blocks in the Nether, 100% in the End and 99.6131%
on return to the Overworld. For all 147 coordinates, first transmissions
matched the desktop Blood generator in both generation orders. The return
check detected 21 newly flowing water cells and five lava cells across
the 42 revisited chunks. See `dimension-initial.json` and
`dimension-columns.json` for these distinct measurements.

### Timing on the four-core box

Each trial visited twelve disjoint views and returned to an edited home.
The first two rows use the earlier executable through patch 108, before
the Overworld worker and scheduling changes. These are single route
runs, each with four scheduler threads. Arrival is the median for the
twelve cold stops. Peak RSS covers the server process. Time between
ticks can exceed the processing time shown here.

| Build | Distance | Unique chunks | Final resident | Median arrival | Median cores | Peak RSS | Ticks over 50 ms | Worst work |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `a1ca` | 2 | 637 | 49 | 2.820 s | 3.02 | 224.6 MiB | 11 / 764 | 87.6 ms |
| `a1ca` | 4 | 1521 | 117 | 4.768 s | 3.15 | 248.9 MiB | 36 / 1280 | 115.8 ms |
| `59bf` | 2 | 637 | 49 | 2.815 s | 3.04 | 226.3 MiB | 1 / 780 | 50.7 ms |
| `59bf` | 4 | 1521 | 117 | 4.823 s | 3.17 | 248.3 MiB | 9 / 1301 | 81.4 ms |

Worker and serial lighting produced the same 31,309,824 values per
channel across six Overworld snapshots, including placing and removing
glowstone and returning home. In the Nether, comparing two uncontrolled
runs found 4,631 differing light values after seven lava updates on one
side. The `--before-flow` run required zero intervening block changes
on both sides. All 3,612,672 block light values then matched. Main-thread
lighting took 604.5 ms with serial propagation and 71.0 ms with workers
over that 49-chunk view. The individual arrival times were 1.998 s and
1.565 s. The controlled and moving captures are kept separately under
`build/beichen/preview-59bf`.

## Earlier ARM64 build `47507b5eee8c`

This build contains patches 01 through 98. The TV box ran native Blood
with the private 26.4.1 runtime data, seed 34 and four scheduler threads.
The main Java comparison passed 17 view changes, all 34 registry orders,
807 tag memberships, 70 block checks and both 605-position lighting
passes. The Java packet readers accepted 28,811 clientbound packets and
checked 3,560 entity metadata fields in 16 captures.

### Nether lighting on four cores

Each row is the median of three trials, with the execution order reversed
in the middle pair. Each trial used a fresh world, one visitor, a server
distance of three and a client request for two. Both modes used the same
ARM64 executable and the same terrain workers. The diagnostic setting
`BAM_SERIAL_LIGHT=1` keeps the original block propagation on the tick
thread. In the default mode, workers prepare light inside each Nether
column. The tick thread reconciles its four edges with live neighbors.

| Light propagation | Arrival | Tick-thread lighting, 49 chunks | Largest batch | Worst tick interval | Peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| Serial | 2.416 s | 880.4 ms | 239.9 ms | 243.5 ms | 183.3 MiB |
| On workers | 1.633 s | 149.1 ms | 43.7 ms | 52.8 ms | 184.2 MiB |

The two paths produced identical section bytes and block light across
49 chunks and 882 light layers in each pair. Each comparison included
the outer padding layers and the 80 subsequent clientbound light updates.
An independent check of the six neighboring levels on the interior
80 by 80 by 128 cells found no discrepancies in Blood. The separate
comparison with Java differed in 191,187 of 3,612,672 delivered light
values. Differences in generated sources, as well as lighting algorithms
and elapsed simulation ticks, can affect that number.

On the two-player route, the largest tick interval was 86.6 ms on one
run and 87.9 ms on a repeat. The corresponding run before moving light
to the workers took 386.3 ms at its longest interval. These are individual
measurements on the same ARM box. They include time between ticks and
can exceed the 50 ms budget even if the simulation itself is fast.

On the long travel test at client distance two, 12 disjoint stops and a
return home covered 637 unique columns. All 13 stops reported 49 loaded
chunks and no pending sends. The test restored an edit made before travel.
The median CPU use between stops was 3.03 cores, with a 223.4 MiB peak
process RSS and a worst tick interval of 94.64 ms. Nine of the 760 ticks
took over 50 ms. This trial includes loading previously unseen terrain.

### Gameplay and terrain

| Comparison against Java | Matched / checked |
| --- | ---: |
| Placement, inventory and block entities | 356 / 356 |
| Mining, harvest and tool wear | 128 / 128 |
| Crafting, furnace, smoker and blast furnace | 145 / 145 |
| Redstone state changes and sound feedback | 323 / 323 |
| Opening four dungeon chests after generation and reload | 4 / 4 |
| Fluid and bucket observations before follow-up fixes | 761 / 782 |

The 441-chunk Overworld area matched 99.4486% of the occupied union.
The seed-34 dimension route matched 99.7086% for the Nether, all 49
End chunks and 99.6103% on return to the Overworld. All biome cells in
these samples matched. The three dimensions also matched the desktop
generator exactly, including heights, in both generation orders. The
figures apply only to the sampled regions.

Both Nether frame orientations and the End platform matched Java's
positions and complete respawn packets. The round trip recovered the
original frame and the client could fall into an unsupported End portal.
The index on disk still missed automatically created exits at this point.
The separate restart check caught that omission. Two other open issues
were cold flat-world jumps and bucket state delivery with frozen ticks.

The original timings and reports are under `build/beichen/preview-4750`.
The `three-pairs` directory holds the six lighting captures and timing
breakdowns. The initial single pair is retained separately.

## Earlier ARM64 build `fb41d512bbb2`

This build contains patches 01 through 84. The Nether and End use the
supplied world settings. This is a different executable and save from
the workshop. A stock client joined the creative world on seed 34, went
through a Nether portal, walked back through it, entered a supported
End portal, and returned by command. These observations used a private
instance of the same ARM binary. The automated tests use separate saves.

| Check | Result |
| --- | --- |
| Java clientbound codecs | 27,057 packets and 3,020 entity fields across 14 traces |
| Registry and commands | 34 registry orders, 807 tags, 17 view changes and 70 block checks matched |
| Lamp on, then removed | All 605 positions matched both light channels in each pass |
| Place blocks and interact | 186 states, 162 inventory checks and eight block entity observations matched |
| Survival mining | 56 states, 54 tool checks and 18 drop observations matched |
| Dungeon contents | Four full inventory packets matched, including saved contents on reopening |
| Workstations | 140 of 145 checks matched. Full inventories and ignition progress differed |
| Portal entry | Both Nether axes and the End platform matched Java positions and dimensions |
| Two simultaneous players | Separate edits at the same coordinates in different worlds survived eviction and restart |

### Generated terrain

The three dimension samples below are 49-chunk live views compared with
the stock Java server. All biome samples matched. The second column counts
exact states where either server generated a non-air block.

| Area | Occupied union | Exact chunks | Mean absolute height difference |
| --- | ---: | ---: | ---: |
| Nether arrival | 99.4771% | 0 | 0.0000 |
| End arrival | 100.0000% | 49 | 0.0000 |
| Overworld return | 99.6244% | 2 | 0.3800 |

The fresh ARM opening matched the desktop generator in all 49 chunks,
including states, biomes and heights. Across 441 desktop chunks generated
in both orders, 99.4367% of the occupied union matched Java and 12 chunks
matched every block. Heights differed by 0.5685 blocks on average. The
separate 49-chunk import from an existing Java save matched every state,
biome and height. The strict comparison between a live return and freshly
generated terrain caught one grass block changing to dirt under oak leaves.
The first and last packets at that coordinate confirm the change.

### Travel and outstanding issues

One fresh two-viewer route generated 125 columns and restored 47. All
100 measured ticks took less than 50 ms, with a maximum of 46.744 ms.
Peak process RSS was 197.7 MiB. On a busier dimension route the longest
interval between ticks reached 384.926 ms, of which 380.245 ms was spent
processing generation work. Tick percentiles cover only the last 64
ticks, so they can miss these pauses.

This release could create a different return exit after the original
Overworld frame unloaded. Players also waited too long between transfers.
Falling through a single unsupported End portal could cancel a transfer.
The later `beichen_passage.py` test covers these cases separately.
Recordings and binary fingerprints are in `build/beichen/preview-fb41`.

## Earlier build `ab70fc2f77ac`

This ARM64 executable contains patches 01 through 54. Its Overworld
uses the data from the supplied 26.4.1 server bundle. This release
still uses the older secondary dimension generator. All tests use seed
34, with the view and simulation distances noted for each run.

| Check | Result |
| --- | --- |
| Opening 49 generated chunks on ARM | 99.4982% of occupied Java states, 99.2584% of the occupied union |
| Same 49 generated by desktop Blood in reverse order | All 4,816,896 states and biome cells, all 12,544 heights identical to ARM |
| 441 generated by desktop Blood in both orders | 99.3332% of occupied Java states, 99.1003% of the union, every biome cell, mean height error 0.5685 blocks |
| Opening 49 loaded from Java save on ARM | Every state, biome and height matched the independent region reader |
| Java dedicated server and isolated ARM route | 17/17 views, 34/34 registry orders, 807/807 tags, 70/70 final block checks |
| Sky and block light | 605/605 positions for both channels with a lamp, then 605/605 for both after removal |
| Packet codec validation on the comparison route | Java decoded 6,179 packets and checked 221 typed entity fields |
| Stock client over SSH | First attempt arrived at the correct spider and zombie room heights and opened a dungeon chest |
| Structure test | Four chests and three spawners matched Java's block states and identities. Each chest's inventory payload matched Java and survived a restart |

The generated sample had zero completely identical columns. The opening
49 are a subset of the desktop region. The separate 98-chunk route had a
mean absolute height error of 0.335 blocks. Opening the four chests gave
19, 13, 20 and 15 occupied slots. The test checked sealed seeds in saved
data, checked that clients could not see the sealed contents in chunk
packets, then compared the item payloads on opening and reopening.
This samples two dungeon rooms and a nearby mineshaft.

### Four-core scheduling

Each row summarizes three interleaved ARM runs on the same release.
The route and settings match the earlier thread-count test below.
The server sent the same view updates and the same first-delivered block
and biome data for 197 unique chunks in every run.

| Terrain tasks | Queue cap | Route | CPU cores during route | Tick p95 | Tick p99 | Peak RSS |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 (default) | 36 | 4.397 s | 2.61 | 28.9 ms | 31.5 ms | 194 MiB |
| 3 | 8 | 4.379 s | 2.59 | 31.0 ms | 42.8 ms | 194 MiB |
| 4 | 8 | 4.244 s | 3.01 | 44.2 ms | 62.9 ms | 197 MiB |

All runs used a four-thread pool. The median time to ready was 7.60 s
for each configuration. The table reports medians of per-run statistics.
The tick percentiles cover the last 64 ticks of each run. The first tick
was the slowest in all nine trials, between 161 and 166 ms. Four terrain
tasks shortened the route by 3.5% and exceeded the 50 ms tick budget at
the 99th percentile in all three trials. The default reserves space for
game and network work. In a separate cold player reload the interval
between ticks exceeded six seconds, outside the short travel benchmark.
Keep this case in the release tests even when the main route is fast.

Local evidence lives under `build/beichen/preview-ab70`, including the
`four-chests` directory, and `build/beichen/benchmark-split-ab70`.

## Earlier ARM64 run

Release `36388b132a92` on the four-core Debian 13 ARM64 box, 1.89 GiB RAM,
no swap. Both LAN listeners were paused. Each trial used a new process,
an empty seed-34 world, protocol 779, compression threshold 512, a
simulation distance of 2 and a server view distance of 4. A single
test player moved at distance 2, expanded to 4 and shrank to 2 before
jumping between positive and negative positions and returning home.
Travel time includes login, the SSH tunnel, client acknowledgements and
network delivery. Startup includes the launcher polling interval.

The four settings each ran three times in interleaved order. Each trial
delivered the same coordinate sets. The first transmissions of 197
distinct columns had identical block and biome hashes across all 12
runs. The active terrain workers shared the thread pool with game
simulation and networking. The default reserved one slot for the game
loop, with at least one terrain task.

| Pool threads | Live terrain tasks | Median ready | Median route | Median CPU cores¹ | Median peak RSS |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | 14.11 s | 9.37 s | 1.07 | 188 MiB |
| 2 | 1 | 10.61 s | 9.28 s | 1.06 | 189 MiB |
| 3 | 2 | 8.85 s | 5.46 s | 1.89 | 192 MiB |
| 4 | 3 | 7.60 s | 4.35 s | 2.56 | 193 MiB |

¹ Median of the per-trial CPU time divided by elapsed time after startup.
Linux counts all threads in the process. Small measurement intervals
include clock quantization and short periods of overlap with I/O tasks.

At four threads, the median of the final 64 ticks' 95th percentiles
was 27.9 ms. These samples cover the end of each run and do not bound
the longest stall. A separate traversal of a complete Java region
decoded 94 existing columns on the workers and generated zero new ones.
The fresh-world travel test checked two players, edit visibility, an
unload and two clean restarts. A separate stock client joined under
isolated software rendering and flew across the coast. The renderer
is for functional tests only.

### Comparing the earlier run with Java

- A loopback 26.4.1 Java server supplied the comparison recording.
  The ARM build matched 17 of 17 client view changes, 34 registry
  orders, 807 tags, and all 70 block checks after 42 creative actions.
  The block and sky light checks matched at 605 positions after placing
  a lamp and again after removing it. Java codecs read 6,577 packets
  and 425 typed entity fields from this comparison.
- The same 98 spawn and travel chunks matched at every biome cell.
  Absolute surface height error averaged 0.335 blocks. The 49 opening
  columns of the fresh ARM world matched 99.34% of Java's occupied
  block states. Counting extra native blocks reduced this to 98.95%.
  No whole generated column was identical.
- The desktop generator reproduced all 4,816,896 block states and
  biome IDs and 12,544 surface heights received from the ARM server
  when asked for the same 49 coordinates in reverse order.
- A separate run reading saved Java terrain matched every block and
  biome in all 49 opening chunks. This checks the storage path only.

## Interpreting the reports

Use the executable SHA-256 in each report to identify the exact build.
The local evidence for the earlier run is under
`build/beichen/preview-3638` and
`build/beichen/benchmark-stream-3638/summary.json`. Files under
`build` are private test outputs and need to be regenerated on another
machine. Keep raw traces, derived data and worlds out of distribution.

The new-generation comparison counts Java cells containing anything
other than air, cave air or void air. It requires the exact numeric
block state, including all properties. The occupied union also counts
extra blocks where only the native world is occupied. The all-cell
percentage includes large volumes of empty sky and can overstate
agreement. Biome cells, heights, block entities, commands, physics,
lighting and stored data each need separate checks.

These measurements apply to the executable above. Later work on
structures, loot and other dimensions must be verified on its own
release before being described as live.
