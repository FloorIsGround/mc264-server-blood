# mc264-server-blood

**A native dedicated server for Minecraft Java Edition 26.4.1 (protocol 779, world data 5141), written in [Blood](https://github.com/anomalyco/blood), with cross-platform Linux & Windows x86-64 builds and native [Marrow](https://github.com/MarrowMC/marrow) modded-server support.**

`mc264-server-blood` is the actively maintained continuation of the **Blood & Metal** fork of **BeichenMC**. It targets full dedicated-server parity with official Java Edition `26.4.1` while using ~4× less RAM and streaming fresh terrain ~2× faster than the JVM server.

**Unofficial project. Mojang and Microsoft have no affiliation with `mc264-server-blood` and have not approved it.** No game download, runtime pack, player data, or world is included.

[Start here](docs/handoff.md) · [Parity checklist](docs/parity-779.md) · [Performance and accuracy](docs/performance-779.md) · [Engine map](engine/README.md)

## Platform targets

| Target | Command | Output binary (compat symlink) | Status |
| --- | --- | --- | --- |
| **Linux x86-64** | `scripts/build amd64 server` | `build/mc264-server-amd64` (`build/bam-amd64`) | Primary target, live verified |
| **Windows x86-64** | `scripts/build win64 server` | `build/mc264-server-win64.exe` (`build/bam-win64.exe`) | Self-contained PE32+ (static OpenSSL 3.5.10), native Windows 11 verified |
| **Linux ARM64** | `scripts/build arm64 server` | `build/mc264-server-arm64` (`build/bam-arm64`) | Supported cross-target |

## Key capabilities

- **Vanilla 26.4.1 Protocol & Identity:** Protocol `779`, direct online-mode Mojang authentication (`N01`), Mojang RSA signed chat & signed commands with last-seen/deletion/enforcement (`N03`), 36/36 Java-matched admission/ban/expiry semantics (`N04`), `Either<UUID, String>` waypoints (`N18`), and bounded `OutboxFull` backpressure + inbound frame budgets.
- **Configuration, Rules & Management:** All 75 `DedicatedServerProperties` keys + 32-chunk view distance (`R12`/`R14`), all 59 `GameRules` (`R04`), and the full **MC 26.4.1 JSON-RPC 2.0 WebSocket Management Server (`R17`)** with Bearer / `minecraft-v1` + `Origin` auth, CSPRNG secrets, 89 `rpc.discover` methods, 69 incoming + 21 outgoing methods, and **OpenSSL `wss://` TLS 1.2/1.3** (PKCS#12 `.p12`/`.pfx` and PEM keystores on both Linux and Windows).
- **Worldgen, Dimensions & Saves:** All 5 world presets (`Normal`, `Flat`, `LargeBiomes`, `Amplified`, `SingleBiome`) with strict `generator-settings` validation (`W23`), custom pack-defined dimensions (`W24`), full `/locate structure|biome|poi` (`A05`), datapack ZIP/folder reconciliation (`X01`), and deep two-way Anvil save exchange (leashes, recursive passengers, nested vehicle/container inventories, block-entity NBT, `SessionLock`, `DataVersion` guard).
- **Gameplay, Commands & Block Entities:** Full selector parity (`A06`: multi-`nbt=`, `advancements={...}`, `predicate=`), all-49 block-entity `getUpdateTag`/`getUpdatePacket` sync (`B06`), `PistonStructureResolver` & `MovingPiston` parity (`B15`), `/compute`, `/fetchprofile`, `/posteffect`, `/debug`, `/perf`, `/jfr`, A15 edit packets, loot/advancement predicate reconciliation (`L01`/`L05`), and real-world mob AI (`M16`/`M19`/`M22`/`M25`/`M35`/`M36`).
- **Native Marrow Modded-Server Bridge:** Opt-in `--marrow-runtime <libmarrow.so|marrow.dll>`, `--marrow-clot <pack.clot>`, and `--marrow-required` support implementing Marrow ABI v1 (`0.3.26`–`0.3.29`), 1-RTT Configuration `pack_sync` / `MHS1` / `MPS1` / `MCS1` handshake, zero-copy BLAKE3 `data_only` `.clot` streaming, `CmdRing` server execution, and `CFG_HOST_SYNC_CALL` synchronous host callbacks (`42` server `SyncOp` codecs), with zero overhead when disabled.

## Live measurements vs. official Java 26.4.1

Measured on the same 4-core Linux x86-64 desktop (`seed=34`, view distance `8`, simulation distance `3`, three disjoint 329-chunk Overworld views = `987` chunks):

| Measurement | Official Java 26.4.1 | `mc264-server-blood` |
| --- | ---: | ---: |
| First chunk after teleport | 796–1,152 ms | **149–205 ms** |
| Full 329-chunk view | 3.91–4.45 s | **2.00–2.10 s** |
| Peak server RSS | 1,283 MiB | **339 MiB** |
| Biome agreement (`97,026,048` cells) | baseline | **100.000% (0 diffs)** |
| Occupied block-state agreement | baseline (`0.166%` Java self-variance) | **99.811%** (`abs_height_delta`: `11,242` vs Java repeat `22,412`) |
| Determinism across repeated runs | `578/987` exact chunks | **987/987 exact (0 diffs)** |

Cross-dimension paired check on holdout seed `250748728133048522` (329 chunks per site, `0` biome diffs across all 3 dimensions):
- **End (`end_highlands`):** `329/329` exact chunks (**0.0000% diff**).
- **Nether (`basalt_deltas`):** `1.4882%` diff (`170/329` exact) — squarely inside Java `26.4.1`'s own `0.795%–1.746%` repeat variance band.
- **Overworld (`jagged_peaks`):** `130/329` exact (`0.3797%` diff, inside Java's `129–191` exact band).

## Build and run

The primary build host is **Linux x86-64** (supporting Linux AMD64, Linux ARM64, and cross-compiled Windows x86-64 targets). JDK 25 is used only on the preparation host to extract private vanilla 26.4.1 data and run Java-vs-native comparison suites. See [setup and first launch](docs/handoff.md#setup-and-first-launch) for full dependencies and EULA setup.

```bash
scripts/setup
scripts/check source
scripts/build amd64 server
build/mc264-server-amd64 --version

# Cross-compile self-contained Windows x86-64 binary (static OpenSSL)
scripts/build win64 server

# Cross-compile Linux ARM64 binary
scripts/build arm64 server
```

The Blood workspace lives in [engine/](engine/). Backward-compatible `build/bam-*` symlinks are created alongside `build/mc264-server-*` for legacy test and benchmark scripts.

## Origin and license

`mc264-server-blood` is forked from **Blood & Metal**, which is an independent fork of [BeichenMC](https://github.com/beichenmc/beichenmc) built with [Blood](https://github.com/anomalyco/blood). Original contributions use the [MIT license](LICENSE). Retain [LICENSE](LICENSE), [NOTICE](NOTICE), and [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES) when redistributing. Game files are separate; see the [Minecraft EULA](https://www.minecraft.net/en-us/eula) and [Usage Guidelines](https://www.minecraft.net/en-us/usage-guidelines).
