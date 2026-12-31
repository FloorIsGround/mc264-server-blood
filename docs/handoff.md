# Taking over Blood & Metal

This snapshot targets Java Edition 26.4.1, protocol 779, world version 5141. The upstream basis is recorded in [NOTICE](../NOTICE). Internal package names such as `xb_server` have been retained for compatibility. Work directly in [engine/](../engine/README.md). No historical patch replay is required.

The original lab server has been retired. The benchmark scripts that take a host name expect **your own disposable Linux machine**. Some will stop an existing test listener. Older reports describe their original machines, paths, commits and test data. Private checkpoints, raw captures and the old Git history are absent. The two focused gameplay courses have portable control results in this repository.

## Setup and first launch

Use a Linux x86-64 host with Bash, Python 3.11+, Git, curl, tar, gzip, xz, unzip, coreutils, `ar`, `flock`, `ionice`, Clang, LLD, JDK 25 and OpenSSL development headers and libraries. Build tools use considerably more memory than running a small server. Build on a desktop and copy the result to smaller devices. For ARM64 deployment the optional scripts use SSH, Python on the host and a Debian-compatible target with glibc and OpenSSL.

1. **Build the server.** The setup script checks Blood 0.0.26 and the cross tools against pinned hashes, then fetches the locked test dependency. The release builds use the frozen lock. The Fedora fallback can extract matching compiler packages inside `.tools/` using DNF, RPM tools and cpio. Avoid Clang 23.1.0 through 23.1.6. The original build used 23.1.8.

   ```bash
   scripts/setup
   scripts/check source
   scripts/build amd64 server
   build/bam-amd64 --version
   ```

2. **Supply your private runtime.** Obtain your own official Java Edition 26.4.1 server bundle. [Reference setup](reference.md) gives the exact SHA-256. Put the unmodified file at `.tools/protocol/server.jar`. Read the [Minecraft EULA](https://www.minecraft.net/en-us/eula). Only if you agree, create `.tools/reference/eula.txt` with a line containing `eula=true`. Neither the repository nor the scripts accept the agreement for you.

   ```bash
   mkdir -p .tools/protocol .tools/reference
   cp /path/to/your/server.jar .tools/protocol/server.jar
   # Put your existing EULA acceptance file in .tools/reference/ before continuing.
   scripts/data .tools/protocol/server.jar
   scripts/check local
   ```

   This checks the bundle, generates the private runtime under `.tools/reference/beichen-full-779/` and exercises login, view changes, clean shutdown and restart. The smoke test uses its own temporary world.

3. **Run a local instance.** Choose an unused folder and port. Launch from the repository root. Keep saves and runtime data outside Git.

   ```bash
   mkdir -p build
   work=$(mktemp -d "$PWD/build/local-world.XXXXXXXX")
   cp .tools/reference/eula.txt "$work/eula.txt"
   build/bam-amd64 --bind 127.0.0.1 --port 25565 \
     --work-dir "$work" --world-dir "$work/world" \
     --vanilla-data "$PWD/.tools/reference/beichen-full-779" \
     --forwarding none --online-mode false --max-players 4 \
     --seed 34 --gamemode survival --difficulty normal \
     --threads 4 --chunk-workers 4 --view-distance 8 --simulation-distance 3
   ```

   Join `127.0.0.1:25565` with a matching client. Stop with Ctrl+C and wait for the save confirmation. Save the value of `$work` if you want to restart the same instance. Use the existing directory instead of creating another one. Only one process may write to a world at a time. The default empty-server pause is 60 seconds. Check `--help` for startup options.

## Hardware targets

The aim is a usable native server across a wide range of budgets. The evidence so far is one four-core ARM64 TV box converted to Debian and a Linux AMD64 desktop. Android itself, Raspberry Pi, Windows, macOS, large NUMA systems and high player counts have no equivalent validation here.

| Control | Behavior in this source |
| --- | --- |
| `--threads` | Runtime width from 1 to 256. A large value does not make all simulation parallel. |
| `--chunk-workers` | 1 to 8, bounded by runtime width. Automatic selection normally leaves one runtime thread free and uses at most seven generation workers. |
| View and simulation | Control delivery and active simulation separately. Start small and measure both latency and delivered coverage. |
| Memory | No general heap or RSS limiter. The optional TV deployment script applies a Linux address-space limit specific to that profile. It is unsuitable as a universal default. |

The TV profile used four workers, view 8 and simulation 3 with a 1.8 GHz cap and no swap. It was a stress target. An earlier unexpected reboot had no conclusive cause. Start with the [measured workloads](performance-779.md), then record your own clock, temperature, memory, player count, simulation distance and save timings.

### Optional ARM64 test deployment

For a dedicated test host, review [the controller](../scripts/box) first. It installs files under `~/bloodcraft/beichen/` on the target and uses a Creative, offline-mode, trusted-LAN profile. It also exposes optional exploration commands. Do not forward its port to the internet. Set `BOX` to your SSH destination and `LAN_IP` to that machine's private address. Use a new test account and check that port 25565 is free.

```bash
scripts/build arm64 server
scripts/install-arm64 "$BOX"
scripts/box "$BOX" start "$LAN_IP" --distance 8
scripts/box "$BOX" status
python3 -B tests/primary.py "$LAN_IP" --distance 8 --difficulty normal
scripts/box "$BOX" stop
```

The active save for this profile is `~/bloodcraft/beichen/primary/world/`. Installation stages an executable. Starting the service verifies the runtime, selects the staged hash and runs it. A normal upgrade uses `restart` and a snapshot. This profile has no boot service. The legacy BCW workshop and Anvil saves cannot be interchanged.

## What has been demonstrated

* **Survival.** The stock client mined diamonds and crafted a diamond pickaxe. The [expedition](expedition-779.md) used a non-operator Survival packet client, seed inspection and 60 checkpoint handoffs across several builds. It reached a fortress, a stronghold and the End, killed the Dragon and returned. A stock client reopened the result. Failed attempts were excluded. A Java kill with the same inputs was never demonstrated.
* **World generation.** The [latest paired test](performance-779.md) measures performance and accuracy together. Read [the five-run survey](holdout-779.md) and later [scheduler](scheduler-779.md) and [seed A](seed-a-779.md) results before touching decoration order. A good average can hide an entire damaged structure or a bad chunk seam.
* **Gameplay.** The [first](swarm-779.md) and [second](swarm2-779.md) courses cover focused wire and state comparisons. Other evidence includes the [mining matrix](mining-779.md), [animal and trade observations](market-779.md), [specialized navigation](specialists-779.md), [inventory and storage](storage-779.md), [potions and enchantments](preview.md#enchanting-and-brewing-checks), [entity events](entity-events-779.md) and [network behavior](join-779.md). Each report describes a specific build.
* **Persistence.** Java and BAM reopened selected data in both orders in [save exchange tests](exchange-779.md). That does not establish lossless round trips for existing servers, all data packs or arbitrary entity trees. Never test migrations on your only copy.

## Where to start

The [checklist](parity-779.md) has 274 entries. It separates 18 known gaps, 154 partial implementations, 81 verification tasks, six conditional cases, six hardware targets and nine scoped verifications. Nineteen P0 entries are open. The entries vary from single flags to entire subsystems. Dividing the count by 274 would be misleading.

| Priority | First reproducible task | Acceptance criterion |
| --- | --- | --- |
| Preserve saves (D01–D15, S04) | Extend [the save bridge](../tests/bam_save_bridge.py) with a passenger, a leash and nested inventory on a region boundary. | Both writer orders preserve identity, references, item counts and positions across two cold restarts, without duplicate drops. |
| Make multiplayer dependable (S03, Q05–Q11) | Add a second moving player during a save and a dimension change. Exercise simultaneous edits, reconnects and forced disconnects. | Both observers agree after reload. Record tick tails, late packets, memory growth and the longest missing-nearby-chunk interval. |
| Online identity (N01–N04) | Close the real-account, signed chat and signed command gaps before considering public hosting. | Verify a normal authenticated join, rejection paths, profile changes and message acknowledgements against Java in isolation. Keep credentials out of reports. |
| Improve simulation (M, B, F, K, E) | Recheck villagers, farms, redstone timing, death and XP delivery, Dragon attacks, crystals and resummoning. | Add a deterministic control or a distribution of repeated Java trials and document the first divergence. |
| Terrain and scaling (W01–W03, Q10) | Keep the measured route fixed, then add unseen seeds, Nether basalt deltas and independent worker counts. | Compare exact chunks, occupied positions, heights, biome volumes and delivery tails, including Java repeat runs. Record save correctness as well as speed. |
| Commands and extensions (A, X, R) | Cover multiple NBT predicates, omitted command routes, data packs, property precedence and management features. | Verify effects and failure behavior through player and operator paths on both servers. |

The current design shares terrain work and skylight calculation, schedules overlapping views and uses a background region writer. Simulation and final state changes still converge on the main loop. [The engine map](../engine/README.md) points to the owner of each subsystem. Keep tests close to a fix and record what still differs. Prefer small independent changes that another maintainer can verify.

## Quick regression path

After building and preparing the private data, use a fresh output directory.

```bash
out=$(mktemp -d build/handoff.XXXXXXXX)
scripts/blood --frozen test xb_commands -k 'BAM batch2' --timeout 600
scripts/blood --frozen test xb_server -k 'BAM batch2' --timeout 600
python3 -B tests/bam_swarm.py "$out/first.json" --distance 8 \
  --exe build/bam-amd64 --against tests/bam_swarm_java.json
python3 -B tests/bam_swarm2.py "$out/second.json" --distance 8 \
  --exe build/bam-amd64 --against tests/bam_swarm2_java.json
python3 -B tests/bam_swarm2.py "$out/targets.json" --distance 8 --targeting \
  --exe build/bam-amd64 --against tests/bam_swarm2_targets_java.json
```

To refresh a Java control, use `--reference` in place of both `--exe` and `--against`, and select another unused output file. The courses use loopback, synthetic profiles and disposable worlds. Keep the supplied JAR, derived runtime, worlds, logs and raw captures private. Use only aggregate results and small synthetic fixtures in public reports.
