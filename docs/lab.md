# Additional comparison recipes

These notes preserve earlier commands for researchers using a dedicated test host.
Read the [current setup](handoff.md) first. Some scripts pause or restart the
selected test service and require historical fixtures. Use only disposable
worlds. The public tree builds directly from the engine sources.

## Local runtime and tests

BAM loads runtime data separately. An operator who has accepted
the [Minecraft EULA](https://aka.ms/MinecraftEULA) can use their own
26.4.1 server bundle. The reference scripts check the existing acceptance
in `.tools/reference/eula.txt` and never create that file. They use JDK 25
with a 1.5 GiB heap limit, run inside a private project directory and
refuse a mismatched bundle. Keep all data and test worlds private.

```sh
python3 -B tests/beichen_registry.py --full-bundle /path/to/server.jar
python3 -B tests/beichen.py "$BOX" --full --mode vanilla
tests/compat/check.sh build/beichen/trace-full-vanilla.txt
python3 -B tests/beichen_route.py "$BOX"
```

The first command creates a runtime once using the bundled source for the Java
helpers and the operator's bundle. It also calls the private
[fortress reference](../tests/compat/FortressCheck.java) for fixed
placement runs and builds the [bastion catalogue](../tests/beichen_bastion_data.py).
For a pre-existing full runtime, add any missing tables once with
`python3 -B tests/beichen_registry.py --full-bundle /path/to/server.jar --add-fortresses --add-bastions`.
The extraction checks both the bundle and the output SHA-256. Neither
the input bundle nor its output belongs in a public distribution.

The next command installs only runtime files on the test host and
checks every hash. It starts a fresh, bounded
ARM64 process listening on loopback, forwards a temporary loopback port
over SSH and checks the stock status, handshake, 34 registries, and
delivery of the opening view. Use `--interactive` to hold that forwarded
port open until Enter is pressed. RCON and native plugins are disabled.
Only the installed binary, license, and verified runtime persist across
tests. Test worlds are disposable.

The full backend can also use a separate copy of the four Java reference
region files from [the Anvil comparison](../docs/anvil.md). These commands
compare the first complete transmission of each saved column, including
the full-height block and biome data, with an independent region decoder.

```sh
python3 -B tests/beichen.py "$BOX" --full --mode vanilla --region
python3 -B tests/compare_columns.py build/beichen/trace-full-region.txt --exact
tests/compat/check.sh build/beichen/trace-full-region.txt
```

For a generation comparison, omit `--region` and pass the fresh-world trace
to `tests/compare_columns.py` without `--exact`. The reference region must
have the same seed. The script reports differences in individual heights,
cells and entire chunks. Running without `--full` instead uses the limited
protocol tables created by `tests/beichen_registry.py` and the mathematical
fallback. That mode lacks the full surface, feature and loot data.

## Comparing view distance

Use `scripts/box "$BOX" restart "$LAN_IP" --distance 8` for a specific
view. Start and restart accept 3 through 16. They retain the most recent
successful view setting if omitted. A new primary starts at eight.
The primary launcher caps glibc at eight allocation arenas and
keeps the existing 1,250,000 KiB address-space limit. Simulation stays at
three. `python3 -B tests/primary.py "$LAN_IP" --distance 8` verifies the
advertised distance and the complete delivered window, then shrinks to two.

For a controlled run, start with a matching local binary and managed
primary service. The comparison pauses that service, runs one private
world at a time, checks the return marker and restores the original
service even on a failed probe. Use a fresh label per run.

```sh
python3 -B tests/beichen_java_views.py
scripts/compare-distance "$BOX" "$LAN_IP" views --trace 4 6 8 10 12 14 16
scripts/compare-distance "$BOX" "$LAN_IP" release --trace --smooth-unload 10 16
```

The Java check uses the existing private bundle and accepted EULA on
loopback. The TV trials use a stock-protocol guest at 12, 22, 36, 50,
60 and 70 blocks/s. Each leg spends six seconds traveling west and six
seconds southwest. Each starts after its previous view has fully arrived.
The speeds therefore sample distinct terrain. Keep the same ordered
speeds when comparing two settings. Results under
`build/beichen/distance-LABEL/` include all movement samples,
per-distance console logs, JSON and `report.csv`. The server timestamps
in `--trace` need patch 184. They record up to 8,000 ticks on bounded
test runs and print only on exit. They align with the first and last
world clock updates received during each leg. The managed primary enables bounded unloading. Use
`--smooth-unload` in the comparison to enable the same limit on eligible clean Overworld chunks
to eight per tick on the asynchronous Anvil path. On the TV box the
wrapper waits for a temperature at or below 65 °C before each trial. The
private test stops at 80 °C or under 512 MiB of available memory. A
watcher samples every two seconds. These are test precautions. The live
service has no new shutdown policy. Dirty and still
referenced columns retain normal ticket checks.

See the [distance measurements](../docs/view-distance.md) and
[Java world generation review](../docs/worldgen-parity.md).

### Measuring saves while flying

Use the same installed binary as the current primary. The comparison
pauses the LAN listener, runs four fresh seed-34 worlds on loopback and
resumes the original world on exit. Choose an unused label. Allow about
seven minutes of downtime. The separate persistence test uses a scratch
directory and does not pause the LAN listener.

```sh
scripts/compare-saves "$BOX" "$LAN_IP" region-test
python3 -B tests/beichen_save_roundtrip.py "$BOX" --save-batch-frames 16
```

The 21.75 block/s route crosses signed coordinates, changes direction
twice and returns to an edited home chunk. The sustained trial triples
each leg. The probe tracks server world age while flying and independently
records the server's monotonic tick timing across the run. Client input
frequency alone cannot measure TPS. `all_ticks.over50` counts busy time
over 50 ms. `period_us` and `cadence_us` use start-to-start intervals
including waits. `saving_us` measures the save pump on the game thread.
`save_images.bytes` counts compact region bytes staged by the worker,
excluding direct writes, filesystem overhead and final shutdown.
Reports go in `build/beichen/saves-region-test/`.

The restart test checks the live region file after eviction, rejoins and
verifies a second edit on disk after shutdown. It also compares firefly
and dead bush positions with Java in two 4 by 4 windows. Add
`--legacy PATH` to use a private copy of the original seed-34
`r.0.0.mca` with the three floating fireflies. Supply its directory.
The probe reads that file without writing to the source directory.

### Measuring flight and scheduled updates

```sh
python3 -B tests/beichen_flight.py "$BOX" --workers 4 --worker-sky --share-terrain 3 \
    --stage-regions --save-batch-frames 16 --terrain-lanes 8 --flight-lead 2 \
    --batch-light --speed 60 --route-scale 3 --strict
python3 -B tests/beichen_group_light.py "$BOX" build/beichen/lighting-trial.json
```

Each command opens its own scratch world over SSH. The example assumes
the native executable is already installed on the ARM machine. Use an
unused lighting report path and record the fluids reference first with
`python3 -B tests/beichen_fluids.py --reference`. For a timing control,
omit `--batch-light` or set `--terrain-lanes 4 --flight-lead 0`. Test one
setting at a time. A missed nearby chunk fails strict flight even if the
world clock holds at 20 TPS. The JSON includes all movement samples,
client world time, start intervals, phase costs in the longest game step,
CPU time by thread and device busy percentages by core. CPU time covers
the test session after startup, including the final view settling.

Use `scripts/compare-flight "$BOX" "$LAN_IP" test-speeds 58 60 63` to
pause the current managed primary, measure independent long flights
and start it again on exit. The example requires a new label. Reports
go under `build/beichen/flight-test-speeds/`. A failed speed leaves
the report available and the script returns a failure status. It checks
the server clock to two decimal places and reports individual overruns
separately. Speeds below 10 blocks/s would exceed the test lifetime on
the long route.

For the frozen coast regression, run
`python3 -B tests/beichen_ice_stress.py "$BOX" build/beichen/coast-trial.json`.
It uses three private views near chunk (-30, 41) and temporarily raises
the random tick speed to 36 in the isolated test world. Never compare
the stressed tick times with normal flight results. The live game rule
is unchanged.

### Replaying the tree cases

```sh
scripts/build-beichen amd64 bam_columns
tests/compat/check.sh --trees > build/beichen/trees-java.txt
build/beichen/bam_columns-amd64 "$PWD/.tools/reference/beichen-full-779" trees - build/beichen/trees-native.txt
python3 -B tests/beichen_trees.py build/beichen/trees-java.txt build/beichen/trees-native.txt --check
python3 -B tests/beichen_conifers.py --host "$BOX" --flight-lead 2 --terrain-lanes 8
```

Keep the recordings private. The first check executes 51 supplied standing
and fallen tree configurations with seeds 1, 34, 88 and 1234. Both
implementations start on a flat grass or mud surface over dirt. The Java
fixture delegates tree placement to the supplied server, including its
secondary pale moss feature. The test compares placement success, every
changed block and the next random integer. It does not simulate bee
inhabitants, tree growth over time or natural biome selection.

The second check builds 49 columns at each of two seed-34 forest sites in
forward and reverse order. It checks crown coverage and compares spruce and
jungle log and leaf positions on the ARM wire with the desktop generator.
Pass `--java` and `--jungle-java` with the corresponding saved Java region
directories to include the reference counts. Those whole-world counts can
differ even when all controlled feature checks pass.
