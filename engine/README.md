# mc264-server-blood engine

Open this directory as the Blood workspace and edit these sources directly.
From the project root, `scripts/blood` selects the pinned compiler, this
workspace and a project-local cache. It accepts `BAM_VANILLA_DATA` for the
private test runtime and passes it to older packages when needed.

| Area | Source |
| --- | --- |
| Process, scheduling, CLI | [bam](apps/bam/main.blood) |
| Performance panel | [bam.blood](pkg/xb_server/bam.blood) and [commands](pkg/xb_server/workshop.blood) |
| Terrain, decorations and cross-chunk dependencies | [pipeline](pkg/xb_worldgen/pipeline.blood) and [owner ordering](pkg/xb_worldgen/owner_order.blood) |
| Active worlds and region writes | [server](pkg/xb_server/) and [writer](pkg/xb_server/save_workers.blood) |
| Chunk lighting and encoding | [world core](pkg/xb_world_core/) |
| Biome and terrain math | [noise](pkg/xb_worldgen_noise/) |
| R17 JSON-RPC 2.0 management server (`ws://` / `wss://`) | [xb_mgmt](pkg/xb_mgmt/) and [xb_http_tls](pkg/xb_http_tls/) |
| Native Marrow runtime & `SyncOp` bridge | [xb_marrow](pkg/xb_marrow/) and [marrow_bridge](pkg/xb_server/marrow_bridge.blood) |
| Offline samples, ordered replay, and four-worker delivery | [bam_columns](apps/bam_columns/main.blood) |

## Development

```sh
scripts/check
scripts/build amd64 columns
scripts/build arm64 columns
scripts/blood --frozen test xb_worldgen -k "779 structure reference"
scripts/build amd64
scripts/check local
```

The standalone server binaries are `build/mc264-server-{amd64,arm64,win64.exe}`
(with compatibility symlinks `build/bam-{amd64,arm64,win64.exe}`), and the
inspector binaries are `build/mc264-server-columns-{amd64,arm64}`.
The release script reads [workspace.blood](workspace.blood) and
[package.lock](package.lock) and records the actual source hashes beside
the binary. Set `BAM_BUILD_DIR=build/candidate` to stage a private build
without replacing the normal output. Use that same setting for
`scripts/install-arm64` to upload it. Installation leaves the listener
alone. The service controller uses the default build when starting.

The desktop smoke test exercises both spellings of the playtest flag.
The optional commands run only when explicitly enabled. The performance
panel counts tick intervals using a monotonic timer. Its TPS covers the
latest 64 intervals, including networking and idle time. Processing time,
p95 and over-budget counts measure work inside the loop. A quick tick
can follow a late start. The save queue counts pending chunks and reports
an active batch separately.

The README and the 64×64 server icon use the [Foundry logo](../assets/logo.svg).
After editing the SVG, run these commands from the project root with ImageMagick
to refresh the README image, server icon and embedded server-list value.

```sh
magick assets/logo.svg -depth 8 -strip assets/logo.png
scripts/server-icon
scripts/server-icon --check
```

The build uses the embedded bytes, so deployments need no image library.

## Compatibility

The active application and its public CLI are maintained here. Existing
`xb_*` library identifiers, add-on ABI, protocol identifiers, Anvil fallback
keys and on-device storage paths are retained to keep imports and saves
compatible. The `--workshop-tools` spelling remains accepted. Use
`--playtest-tools` for new installations. The two small linked demo packages
are dependency targets of the existing static bridge. Native plug-in
loading stays off in the LAN profile.

The [MIT license](LICENSE) covers original Blood & Metal contributions.
[THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES) preserves the BeichenMC copyright
and MIT license. See [NOTICE](../NOTICE) for the base revision. The initial import
included this project's changes through historical patch 303. Development
after that point happens here. This handoff does not include the historical patch queue.
