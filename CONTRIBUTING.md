# Continuing Blood & Metal

The original maintainer is stepping away. This repository is a starting point for forks. There is no guaranteed review queue. If you take a fork further, tell readers which releases you maintain and which protocol you target.

## Fix one observable difference

1. Pick an ID from the [checklist](docs/parity-779.md). Start with a small scenario that can fail on the existing build.
2. Record the input and the expected result on the official server. Include the exact version, seed, dimension, coordinates, difficulty, view and simulation distances, and any commands used to prepare the world.
3. Use a second observer if the bug involves packets, trades, damage, inventory or shared blocks. For persistence, save cleanly, reopen, and count the real items or entities on both sides.
4. Change the active code in [engine/](engine/README.md). Include a positive case and a control that should stay unchanged. Run [the focused checks](docs/handoff.md#quick-regression-path) and explain the scope of the result.
5. For generation, repeat the Java control on fresh worlds and keep new holdouts separate from seeds used to tune a change. Compare exact chunks, occupied states and biomes separately.

## Test another machine

Begin with a workload the machine can sustain. Record CPU model and architecture, RAM, storage, operating system, build, thread and chunk-worker settings, view, simulation distance and player count. Include thermal limits, swap and any throttling. The [terrain report](docs/performance-779.md) explains what to time.

Report time to first and full view, median and tail tick work, actual tick intervals, peak RSS and coverage during movement. State whether terrain came from a fresh world or a save. Keep separate runs on different hardware in separate tables. A server can maintain 20 TPS and still deliver chunks too slowly.

## What to share

Share small synthetic inputs, aggregate measurements, exact reproduction steps and a minimal patch. Do not post account or session information, credentials, JARs, runtime data, raw packet logs, proprietary game files, or real player saves. Keep LICENSE, NOTICE and THIRD_PARTY_NOTICES with redistributions. See [the release guide](README.md) for scope and origins.
