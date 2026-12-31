# Original workshop reference

This is the retired standalone Blood implementation. Use the [primary server](../README.md) for regular play. The workshop uses BCW files. Its live port overlaps the primary, so stop the primary first for a rollback. Run the following commands from the project root.

## Playing on the workshop

Choose Multiplayer, Direct Connection in a 26.4.1 client. Enter the host's LAN address and port 25565. The server supports eight simultaneous players. New players begin at spawn with a creative hotbar. A persistent world restores location, rotation, flight, the selected slot, 36 item slots, the offhand stack and experience on reconnect. Normal movement, flight, shared edits, picking blocks, dropping items and plain chat work.

The original generator uses a seed to place mountains, coastlines, rivers, caves, minerals, forests and other vegetation. It spans Y -64 through 319. Travel loads new chunks and releases old ones. The generator produces different terrain from Java for the same seed. You can [preview](#preview-a-java-world) a stopped Java world or [convert its terrain](#convert-java-terrain-to-a-new-save) into an independent, editable save.

| Command | Use |
| --- | --- |
| `/spawn` | Return above the center of the starting area. |
| `/wild` or `/wild frozen_peaks` | Head outside the old workshop or travel to a surface biome. |
| `/biome` | Read the current biome, including in caves and region previews. |
| `/locate biome desert` | Find a sampled site within 4,096 blocks without loading the intervening chunks. Use Tab for the 24 surface names. |
| `/tp X Z` or `/tp X Y Z` | Travel to the surface or an integer elevation. For example, `/tp -280 310`. |
| `/time set day`, `/time set 6000` | Set daylight for everyone. Named times include day, noon, night and midnight. |
| `/time add 1000`, `/time query daytime` | Advance the sun or check daytime, day or gametime. The world pauses without players. |
| `/seed` | Display the stored seed, printed as an unsigned integer. |
| `/give copper_bulb` | Put a block item into the selected slot. `/give @s BLOCK` also works. |
| `/setblock ~2 ~ ~ oak_log[axis=x]` | Set a block by name and properties in a loaded chunk. Accepts absolute coordinates or offsets from your position. |
| `/palette` | Restore the starter building blocks. |
| `/summon sheep` | Spawn a nearby animal. Cow, pig, chicken, rabbit and goat are also supported. Summons persist in saved worlds. |
| `/summon boat` | Launch a temporary one-seat boat on open water. Right-click to board, then sneak to dismount. |
| `/drop`, `/orb`, `/entities` | Drop the selected block, toss an experience orb or check the current entity counts. |
| `/chunks` | Inspect the center, radius, delivery queue, unloads, shared residency, worker jobs and saves. |
| `/stats` | See the last five-second active tick window, longest interval, measured ping, cached frame bytes and worker count. |
| `/list`, `/help` | Count connected players or list commands. |

Other players can see your held items, crouch and sprint states, swings and skin-layer choices. Use the swap-hands key to move a block stack to your offhand. Place two compatible chests side by side for 54 shared slots. See [boats](boats.md) and [cultivation](farming.md) for more examples.

Use Tab to complete commands, including block names and properties. To try a shared inventory, run `/give chest`, place it and open it. Each slot takes a plain block stack with the release item limit. Empty it before breaking it. Use `/give oak_sign` to leave messages on either face of a sign. Sign text and committed contents survive chunk eviction and restart in saved worlds.

The server maps all 37,840 protocol block states. Individual blocks differ in how much behavior is implemented. See [placement](blocks.md), [support and gravity](support.md), [power circuits](power.md), [edited fluids](fluids.md), [signs](signs.md), [containers](containers.md), [entities](entities.md) and [current limits](status.md).

## Build

From this project root on x86-64 Linux, use Bash, curl, GNU tar, ar, xz, Clang 16 or newer and LLD. On Fedora with LLVM and Clang libraries installed, setup can unpack missing drivers locally from signed RPMs using DNF5, rpmkeys, rpm2cpio and cpio. It does not install system packages.

```sh
scripts/setup
scripts/build-workshop arm64
scripts/build-workshop amd64
```

Setup verifies the pinned Blood 0.0.26 release and the cross-compilation dependencies with SHA-256. The compiler, standard library, musl sysroot and caches stay under `.tools/`. The pinned [Blood skill](https://github.com/anomalyco/blood/blob/v0.0.26/skills/blood/SKILL.md) documents the compiler snapshot. The [upstream repository](https://github.com/anomalyco/blood) may change.

The default target is ARM64 with a generic CPU and static musl. The optional AMD64 executable uses the build host's glibc. Output goes to `build/workshop-arm64` or `build/workshop-amd64`. The previous `build/bloodcraft-*` launch paths are compatibility links. Existing remote directories, world formats and environment variable names remain usable.

```sh
mkdir -p world
BLOOD_THREADS=4 BLOOD_VIEW_DISTANCE=8 BLOOD_SEED=34 \
  build/workshop-amd64 127.0.0.1:25565 world/workshop.bcw
```

Omit the file for an in-memory world. The address defaults to loopback. Give each process its own world. Stop with SIGTERM or Ctrl+C and wait for `Clean shutdown`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `BLOOD_THREADS` | 4 | One to four terrain workers, in addition to the network and tick thread. |
| `BLOOD_VIEW_DISTANCE` | 8 | Server limit from 2 through 10. Players can individually request a smaller distance. |
| `BLOOD_SEED` | 34 | Signed or unsigned 64-bit integer. Only used at world creation. |
| `BLOOD_TRACE_STREAM` | 0 | Set to 1 to log slow ticks, scheduling delays and large evictions. |
| `BLOOD_ANVIL_REGION` | empty | Optional read-only input folder for a session without a persistent world file. |

**Back up the manifest, its entire sibling `.d` directory and any `.legacy.bak` file together after a clean stop.** Only edited chunks need individual files. Daylight and game ticks are stored separately on clean shutdown. Existing BCW1 and BCW2 workshops retain their 80 by 80 stone terrace and all saved changes. [Storage and migration](storage.md) describes the formats.

## Preview a Java world

Use a copy of a stopped 26.4.1 Overworld. Point the variable at the directory containing `.mca` files. The preview requires a complete origin chunk.

```sh
BLOOD_ANVIL_REGION="/path/to/world/dimensions/minecraft/overworld/region" \
  build/workshop-amd64 127.0.0.1:25575
```

The server reads block states and biomes. It recomputes light and heightmaps. Missing and unfinished columns use native terrain, which may produce abrupt boundaries. Corrupt or unsupported records fail closed. Edits survive eviction during the session and disappear on restart. No Java files are written. Player files, entities, container contents, scheduled ticks and data packs are outside this preview.

## Convert Java terrain to a new save

Use a stable copy of the Overworld region directory. Choose an unused destination outside the Java world. Conversion runs offline using the same worker count as the server.

```sh
mkdir -p world
BLOOD_SEED=34 BLOOD_THREADS=4 build/workshop-arm64 --import-overworld \
  /path/to/world/dimensions/minecraft/overworld/region world/imported.bcw
build/workshop-arm64 127.0.0.1:25565 world/imported.bcw
```

The resulting [standalone save](anvil.md#durable-conversion) works without the Java source files. It preserves the complete columns' numeric states and biomes. The same data limits as preview apply. New edits, signs, containers, player profiles and summons use Blood storage. The seed controls terrain outside the imported area. Use `/biome` to inspect a position. Seed-based searches are unavailable inside an imported world.

## Operate the box

Set `BOX` to the SSH destination and `BIND_IP` to the host's LAN IPv4 address. The helpers use your existing SSH configuration. Each invocation of `start` or `restart` selects the installed executable matching the local ARM64 binary.

```sh
scripts/install-workshop "$BOX"
scripts/workshop-box "$BOX" test restart "$BIND_IP"
python3 -B tests/protocol.py "$BIND_IP" 25571 --extended --stats --trace build/trace.txt
scripts/workshop-box "$BOX" test stop
scripts/workshop-box "$BOX" live restart "$BIND_IP"
scripts/workshop-box "$BOX" live status
```

The protocol test edits a disposable world. Never point a test client at a world you intend to keep. The live process is independent of SSH. There is no boot service, firewall change or port forwarding. Use `scripts/workshop-box "$BOX" live start "$BIND_IP"` after a reboot and `scripts/workshop-box "$BOX" live stop` to shut down.

| Remote path | Contents |
| --- | --- |
| `~/bloodcraft/bin/` | Executables identified by the first 12 digits of their SHA-256. |
| `~/bloodcraft/live/` | Port 25565, workshop.bcw, pid, server.log and snapshots. |
| `~/bloodcraft/test/` | Port 25571, smoke.bcw, pid, server.log and snapshots. |

Installation checks the entire binary digest. Restart checks the recorded PID and working directory, waits for a clean stop, preserves the first pre-upgrade snapshot per target binary and verifies ownership of the listening socket. Review the log before retrying a failed shutdown.

## Verification

```sh
scripts/workshop-blood check
scripts/workshop-blood lint
BLOOD_THREADS=4 scripts/workshop-blood test --release --engine native
scripts/build-workshop amd64
python3 -B tests/local.py
python3 -B tests/commands.py
python3 -B tests/restart.py
python3 -B tests/profiles.py
python3 -B tests/chests.py
python3 -B tests/boats.py
python3 -B tests/packs.py
python3 -B tests/fluids.py
python3 -B tests/entities_persistence.py
python3 -B tests/entities_animals_extra.py
python3 -B tests/integration.py --trace build/suite-amd64.txt
python3 -B tests/tile_restart.py
python3 -B tests/all_states.py
```

The local suite opens ephemeral loopback listeners and uses temporary saves. Optional checks use the [official Java decoders](../tests/compat/README.md) and a [separate dedicated server](reference.md). See [measurements and boundaries](status.md) for the ARM64 runs and the distinction between content, wire and gameplay verification.
