# Workshop and Java 26.4.1 reference setup

These workshop tests use the original BCW server. The [primary checks](../tests/compat/README.md#bam-tests) reuse the Java reference helpers.

For player appearance, use `python3 -B tests/presentation.py --reference`
with the same local prerequisites as the dedicated-server test below.
Repeat with `--arm-host "$BOX"` to compare the installed ARM64 build with
the captured Java actions. The test follows the acting entity from a
second client and compares equipment, flags, hand selection, skin layers,
motion endpoints, rotation and swings.

Three checks answer different questions. Run them from the project root.
The first uses the Java server libraries, the second starts a real Java
dedicated server, and the third reads a stopped Java world's region files.
The native executable has no Java dependency.

## Release inputs

Use JDK 25 and the original 26.4.1 server bundle. The
[official version manifest](https://piston-meta.mojang.com/v1/packages/2e78ccd27d8b41f8450ba452a9d47689ee544578/26.4.1.json)
identifies the download. Put it at `.tools/protocol/server.jar`. Both the
codec test and the dedicated-server test verify its SHA-256.

```text
ca9ff6a1b27e603d4abb3660eb00884019675471f8cfe99a4f4659d2c79ffa96
```

The dedicated server requires acceptance of the
[Minecraft EULA](https://aka.ms/MinecraftEULA). Only run this check if
you have accepted it. The script requires your existing
`.tools/reference/eula.txt` with an `eula=true` line. It never creates
or changes that decision. The Java archive, libraries, local acceptance
file, test worlds, logs and packet captures stay outside the source tree
under ignored `.tools/` and `build/` paths.

## Verify the codecs and state tables

```sh
scripts/build-workshop amd64
python3 -B tests/integration.py --trace build/suite-amd64.txt
tests/compat/check.sh build/suite-amd64.txt
python3 -B tests/all_states.py
tests/compat/check.sh build/all-states-trace.txt
python3 -B tests/block_registry.py
tests/compat/check.sh --tags | cmp - server/tags.blood
tests/compat/check.sh --neighbors | cmp - server/neighbors_data.blood
```

The integration script runs each scenario in a separate disposable world.
Pass `--arm-host "$BOX"` after installing the verified native executable to
repeat the suite through an SSH tunnel. The traces are local. Use
`tests/local.py`, `tests/commands.py` and `tests/tile_restart.py` for
actual disks, clean stops, logins after restart and corruption tests.

The dense column puts all 37,840 wire IDs in one test world and spans
14 palette sizes, including the 256 to 257 transition. The test checks
every decoded cell again after eviction. The Java check independently
validates counts, heightmaps, light masks, registry bindings and complete
consumption of every frame. The [codec guide](../tests/compat/README.md)
also covers recording a trace against a disposable server.

## Drive both dedicated servers

```sh
nice -n 18 python3 -Bu tests/reference.py
scripts/build-workshop arm64
scripts/install-workshop "$BOX"
nice -n 18 python3 -Bu tests/reference.py --arm-host "$BOX" --output build/reference-arm64.json
```

The script starts the original Java server in a fresh temporary directory
with a 1,536 MiB maximum heap, two logical processors and a loopback-only
listener. It selects creative, peaceful, seed 34, distance limit 10,
simulation distance 5 and network compression threshold 512. Authentication
is disabled only on the isolated reference server. A synthetic protocol
client sends the same inputs to a fresh native world after Java stops.
On ARM64 the installed executable must match the local hash. SSH forwards
a private loopback connection to a separate four-worker in-memory process.
Both processes are stopped after their test. The regular live world is
never selected by these commands.

The observer negotiates the built-in pack and records the dynamic
registry key order and tag memberships. It compares difficulty, world
border, held slot, spawn dimension, abilities and loading event bytes.
It records command-tree sizes separately. It confirms teleports, answers
heartbeats, acknowledges complete batches and sends client tick boundaries.
Java's spawn may differ. Both clients move to the same coordinates before
comparing 17 steps. The route grows and shrinks the view, crosses positive
and negative boundaries, crosses a corner, teleports to a disjoint area
and returns. It compares the actual sets of resident client coordinates,
new arrivals and removals at every step. An invalid unload or a duplicate
arrival fails immediately. Each step records batch counts and ordering
separately. Wall time, packet ordering and batch size need not match.

In the corner light check both server worlds have the same flat 11 by 11
grass patch. The probe places and removes glowstone at (-1, 65, -1).
It requests fresh full chunks, applies later light updates, and compares
605 positions in each of the sky and block channels for both states.
Reloading matters because Java clients also calculate light locally.
The block fixture compares the final states after placing, toggling and
breaking an arrangement of blocks including a bed spanning two chunks.
The fixture covers 42 acknowledged creative actions and 70 state checks,
including a two-column circuit, a falling sand block, a suspended water
source, lava contact and drainage. Supplemental console commands prepare
the same fluid and sand positions on each server. A separate probe,
`python3 -B tests/reference_water.py water` or the `lava` variant, records
timed updates in three reference channels. The main fixture checks settled
states. Identical transition timing is outside that assertion.
Each action needs the correct acknowledgement. The test checks both
halves after a reload.

Read the JSON even when the assertions pass. The `terrain` object measures
the original native generator against Java across 98 common chunks,
25,088 horizontal coordinates and 9,633,792 cells. It reports block and
biome differences separately, including surface heights. Comparing raw
state counts alone gives too much weight to empty sky. The generator is
independent and the same seed produces different terrain. The Java
world also ticks while the client is connected, so small variations
between runs are expected.

## Verify saved Java data end to end

Use `tests/anvil_probe.py` for the [offline checks](anvil.md). The separate
TCP check compares the received sections to an independent Python decoder.
The default fixture is a stopped 26.4.1 seed-34 Overworld in
`.tools/reference/seed34/dimensions/minecraft/overworld/region`. This is a
retained local test fixture, separate from the temporary dedicated-server
runs above. It has full chunks at X and Z from -10 through 10.

```sh
python3 -B tests/region_transport.py
python3 -B tests/region_transport.py --arm-host "$BOX" --measure
```

The ARM64 option sends only the four local fixture region files to a
new private scratch directory. It verifies SHA-256 before and after
the test and removes those four remote copies. The optional measurement
samples the server with a 329-chunk client still connected. No JVM or
Java libraries are installed on the box.

The transport test scans nine overlapping views and checks every block
state and biome in the 441 complete chunks. It then changes a cell in
memory, verifies it after eviction and checks that a fresh process sees
the original value. All source files must retain their hashes. This
tests reading and transporting stored data. It makes no claim about
regenerating that terrain from its seed.
