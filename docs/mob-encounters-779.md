# Mob behavior and active AI cost in Java Edition 26.4.1

## Method

A protocol 779 client visited disposable seed-34 worlds on the supplied
official Java server and on native ARM64. View distance was 8 and
simulation distance was 3. Hostile trials switched the player to Survival
with Resistance V, disabled natural spawns and used Normal difficulty.
The regular playtest remained on Creative and Peaceful. It was not used
as the arena.

The [encounter probe](../tests/bam_mob_encounters.py) follows one actor
on an elevated obsidian floor. It records client-visible positions,
swing packets, arrows attributed to the shooter, priming sounds and
explosions. The player stays at a fixed coordinate. The measured times
are relative to the spawn packet on that connection. Java used loopback.
ARM64 used a private SSH tunnel, so network delay, tracking intervals,
random targeting and the position of the first update can affect timing.

The trial list deliberately includes problems found during inspection.
The [outcome checks](../tests/bam_mob_report.py) were written after the
first Java and baseline recordings, before scoring a new binary. The checks
test the following decisions.

- Creepers start 12 or 2 blocks away, enter a radius of three blocks,
  prime once and explode once. A five-block-high wall blocks the attack.
- A zombie and a nighttime spider close to within two blocks and swing.
  A spider under open daytime sky does not swing.
- Bow-equipped skeletons, strays and bogged close by at least one block,
  move sideways at least one block and fire. A close skeleton also moves
  back beyond its initial range by at least one block. A wall prevents
  a shot.
- Size-two slimes and magma cubes jump and land. The client must observe
  a peak within 0.15 blocks of the Java peak, allowing for skipped frames.

A successful outcome does not require the same path or time of attack.
It does not certify every AI state, damage calculation, loot drop or
species. The previous server needed its summoned magma cube in a second
world because a summoned slime survived switching to Peaceful. The
new trials require the previous mob to disappear before continuing.

## Observed behavior

The official 26.4.1 server passed 26 of 26 trials. The original
`1c4a647ab60c` build passed five of 13. The revised `0af7eb8afba3`
build passed 26 of 26. See the [per-trial measurements](mob-encounters-779.csv).
Each reference and revised encounter ran twice. The original comparison
used one recorded trial per case. The old server had five successes
including the two wall cases, the daylight spider, the zombie and the
close creeper.

| Observation | Java | Original BAM | Revised BAM |
| --- | ---: | ---: | ---: |
| Closest distance for a creeper starting at 12 blocks | 2.64 | 12.00 | 2.78 |
| Time until that creeper primed | 4.45 to 4.50 s | No prime | 3.40 to 4.98 s |
| Nighttime spider first swing | 2.95 to 3.45 s | No swing | 1.97 to 2.17 s |
| Zombie first swing | 5.60 to 5.65 s | 4.80 s | 4.70 to 4.79 s |
| Closest distance for a skeleton starting at 12 blocks | 7.48 to 7.50 | 12.00 | 7.49 to 8.10 |
| Slime peak height | 1.252 | 0 | 1.252 |
| Magma cube peak height | 2.517 | 0 | 2.517 |

Distance and height are in blocks. Archers move while drawing, then
strafe and sometimes switch direction. The revised intervals between
arrows were about three seconds for skeletons and strays, and 4.5
seconds for bogged. Java showed the same cadence. The exact time to
acquire a target, the side chosen and the path still vary.

The [creeper controller](../engine/pkg/xb_mobs/creeper_pursuit.blood)
keeps pursuit separate from the seven-block fuse cancellation threshold.
[Archer steering](../engine/pkg/xb_mobs/bow_motion.blood) tracks consecutive
visible ticks and checks support before strafing. The [hop controller](../engine/pkg/xb_mobs/cube_motion.blood)
shares launch timing between natural mobs and [summoned cubes](../engine/pkg/xb_server/cube_travel.blood).
Spiders can leap at a visible target and climb against a wall. The
daytime check uses sky exposure as an approximation of lighting.

Slimes got closer in five seconds than either Java trial, reaching
about 0.79 blocks versus 1.73 to 2.97. Magma cubes ranged from 2.99 to
5.96 blocks versus 5.67 to 5.90. The spider leapt in one of two trials
on each server. BAM's spider and zombie attacked earlier. Broader checks
of detection timing, real light levels, obstacles and navigation with
moving targets are still needed. Two trials cannot characterize the
full distribution of random behavior.

## Farm animals

A Survival player held the correct food seven blocks from one animal
on an open floor. Both Java and the new build attracted all four species
to within three blocks in both trials. The old build also passed all
four once. Closest horizontal distances differed by at most 0.11 blocks
in these runs. These checks do not cover breeding, fences or temptation
across complex terrain.

| Animal | Food | Java time to within three blocks | Revised BAM time |
| --- | --- | ---: | ---: |
| Cow | Wheat | 1.64 to 1.65 s | 1.57 to 1.66 s |
| Sheep | Wheat | 1.65 s | 1.47 to 1.57 s |
| Pig | Carrot | 1.20 s | 1.07 to 1.17 s |
| Chicken | Wheat seeds | 1.65 s | 1.57 to 1.62 s |

## TV box load

The [load probe](../tests/bam_mob_load.py) ran the 1.8 GHz box with
four workers, view 8 and simulation 3. A single Survival client ran a
five-block-radius circle inside a prepared arena. Each group contained
three zombies per skeleton. We disabled other natural spawns, enclosed
the arena and used invulnerability tags and Resistance to limit losses.
An earlier unenclosed repeat lost a participant and was excluded. Both
versions below completed the enclosed test with every participant present.

| Active mobs | TPS | Old p95 work | New p95 work | New max work | New arrows / swings |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 20.00 | 12.01 ms | 13.22 ms | 37.70 ms | 27 / 5 |
| 32 | 20.00 | 8.45 ms | 7.30 ms | 33.60 ms | 53 / 11 |
| 64 | 20.00 | 15.02 ms | 11.85 ms | 27.57 ms | 100 / 43 |

Each leg used 400 server ticks matched to game clock packets. All
participants sent position updates on the new build. No tick in the
three legs exceeded 50 ms of work. Tick starts were not perfectly
uniform. The longest start-to-start interval within a leg was 56.33 ms.
The full session averaged 18.88 TPS, including a 4.39-second gap at
game age 69, before the arena was ready at age 120 and the first measured
leg at age 200. This measurement localizes the gap to setup. It does not
establish its cause. The comparable old run also had a 4.39-second gap.

The process peaked at 289.63 MiB resident and the box reached 60.9 °C.
In the 64-mob leg the new server sent 8,362 mob position updates versus
19,581 before, a 57.3% reduction. Total compressed client traffic fell
from 1,559,624 to 1,276,298 bytes, including unrelated packets. Previously,
movement updates used breeding age, which stays zero in adult mobs. The
server now staggers updates by entity ID and follows the type interval
using the tick clock. The tests establish performance for these short,
single-player encounters. They do not establish capacity during rapid
world generation, large farms, or long multiplayer sessions.

## Reproduce

Use the prepared 26.4.1 [reference setup](reference.md), the private
runtime and a staged ARM64 binary. Set `BOX` to the SSH destination
and `exe` to the matching local executable. Keep the server data,
private traces and world saves outside Git.

```bash
set -eu
umask 077
d=$(mktemp -d build/mobs-check.XXXXXXXX)
python3 -B tests/bam_mob_encounters.py "$d/java.json" --reference --repeat 2
python3 -B tests/bam_mob_encounters.py "$d/arm.json" --host "$BOX" --exe "$exe" --repeat 2
python3 -B tests/bam_mob_encounters.py "$d/food-java.json" --farm --reference --repeat 2
python3 -B tests/bam_mob_encounters.py "$d/food-arm.json" --farm --host "$BOX" --exe "$exe" --repeat 2
python3 -B tests/bam_mob_load.py "$d/load.json" --host "$BOX" --exe "$exe"
```

For the earlier server set `old` to its staged binary on the workstation.
Run the slime last in the first world.

```bash
python3 -B tests/bam_mob_encounters.py "$d/before.json" --host "$BOX" --exe "$old" \
    --case creeper_far --case creeper_close --case creeper_wall --case zombie_open \
    --case spider_night --case spider_day --case skeleton_far --case skeleton_close \
    --case skeleton_wall --case stray_open --case bogged_open --case slime_open
python3 -B tests/bam_mob_encounters.py "$d/magma.json" --host "$BOX" --exe "$old" --case magma_open
python3 -B tests/bam_mob_report.py --reference "$d/java.json" --before "$d/before.json" "$d/magma.json" \
    --after "$d/arm.json" --output "$d/result.csv" --check
python3 -B tests/bam_mob_load.py "$d/load-before.json" --host "$BOX" --exe "$old"
```

The report writes all attempts before checking outcomes. A missed
decision should be reviewed alongside the time window and the path
in the raw data.
