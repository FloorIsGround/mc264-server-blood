# Java and BAM save exchange in 26.4.1

## Observed behavior

The [exchange test](../tests/bam_save_bridge.py) uses one newly generated
seed-34 world for three cold launches. It starts with Java or BAM, switches
to the other server to inspect and edit the same data, then returns to the
first server. Each launch ends with a clean shutdown. The test also decodes
the player file, entity region, terrain region and global save records between
launches. It never accepts a live world directory as input.

Both orders passed on AMD64 with `8164c6e`. The TV box completed the
BAM-first order on that release and the Java-first order on `ebafb57`.
The cross-machine tests copied only the disposable world while both writers
were stopped. The native TV box used four workers, view 8 and simulation 3.
The Java and AMD64 instances used view and simulation 3.

| Data | Checks in the exchange |
| --- | --- |
| Generation | Data version 5141, seed, presence of all three dimension definitions, enabled and disabled data packs, spawn, difficulty and world mode |
| Player | All nine hotbar positions, all four armor slots, offhand, selected slot, Ender chest, position, rotation, respawn, XP, health, food, saturation, active Speed and Creative flight |
| Local state | An edited chest in a negative region, a persistent tagged cow and its identity, a newly placed gold block, biome section count and structure field names |
| Live rules | Mob spawning, keep inventory, random tick speed and command forks |

The first operator sets Normal. Both dedicated servers apply the configured
Peaceful profile when the world reopens. The test asserts this transition
as well as the expected changes to the loadout, selected slot, flight and
chest. It rejects unplanned changes to the surveyed fields. Empty slots and
timers elsewhere in the world can change for normal gameplay reasons.

## Three dimensions at the same coordinates

The [dimension exchange](../tests/bam_dimension_exchange.py) repeats the three
launches in both orders at one negative-region coordinate. Every launch
enters the Nether, End and Overworld. Each contains a different marker
block and a barrel holding a different item and count. The second server
edits all three barrels. After every shutdown an independent Anvil reader
compares the actual block and the exact slot, item and count. Each next
server also has to serve the same results over the wire.

Both writer orders passed for AMD64 and for the four-worker TV box on the
engine at `8f1486c`. The first test reader assumed an Overworld section
origin everywhere. Decoding the Nether and End from y=0 and waiting for
the complete chunk window before the next teleport resolved the apparent
mismatch. The saved region records had the correct markers throughout.
This test covers distinct blocks and block entities in three dimensions.
Player portal placement, POIs, pending ticks and late-game world state
have separate acceptance criteria.

## Fixes and migration boundaries

* The old player writer assigned armor to hotbar slots 4 through 7 and
  wrote the offhand to slot 40. The new [player codec](../engine/pkg/xb_server/player_storage.blood)
  writes 0 through 35 in `Inventory` and uses named entries in `equipment`.
  The in-memory and disk readers share the same logic. An additional local
  test fills all 36 main inventory and hotbar slots with distinct counts,
  clears equipment, and confirms the original contents cannot return.
* Early saves can contain two entries for the same hotbar slot. The old
  writer emitted armor first. The reader can keep both entries when it
  sees this collision. A single ambiguous item stays in the hotbar. Nothing
  can reconstruct a stack that was already discarded and saved over.
  Legacy inline equipment is still understood.
* A seed-only generator record made Java reject a new BAM world. The
  [generator writer](../engine/pkg/xb_anvil/saved_generators.blood) supplies
  the missing dimension definitions. Existing custom maps stay intact.
  The classic flat preset has a separate storage test. The exchange uses
  the normal generator.
* Both encoders write the standard empty structure containers for a new
  column and preserve an existing structures compound. This addresses its
  disk representation. Complete structure starts, references and generation
  for every structure remain separate work.

## Why the first ARM64 import timed out

One Java world had 329 region slots in the startup window. There were
132 complete columns and 50 ready for lighting. The remaining 147 were
56 biome, 58 terrain and 33 structure-start records. These counts describe
a sample. The exact split can vary with the timing of Java's save.

The old loader skipped every occupied slot during parallel preparation
and synchronously generated missing terrain at install time. It reached
the test's 100 s limit before accepting clients. The
[updated loader](../engine/pkg/xb_server/spawn_records.blood) uses bounded
groups and classifies records before ordering the parallel generation work.
Decode errors still go through the existing retry and save-protection path.
A fixture crosses a region boundary and checks 30 records, including
retention of an extension field in each structure record.

The new Java-first ARM64 run reached the ready signal in **15.10 s**.
The process had used 31.66 CPU seconds in 14.73 wall seconds at the first
sample, with four active threads doing most of the work. The server
preserved the edited world on return to Java. The first run is censored at
100 s, so it provides a lower bound for the improvement.

## Reproduction

Use the [local reference setup](reference.md), a matching executable and
the staged ARM64 release. Run one exchange at a time.

```sh
set -eu
run=$(mktemp -d build/exchange-check.XXXXXXXX)
for first in java bam
do
    python3 -B tests/bam_save_bridge.py "$run/$first-amd64.json" --first "$first" --exe build/bam-amd64
    python3 -B tests/bam_save_bridge.py "$run/$first-arm64.json" --first "$first" --exe build/bam-arm64 --host "$BAM_BOX"
    python3 -B tests/bam_dimension_exchange.py "$run/realms-$first-amd64.json" --first "$first" --exe build/bam-amd64
    python3 -B tests/bam_dimension_exchange.py "$run/realms-$first-arm64.json" --first "$first" --exe build/bam-arm64 --host "$BAM_BOX"
done
```

This is a round trip of selected state in a disposable world. It does not
establish that an arbitrary mature world, unknown data pack or earlier game
version can safely be migrated. The LAN playtest remains a test world.
