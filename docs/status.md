# Workshop implementation and verification

This covers the retired [original workshop](workshop.md) and its
standalone Overworld. Use the [primary server guide](../README.md)
and [release comparisons](preview.md) for the active Blood & Metal
engine, which uses a separate Anvil save.

## Four-core design

1. The network thread owns the world, player sessions and simulation. One
   nonblocking poll handles the listener, stop signal and up to 14 sockets,
   including eight players. Each peer has traffic limits and a bounded
   send queue. With no players or pending work the listener sleeps.
2. The simulation targets 20 ticks per second. It advances game ticks and
   daylight only with players present. Missed deadlines appear in the
   five-second tick statistics. The server skips catch-up bursts.
3. One to four terrain workers generate, load, light, encode, compress and
   save columns. A worker has no access to a socket or live mutable column.
   Jobs carry immutable inputs or owned buffers. Each result carries its
   revision. A late result cannot overwrite a newer edit or light update.
4. The scheduler refills the queue between ticks during travel. Centers take
   priority. Waiting players rotate and share one job per coordinate.
   Per-client batch acknowledgements regulate delivery independently.
   The view includes a rounded margin observed in the Java server.
5. Overlapping views share resident data. Uniform sections occupy one
   value. Edited columns stay resident until their newest version is
   durable. Clean columns outside every active view are evicted except
   for spawn and work in progress. Workers release large groups of
   retired columns to avoid blocking the next tick.
6. Writes coalesce by column. On transient failure the server retries.
   SIGINT and SIGTERM drain the worker queue and flush newer revisions
   before acknowledging shutdown. See [storage and migration](storage.md).

## Measurements

These results come from the four-core ARM64 Debian 13 box with about
1.9 GiB of RAM and no swap. They are observations of specific workloads.
The Wi-Fi route includes network and client acknowledgement time.
The CPU probe excludes the network.

| Change | Workload | Observed result |
| --- | --- | --- |
| Packed sections | Eight synthetic clients in separated views at distance 8 | Peak RSS fell from 319 to 176 MiB. |
| Separate planes for saved columns | 329 complete Java columns, three samples per build | Median RSS fell from 69.5 to 48.1 MiB. |
| Scheduling only on changes | Eight stationary clients and 2,633 resident columns, six samples per build | Median CPU use fell from 5.44% to 1.00% of one core. Both builds sustained 20 TPS. |
| Four workers | One distance-8 route after the scheduling change, three runs | Median 3.64 s for 1,392 arrivals, 1,063 removals and 329 final columns. The chunk digest was unchanged. |

The later workshop release `3a63e4cf4e7f` gave the following medians
on the same device. A 361-column CPU run used the same seed in every
configuration and returned CRC 1816119184. Each route delivered 1,392
columns and removed 1,063, ending with 329. Every run returned the same
terrain hash. Three and four threads gave similar end-to-end times.

| Workshop threads | Generate, encode and compress 361 columns | Distance-8 route |
| ---: | ---: | ---: |
| 1 | 1,220 ms | 6.016 s |
| 2 | 675 ms | 4.221 s |
| 3 | 485 ms | 3.570 s |
| 4 | 389 ms | 3.584 s |

With eight connected clients the workshop peaked at 186,432 KiB RSS
with 2,633 columns. Its counter returned to 329 resident columns.
The server reported 20 TPS. The longest sampled tick took 56 ms.

Use `scripts/probe`, `scripts/route-comparison` and `scripts/test-load`
only on a disposable test instance. The comparison scripts restart the
test instance. Stop competing workloads first. Keep the live world separate.

## What was checked

- The original 26.4.1 dedicated server and the ARM64 build agreed at all
  17 measured view changes. They delivered, retained and unloaded the
  same coordinate sets, including signed boundaries and disjoint travel.
  Batch counts and ordering can differ. The Java client receives the
  server radius at login. Smaller client settings change the delivery area.
- The 34 registry key lists and memberships of 807 tags matched. The
  difficulty, border, held slot, health, XP, abilities and loading event matched by
  payload. Both initialized an Overworld spawn. Initial coordinates,
  available dimensions and command sets differ.
- The test compared 70 block states after 42 creative actions.
  Corner lighting agreed for 605 sampled positions per channel after
  lamp placement and removal. This is a local test of two channels.
- The seed-34 terrain comparison covers 98 common chunks and 25,088
  surface samples. Mean absolute height difference was 27.7 blocks.
  No whole block column matched. The independent native generator cannot
  recreate Java terrain from a seed.
- In both [read-only preview and durable conversion](anvil.md), 441 saved Java columns
  matched a separate decoder over TCP on both architectures. All
  43,352,064 block states and the same number of biome IDs agreed.
  The input region files retained their hashes.
- The player comparison matched the Java results for 16 actions, including
  equipment, hand swaps, movement endpoints, skin configuration and swings.
  It excludes initial inventories and differences in interpolation timing.
  Two-client tests also covered [paired chests](containers.md),
  [boat steering](boats.md) and [cross-column irrigation](farming.md).
- The stock client rendered native terrain, players, goats, rabbits and other passive animals,
  restored signs and chest inventories on ARM64. Tab completion worked
  for commands, item names and block properties. Setting midnight and
  noon changed the visible sky. The client used an isolated display,
  software rendering and a test identity.

The [verification guide](reference.md) explains the dedicated-server,
codec and stored-world comparisons.

## Current limits

- This build trusts supplied names and UUIDs. It lacks online account
  verification, encryption, secure chat, player permissions and bans.
  Every connected player can use all supported commands. Keep it on a
  trusted private network.
- Play is creative. Movement is mostly client-directed. Survival, hunger,
  crafting, combat between players, the Nether, the End, data packs and
  general command execution are absent. The command tree advertises
  the supported local syntax. A client can suggest an item whose behavior
  has no implementation.
- [Block state coverage](blocks.md) is wider than behavior coverage.
  Lighting handles direct faces and a second relay for corners. Arbitrary
  light paths and dynamic block behavior can differ from Java.
- [Animals](entities.md) have local steering. Item entities, orbs, fluid
  interactions and hitboxes have simplified physics. See the individual
  feature guides for limits.
- Java region preview reads complete Overworld columns. It leaves the
  original files untouched. It does not import saved entities, contents,
  scheduled ticks or player data.
