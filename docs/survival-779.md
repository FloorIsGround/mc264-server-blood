# Survival, damage and operator queries in 26.4.1

Blood 0.0.26, protocol 779, source `44d2b9d`. This run repeated
the [434 rule and crafting observations](rules-779.md) and added
156 more on each native target. The TV test used the four-core ARM64
box at 1.8 GHz, view 8 and simulation 3. Results are normalized fields
from controlled sessions with a protocol client. Each row can include
several assertions, and the cases overlap.

| Comparison with the supplied dedicated server | Matched per target | Scope |
| --- | ---: | --- |
| [Survival](../tests/bam_journey.py) | 15 | Three logs to table, wooden pickaxe, eight stone blocks, furnace, hunting, cooking, hunger, eating, death, respawn, pickup, reconnect, restart and world edits |
| [Typed damage](../tests/bam_damage_types.py) | 91 | One unarmored hit for each of 51 sources, selected rule toggles, Fire Resistance, Creative, chestplate mitigation and cumulative wear |
| [Contact](../tests/bam_contacts.py) | 17 | Physical contact, short versus sustained exposure, campfires, soul variants, Frost Walker, sneaking, magma, lava and a harmless bush |
| [Portals and pearls](../tests/bam_gate_rules.py) | 14 | Timed entry, disabled entry, escape, immediate transfer, a second connection following a pearl, death and owner respawn |
| [Snow and command kills](../tests/bam_snow_drops.py) | 10 | Saved settings, precipitation over four starting depths, caps of 0, 1, 2 and 8, and drop switches |
| [Inspector](../tests/bam_tag_queries.py) | 9 | Operator and guest, request IDs, player, cow, missing entity, air, stone, occupied, edited and removed chest |

## Results and limits

* **S01.** The course uses a prepared platform and controlled conditions.
  The player mines and crafts through the protocol. The test checks inventory
  and durability at milestones, including after a restart. It caught a forced
  respawn at the integer floor instead of 0.1 blocks above it. The recovery
  sweep crosses the drop area to allow for random scatter. A stock client
  starting in a fresh unprepared world is still an open check.
* **K02.** In the earlier build, 18 of 91 typed observations matched.
  Some failures shared one cause, such as a generic ID in the hit packet.
  The new comparison checks the actual damage event and health. It does
  not cover all combinations of armor, shields, resistance or enchantments.
  Direct contact tests separately exposed fire that ignited immediately and
  lit campfires that set players alight. Ignition now requires sustained fire
  contact. Lava remains immediate.
* **R01 and R03.** A command-killed cow produced drops under `mob_drops`
  and no player XP in all four combinations with `entity_drops`. The snow
  test checks which layers can increase and enforces their upper limit.
  Individual precipitation rolls are random.
* **R05.** The owner and the observer see the same survival or disappearance
  of each tested pearl. The delay checks use transition windows to allow
  transport and world load time. The cases exercise Creative and Survival,
  both directions, disabling entry and a zero delay. Complex mounts,
  portal search and collision-free exits need separate tests.
* **A17.** Query results use the same transaction ID. Operators can inspect
  current state while unauthorized requests go unanswered. The probe
  distinguishes an absent entity from an empty block position. It checks
  selected fields. Debug subscriptions and dialogs have separate protocols.

## ARM64 regression checks

The [mixed land arena](../tests/bam_mob_load.py) ran on Normal with one
moving Survival client and a mix of spiders, cave spiders, vexes, villagers,
zombies and skeletons. Each leg lasted 400 ticks at view 8 and simulation 3.

| Mobs | TPS | p95 work | Maximum work | Maximum interval between starts |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 20.00 | 12.13 ms | 28.21 ms | 51.38 ms |
| 32 | 20.00 | 12.24 ms | 24.96 ms | 50.59 ms |
| 64 | 20.00 | 10.71 ms | 28.16 ms | 50.57 ms |

No measured tick used 50 ms of work. Setup still had a 4.24 s interval at
age 69 before the arena was ready at 120. Peak RSS was 294.67 MiB and peak
temperature was 59.6 °C. All 375 staged images saved without a reported
failure. The separate [event test](../tests/bam_entity_events.py) saw both
death sequences, two explosions and all 149 crater cells change before
rejoining. The persisted air matched every live cell.

The binaries for this comparison have the following SHA-256 values.

* ARM64 `37bc0f2d5877c3efabb64531cffe37cd9ce953246214ef4764ee12df1732c85c`
* AMD64 `805d5024b2297653d7ce981aa558063ac2eec10bac61a615b51b05fb1be450d0`

## Reproduction

Follow the [rule test prerequisites](rules-779.md#reproduce). Use fresh
paths and a matching staged ARM64 executable. The TV suite uses disposable
worlds and an isolated listener, separate from the LAN save.

```sh
set -eu
run=$(mktemp -d build/survival-check.XXXXXXXX)
for name in damage_types contacts gate_rules snow_drops journey tag_queries
do
    probe=tests/bam_$name.py
    python3 -B "$probe" "$run/$name-java.json" --reference
    python3 -B "$probe" "$run/$name-amd64.json" --exe build/bam-amd64 --against "$run/$name-java.json"
    python3 -B "$probe" "$run/$name-arm64.json" --exe build/bam-arm64 --host "$BAM_BOX" --distance 8 --against "$run/$name-java.json"
done
```

The combined result was **590/590 on ARM64 and 590/590 on AMD64**.
These are fixture matches. They do not estimate overall server parity.
