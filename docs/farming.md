# Cultivation

## Try a small garden

Use a fresh test world or choose empty space in an existing build. The
commands below use the spawn surface in the default world. They replace
two ground blocks on opposite sides of a chunk boundary.

```text
/time set noon
/setblock 0 64 2 oak_slab[type=bottom,waterlogged=true]
/setblock -1 64 2 farmland
/give wheat
```

Wait for the farmland to darken, then use the selected seeds on its top
face. With open sky the first stage should appear after about five seconds
at 20 ticks per second. Anyone watching the plot receives the same state
changes. To see the last stage quickly, use
`/setblock -1 65 2 wheat[age=6]`.

For a tree, leave a clear five-by-five area at least seven blocks high,
stand to one side and try the following.

```text
/setblock 4 64 4 dirt
/setblock 4 65 4 oak_sapling[stage=1]
```

The sapling attempts to grow in about ten seconds. An obstructed sapling
stays in place and retries while the plot remains active.

## Growth rules

* Farmland at the same height as water, or one block lower, reaches
  moisture 7 if both horizontal offsets are at most four. Flowing water
  and waterlogged blocks count. Soil loses one moisture level per check
  without irrigation. A missing neighboring column delays drying. Dry
  farmland remains available for planting.
* Wheat, carrots, potatoes, beetroots, torchflowers, pumpkin stems and
  melon stems require farmland. Moist soil gives three times the progress
  of dry soil. A mature stem can produce fruit in an adjacent clear cell
  above dirt, grass or farmland. Harvesting the fruit lets its stem return
  to the unattached state and bear fruit again.
* Sweet berry bushes and saplings use the existing support checks.
  Nether wart grows on soul sand without requiring light. Other plants
  need daylight with enough light passing through the blocks overhead,
  or a neighboring block emitting at least light level 10.
* Oak, spruce, birch, jungle, acacia, cherry and poplar saplings advance
  through two stages. The server builds a compact crown using matching
  leaves and logs. A sapling can grow across a chunk edge when the full
  footprint is within simulation range and visible.

A tree or fruit may occupy only clear, unedited air beyond its root.
The server checks every destination, player collision, world bounds,
spawn protection and edit capacity before publishing changes. It preserves
deliberately dug spaces, structures, plants and fluids. The growth model
does not include bonemeal, hoe use, item drops, leaf decay, giant trees,
rain or a full light simulation.

## Scheduling and storage

Worker threads index eligible plant states as they replay the existing
sparse edits. New placements update the same index. Untouched native
and imported terrain never enters the index. No background search,
additional column load, eviction pin or separate save file is needed.

A plot advances only while a player has received its column and remains
within the simulation radius advertised at login, up to five chunks.
Additional players cannot accelerate a plot. Each simulation tick visits
up to eight indexed columns, checks one cell in each and permits at most
one tree expansion. A cell waits at least 20 visits to its column between
checks. Large gardens and busy worlds can therefore progress more slowly.

Crop stages, soil moisture, sapling stages, trees and fruit persist as
ordinary edits. The server restores the index when a saved column loads.
Partial progress toward the next stage restarts on reload. Time spent
outside simulation range or disconnected does not accumulate growth.

## Checks

Run `scripts/workshop-blood test farming_tests.blood --engine native` for the
state, timing, boundary, safety and persistence checks. On a fresh
disposable loopback instance, run
`python3 -B tests/farming.py 127.0.0.1 PORT` for two-player planting,
irrigation, growth, eviction, reload and maturation.
