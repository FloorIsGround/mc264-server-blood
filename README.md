# Blood & Metal

<a href="assets/logo.svg"><img src="assets/logo.png" alt="Blood &amp; Metal Foundry logo" width="152" align="right"></a>

**An experimental native server for Minecraft Java Edition 26.4.1, written in Blood. Seeking maintainers.**

BAM started with a question. Could a four-core Android TV box running Debian host a playable Java Edition world with less than 2 GiB of RAM? It did. Stock clients joined, players explored newly generated terrain, and a checkpointed Survival run reached the End and returned home. The broader goal is one server that scales from unusual low-power devices to large machines.

Active development by the original maintainer has ended. This is a source handoff for people who want to run experiments, reproduce the results or maintain a fork. There is no support commitment or public game server.

**Unofficial project. Mojang and Microsoft have no affiliation with BAM and have not approved it.** No game download, runtime pack, player data or world is included.

[Start here](docs/handoff.md) · [Performance and accuracy](docs/performance-779.md) · [Open work](docs/parity-779.md) · [Engine map](engine/README.md)

## What you can try

| Area | Evidence | Important limit |
| --- | --- | --- |
| Play | A stock 26.4.1 client reached [diamond tools](docs/mining-779.md). A [Survival protocol client](docs/expedition-779.md) continued through the Nether, stronghold, Dragon and credits. | The run used seed inspection, checkpoints and more than one build. Dragon combat is still predictable. |
| Terrain | The [new comparison](docs/performance-779.md) matched all sampled biome volumes and 99.869% of occupied block states. | Only 48.83% of compared chunks matched every block state. Decoration order and seed selection matter. |
| Saving | [Both writer orders](docs/exchange-779.md) were exercised on disposable Java and BAM saves across all three dimensions. | Many entity and block-entity fields, upgrades and crash recovery paths need testing. Keep your original world elsewhere. |
| Gameplay | [81 targeted observations](docs/swarm2-779.md) matched Java on the last ARM64 build across two courses. | The tests target particular fixes. They do not measure the fraction of the game implemented. |
| Multiplayer | [Network tests](docs/join-779.md) and [two-player interactions](docs/storage-779.md) run locally. | Real-account validation, signed chat and sustained multi-player load remain open. |

**Use loopback or a trusted, isolated LAN.** The local examples accept unverified player names. Keep the port private and use a disposable world. BAM is not ready to replace a public dedicated server or to be the only writer of an important save.

## Measured on the same desktop

One protocol client visited three fresh Overworld locations in three new worlds per server. Each server had the same four CPU cores, seed, view distance 8 and simulation distance 3. The table gives medians.

| Measurement | Official Java 26.4.1 | BAM |
| --- | ---: | ---: |
| First chunk after teleport | 802 ms | 156 ms |
| Full 329-chunk view | 3.903 s | 2.001 s |
| Peak server RSS through the route | 1,307 MiB | 351 MiB |

The full view arrived **49% sooner** in this test. That includes generation, encoding, packet scheduling and loopback delivery. Java and BAM perform different amounts of simulation work. This result cannot predict a busy world's TPS.

In a separate [lever test](docs/performance-779.md#lever-response-in-a-loaded-chunk), both servers returned the correct state and acknowledgement on all 144 measured clicks each. The median first block update took 25.618 ms on Java and 0.101 ms on BAM. BAM can process input between ticks. Timing-sensitive redstone still needs its own tests.

On the original TV box, an [earlier ARM64 build](docs/arm64-779.md) averaged 20 TPS during flight at 22 and 36 blocks/s. Mean delivered coverage fell from 94.62% to 78.91% as speed increased. The desktop comparison and the TV test answer different questions.

## Build and run

The build host is **Linux x86-64**. Output targets are **Linux AMD64 and ARM64**. The runtime is native. JDK 25 is used on the preparation host for private data and comparison tests. See [setup and first launch](docs/handoff.md#setup-and-first-launch) for dependencies, EULA handling and the loopback command.

```bash
scripts/setup
scripts/check source
scripts/build amd64 server
build/bam-amd64 --version
# For a Linux ARM64 target
scripts/build arm64 server
```

The primary workspace is [engine/](engine/). The old [workshop](docs/workshop.md) in `server/` is reference code with an incompatible save format. The test suite still uses its protocol tables. Historical build IDs in the research notes refer to pre-handoff revisions.

## Where a new maintainer can help

Start with the [handoff priorities](docs/handoff.md#where-to-start) and the [274-item checklist](docs/parity-779.md). Good first projects include a new terrain holdout, a save round trip with one more entity type, or repeating the delivery course on a different CPU. See [how to contribute evidence or start a fork](CONTRIBUTING.md).

## Origin and license

BAM is an independent fork of [BeichenMC](https://github.com/beichenmc/beichenmc) built with [Blood](https://github.com/anomalyco/blood). It retains significant upstream code and adds its own networking, generation, gameplay, testing and ARM64 work. See [NOTICE](NOTICE) for the upstream revision.

Original contributions use the [MIT license](LICENSE). Retain [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES), NOTICE and LICENSE when redistributing. Game files are separate. See the [Minecraft EULA](https://www.minecraft.net/en-us/eula) and [Usage Guidelines](https://www.minecraft.net/en-us/usage-guidelines).
