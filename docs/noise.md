# Numeric terrain preview

This optional Blood & Metal build uses BeichenMC's compact Overworld density
and climate functions. The executable serves ordinary protocol 779 clients
directly. It accepts one optional listen address and runs in memory.
Disconnecting and rejoining the same process preserves edits. Stopping
the process discards them. **Use a separate address or port for this
preview.** It refuses world paths, imports and `BLOOD_ANVIL_REGION`.

## Build and try it

Run `scripts/setup` to prepare Blood 0.0.26. The preview draws the
following packages from `engine/pkg/` in this project. It uses `xb_math`,
`xb_rng` and `xb_worldgen_noise`. This route does not need any server JAR
or external game data. Run one compiler command at a time from the root.

```sh
scripts/build-noise check
scripts/build-noise test
scripts/build-noise amd64
python3 -B tests/noise.py
scripts/build-noise arm64
```

The AMD64 test starts disposable loopback instances on free ports and
checks login, travel, biome inspection, edit retention across eviction,
clean restart and rejection of persistent storage. The ARM64 product is
`build/bam-noise-arm64`, using the standard musl target. With
`qemu-aarch64` installed and both binaries built, `python3 -B tests/noise_arch.py`
compares heightmaps and terrain in all 49 spawn columns at seed 34. The
comparison excludes lighting, which arrives as neighboring chunks finish.

For a local desktop preview after building AMD64, run the following.

```sh
BLOOD_THREADS=1 BLOOD_VIEW_DISTANCE=2 BLOOD_SEED=34 \
  build/bam-noise-amd64 127.0.0.1:25576
```

Join `127.0.0.1:25576`. Try `/tp 512 0` for higher ground and
`/tp -512 0` for a lower coastal area on this seed. Use `/biome` to
inspect the current cell, `/locate biome forest` to search, and `/spawn`
to return to the clearing. This remains an offline server for trusted
networks.

## Generator boundary

[The stage script](../scripts/build-noise) creates a temporary Blood
workspace and copies the current production sources there. Checked
replacements select the alternate generation function at bootstrap and
inside workers, point biome searches at the same sampler and enforce
the in-memory CLI. Each hook must match exactly once. The stage is
removed when the compiler exits, and the normal server sources and
binaries remain untouched.

[The adapter](../noise/overworld.blood) constructs one seeded router and
one biome lookup per worker. Its density plan evaluates 1,225 shared
corners per column. We interpolate each vertical profile, shift the
compact router's height range toward Blood & Metal's sea level, retain the
spawn clearing and use the profile to cut underground cavities. Climate
samples select among 14 surface and two cave biome entries. The adapter
matches keys against Blood & Metal's own registry. Its block arrays contain
the same local material IDs used by the regular server.

Terrain covering, ore placement, vegetation, light, heightmaps, streaming
and client packets remain Blood & Metal logic. Tree crowns stay inside their
generating column. The adapter uses the mathematical preset. It implements
neither the data-backed BeichenMC pipeline nor Java seed parity. It has
no structure placement or matching Java aquifer simulation. Existing
worlds use their original generator and save format.

Numeric dependency credit belongs to XBeichen Contributors under the
MIT license. Retain the upstream copyright and license notice alongside
redistributed builds.
