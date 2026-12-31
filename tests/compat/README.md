# Protocol 779 compatibility check

Run on the development workstation with JDK 25, Bash, GNU coreutils and
`unzip`. The optional check uses the official 26.4.1 Java server bundle as
a test library. Supply the original bundle at `.tools/protocol/server.jar`
or set `SERVER_JAR` to its path. The script checks its SHA-256 before
extracting the version and libraries in a temporary folder under
`.tools/compat/`. No server is launched and the native server has no Java
runtime dependency.

## BAM tests

The [specialist trials](../../docs/specialists-779.md#reproduce) compare
spiders, villagers, flying and aquatic mobs. The separate crowd profiles
report packet activity and server tick times for 16, 32 and 64 actors.

The [navigation trials](../../docs/navigation-779.md#reproduce) check
ground routes against Java in 14 obstacle courses. The crowd test includes
walls with a sight line and a moving Survival player.

The [active mob tests](../../docs/mob-encounters-779.md#reproduce) compare
client-visible paths, attack signals and passive food following with the
26.4.1 server. The separate load test records server tick times on ARM64.

`scripts/check effects` reads the 41 effect types and all 48 potion
definitions from the local bundle using [EffectCheck.java](EffectCheck.java).
The Blood test compares names, registry IDs, colors, instant flags and
base potion strengths and durations. Only the private Java jar is used.
The CLI keeps the generated report in the ignored build directory during
the run. The [world comparison](../../docs/worldgen-parity.md) has the
generation commands and score definitions.

`scripts/check gameplay` includes the registry check and runs the native
protocol 779 scenarios in `xb_server`. It sets the runtime path, prepares a
new Java effect report and disables cached test verdicts. Tests exercise
the placement matrix, tracking, equipment, combat, movement and persistence.
For the optional animal census, use
`python3 -B tests/beichen_population.py` with the
[stopped seed-34 reference](../../docs/reference.md). Without the saved
region fixture the standalone population probe returns early.

To decode the native entity test with the Java packet codecs, use a
new absolute output path. The optional entity schema verifies metadata
types when the full report is present.

```bash
mkdir -p build
XBEICHEN_ENTITY_TRACE="$PWD/build/entity-spawns.txt" scripts/check gameplay
tests/compat/check.sh --traces build/entity-spawns.txt
```

For the following protocol checks, use the project root, an accepted
reference EULA and the private data prepared by `scripts/data`.
The Java recordings launch a separate, disposable loopback server.
The ARM checks use SSH to a private candidate with its own files.
Only an isolated synthetic player receives test permissions. Set `BOX`
to the SSH host. Pick a new directory each time.

```bash
d=build/combat-779
mkdir "$d"
exe=build/bam-arm64
python3 -B tests/bam_detection.py --reference --output "$d/visibility-java.json" --check
python3 -B tests/bam_detection.py --host "$BOX" --exe "$exe" --output "$d/visibility-arm.json" --check
python3 -B tests/bam_archery.py --reference --check "$d/bow-java.json"
python3 -B tests/bam_archery.py --host "$BOX" --exe "$exe" --against "$d/bow-java.json" "$d/bow-arm.json"
python3 -B tests/bam_splash.py --reference --use-item "$d/splash-java.json"
python3 -B tests/bam_splash.py --host "$BOX" --exe "$exe" --use-item --against "$d/splash-java.json" "$d/splash-arm.json"
python3 -B tests/bam_vitals.py --reference "$d/vitals-java.json"
python3 -B tests/bam_vitals.py --host "$BOX" --exe "$exe" --against "$d/vitals-java.json" "$d/vitals-arm.json"
```

The first scenario changes armor, disguise, visibility and distance
before a skeleton acquires its target. The second observes real arrow
spawns, ownership, impact sources, effects, burning and colors. It allows
random spread. The third uses 13 controlled impacts, a client throw and
two aquatic commands. The last follows health and magic damage events
through five poisoning sequences, including immunity, Resistance and
absorption. All tests run with assertions enabled.

### Enchanting and brewing

From the project root, build the native probe against the same source
as the server. The following tests use the supplied Java library locally
and an isolated Blood process. They never require the playtest server to
stop. The default runtime can be overridden with `--runtime`.

```bash
scripts/build amd64 probe
d=build/recipes-779
mkdir "$d"
python3 -B tests/bam_enchantments.py --check "$d/enchant-amd64.json"
python3 -B tests/bam_brewing.py --check "$d/brew-amd64.json"
```

With an ARM64 SSH destination set in `BOX`, repeat on the hardware.
The driver checks the probe hash and uses a private temporary directory
on the box. It transfers test inputs and compares actual output bytes
decoded into the same records as the desktop probe.

```bash
scripts/build arm64 probe
python3 -B tests/bam_enchantments.py --host "$BOX" --check "$d/enchant-arm64.json"
python3 -B tests/bam_brewing.py --host "$BOX" --check "$d/brew-arm64.json"
```

- [EnchantCheck.java](EnchantCheck.java) reads the 43 enchantments and
  1,686 items. It evaluates each ordered enchantment pair, item eligibility,
  level 1 through 50 choices for each of 77 enchantable items, and all
  three table buttons for eight signed player seeds and seven bookshelf
  counts. The 1,609 other items get a disabled-table check. Shelf counts
  include 24 to exercise the power cap. Valid shelf positions use an
  unobstructed path. The test compares complete selections in order,
  displayed clues and costs. The native side uses the same registry and
  selection functions as the server.
- [BrewCheck.java](BrewCheck.java) decodes the 292 bundled recipes,
  applies the Java reagent predicates to every item and checks each
  mixture with the Java match and assembly methods. Each of 48 potions
  in regular, splash and lingering bottles is tested with 22 ingredients.
  The Blood stand uses one unit of normal fuel. Its first tick, last
  pre-completion tick and result are checked against the expected nominal
  duration, input, output and remaining ingredient. This is a recipe
  comparison with native tick checks. It excludes altered fuel speeds,
  custom components, automation and the client menu.

The Java helpers can also be run independently with
`tests/compat/check.sh --enchantments` or `--brewing`. Keep raw records
in the private build directory. Reruns require a fresh output filename.

### Movement, strongholds and daylight

These tests use the same prerequisites and output directory as above.
Run one disposable server at a time.

```bash
python3 -B tests/beichen_effects.py --java --drink --refresh --reference "$d/move-java.json"
python3 -B tests/beichen_effects.py --host "$BOX" --exe "$exe" --drink --refresh \
    --reference "$d/move-java.json" --output "$d/move-arm.json"
python3 -B tests/beichen_eye_spy.py "$d/stronghold-java.json"
python3 -B tests/beichen_eye_spy.py --arm "$BOX" --exe "$exe" "$d/stronghold-arm.json"
python3 -B tests/beichen_skylight.py --host "$BOX" --exe "$exe" "$d/river.sky"
tests/compat/check.sh --skylight "$d/river.sky"
```

The movement recording checks the attributes sent to the player at
bottle use, expiry, milk, sprint start and stop, effect replacement and
two reconnects. The location check visits a false positive, passes above
a stronghold and then enters two rooms. Progress should change once.

The daylight capture flies through chunk (-90, 48) on seed 34, raises
view distance to eight, visits the hills, shrinks the view and reloads
the river. To test existing terrain, give the capture script
`--region /private/copy/r.-3.1.mca` from a stopped seed-34 save. The
script copies only that region into a new, disposable world. Keep the
private copy and packet data outside source control.

[SkyCheck.java](SkyCheck.java) replays section visibility, height changes
and sky packets through the local Java light engine. It samples the air
above the highest block after processing updates in groups of 1, 16 and
4,096. Any unlit surface, empty checkpoint or unfinished capture fails.
To verify the test can catch the old bug, make a separate capture with
`--drop-bright`. The replay should fail on the river route. This test
covers the top surface, leaving colored light, cave lighting and other
client mods outside its scope.

## Workshop protocol recordings

From the project root, record against a **disposable** instance on port
25575, then pass the file to the checker. The protocol test edits blocks.

```sh
python3 tests/protocol.py 127.0.0.1 25575 --trace build/trace.txt
tests/compat/check.sh build/trace.txt
```

Each line has a protocol state (`status`, `login`, `configuration` or
`play`), a single space, then hex for one decoded frame. Include the
packet ID and payload. Strip length, compression and encryption first.
For example, this minimal trace checks a status pong.

```text
status 010000000000000001
```

Include the registry stream and finish configuration before the first play
packet. Include the play login before chunk data. Keep each connection's
configuration together and use synthetic test profiles.

The script runs the official clientbound codec for every recorded packet.
An unrecognized state, unknown ID, decode exception or unconsumed bytes
fails the check. It also loads the transmitted registries against the local
core pack, resolves tags and binds default item components. For chunks, it
reads all sections, recalculates non-air and fluid counts, checks the supplied
heightmaps against the decoded blocks and validates light masks and array
lengths. The final counts show which packets were exercised.

This tests the recorded bytes. It does not check TCP framing, protocol
timing, client rendering, lighting quality or general gameplay behavior.

The trace reader also checks the player arm serializer. For broader
metadata type checks use the local protocol 779 report created by
`tests/beichen_registry.py`, or set `ENTITY_DATA` to the corresponding
`entity_data.json`. The reader matches metadata slots against each
tracked entity's complete class hierarchy. The summary separately
counts metadata packets without a corresponding spawn or login in
the trace. Those packets receive only the outer codec checks.

For multiple captures, initialize the official registry once and reset
session state between traces. This command checks the actual server
packets from both scenarios.

```sh
tests/compat/check.sh --traces build/beichen/{dimensions-arm64,placements-arm64}.txt
```

Four additional fixture commands use the same checked bundle. Each
command can run without a network connection or server process.

| Command | What it measures |
| --- | --- |
| `tests/compat/check.sh --glowstone` | Random draws, size and occupied positions for eight synthetic growth patterns |
| `tests/compat/check.sh --origins` | Climate-selected global origin before the local dry-ground search on 24 seeds |
| `tests/compat/check.sh --climate` | Biome ties in four noise columns through the Java section initializer |
| `tests/compat/check.sh --cover` | Light transmission above grass, upper collision faces and empty fluid states across the full registry |

For an encoder fixture, pass a second file to compare every decoded block
and biome with its source data.

```sh
tests/compat/check.sh build/trace.txt build/columns.bin
```

Write one binary record per chunk packet in trace order. For the
overworld, each record has 98,304 local block palette bytes followed by
1,536 biome IDs, one per 4 by 4 by 4 region. Both arrays are bottom-up,
with X varying fastest, then Z, then Y. Omit all lengths and coordinates.
The checker compares all 4,096 blocks and all 4,096 expanded biome values
for each section. It rejects missing and leftover reference data.

## Tree placement

Use `tests/compat/check.sh --trees` with the verified private bundle. The
[tree comparison guide](../../docs/lab.md#replaying-the-tree-cases)
describes the paired native probe, its fixed site and the separate check
of two forest areas on ARM64.

## Fortress controls

`tests/compat/check.sh --fortress` creates 150 independently seeded
fortress plans, covering signed grid cells in six worlds. It reports
ordered fingerprints of every piece type, depth, orientation, bounding
box and turn or broken-end roll. A synthetic world receives the static
writes for each orientation. The compact output in
`build/beichen/fortress-pieces.json` is private runtime data from the
operator's own bundle. The default installation verifies this file
before adding it to the runtime. Keep that data out of source control.

Fresh-world checks use `tests/beichen_fortress.py` and
`tests/beichen_fort_loot.py`. They inspect actual terrain and sealed
loot seeds in cleanly stopped Java worlds. Run them with the
[preview setup](../../docs/lab.md).

## Material IDs

The checked-in `server/materials.blood` lets ordinary builds run offline.
To verify its contents with the same bundle, run the following from the
project root.

```sh
tests/compat/check.sh --materials > build/materials.blood
cmp build/materials.blood server/materials.blood
```

Each row contains the numeric item ID for inventory packets, the block ID
for tags and the block state ID for chunks and updates. Air occupies index
0. The 177 other rows sort by item ID and fit in a byte. The generator
checks the non-operator creative search tab with standard features enabled.
It accepts plain block items without component patches and plain, stateless,
opaque full cubes with ordinary collision and movement properties. It skips
specialized block classes, light emitters, fluids, block entities, random
ticks, signal sources and selected blocks with external behavior.

This covers all 16 colors each of wool, concrete and terracotta, plain
terracotta, 13 planks and assorted stone and decorative blocks. The table
defines placement and appearance. It does not model other mechanics such
as crafting, drops, fire or tool effects.

## Natural states

The 66 additional rows in `server/natural.blood` share the same three
ID columns. A separate metadata table covers the 244 compact states.
Use the pinned library to check the generated suffix of this file.

```sh
tests/compat/check.sh --natural > build/natural-table.blood
sed -n '/^\/\/ Protocol 779 natural IDs/,$p' server/natural.blood | cmp - build/natural-table.blood
```

`NaturalTable.java` checks the construction palette, assigns new indices
only for additional states, and derives flags and tag membership. The
result contains no inline registry payloads. For version changes, review
the [registry notes](../../docs/registry.md) before replacing any table.

## Complete registry and interaction tests

The compact terrain palette is a subset of the [full block
registry](../../docs/blocks.md). The encoder can also send all 37,840
states through a per-section palette or direct registry indices. Check
every state using the dense fixture. The Java reader checks that block
entities are present exactly once at their matching state positions.

```sh
python3 -B tests/all_states.py
tests/compat/check.sh build/all-states-trace.txt
python3 -B tests/block_registry.py
tests/compat/check.sh --blocks | cmp - server/blocks_data.blood
tests/compat/check.sh --neighbors | cmp - server/neighbors_data.blood
tests/compat/check.sh --support | cmp - server/support_data.blood
tests/compat/check.sh --tags | cmp - server/tags.blood
```

The [reference guide](../../docs/reference.md) explains how to check the
entire interaction suite and compare against a running dedicated server.
