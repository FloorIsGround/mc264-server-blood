# Empty servers and Survival break confirmations

## Server clock

BAM counts consecutive empty server frames. At 20 frames per configured
second, the default delay is 1,200 frames. On the threshold frame, the server
saves once if autosaving is enabled and skips simulation. The same rule applies
to an empty startup and the departure of the last player. A joining player
resets the counter. A tick sprint also resets it. Changing the tick rate
changes how much real time the delay takes.

A status query can still obtain a reply. Login deadlines, keepalives, chunk
retirement and pending writes continue. Game time, scheduled block ticks,
entities, weather and world plugins wait. The server preserves a manual
freeze and any pending step. A bounded run with `--max-ticks` counts server
frames, so an empty server can still reach its stop condition.

The file settings are `pause-when-empty-seconds` in `server.properties` and
`pause_when_empty_seconds` in `server.toml`. The latter takes precedence.
Set either to zero or a negative value to keep ticking.

## Block prediction

A stock client can hide a block immediately when the player finishes mining.
It retains the last authoritative state until the server acknowledges the
sequence. Previously BAM sent that acknowledgment before processing the
break. Both the miner and an observer eventually saw air, so a check made
only after settling could miss the error.

The [two-client probe](../tests/bam_break_delivery.py) captures the miner's
state when the sequence is acknowledged, then checks both players again.
On the old desktop and ARM64 builds the miner still had stone, dirt or a
torch at the acknowledgment. The same thing happened when breaking two
torches in rapid succession. The official 26.4.1 server had already sent
air in all four cases. Both servers kept a cancelled block and bedrock.

BAM now keeps the highest pending sequence per digging connection. World
updates go out before confirmation, including multi-block batches. A later
item use on that connection cannot confirm a prior dig early. Disconnecting
discards the pending sequence. The normal timing, tool, reach and permission
checks still apply. An early release can still require more mining time.

## Measured clocks

The reference was the supplied Java 26.4.1 dedicated server. The ARM64
build of `9e379be` ran on the four-core test device at 1.8 GHz, view 8 and
simulation 3. The Java and AMD64 loopback fixtures used view 3 and simulation 3.
The table shows game ticks from the last clock packet before disconnect
through the first packet on rejoin. These readings include connection
handling. A frame-level test separately checks the exact pause threshold.

| Setting in seconds | Real absence | Java | BAM ARM64 | BAM AMD64 |
| --- | ---: | ---: | ---: | ---: |
| Default (60) | 67 s | 1,201 | 1,199 | 1,199 |
| 2 | 9 s | 41 | 39 | 39 |
| 0 | 8 s | 166 | 161 | 156 |
| -1 | 8 s | 166 | 161 | 157 |

On a second departure with the two-second setting, each process stayed
empty for seven seconds and then stopped cleanly. The saved world had
advanced 41 ticks on Java and 39 on both native builds from the last clock packet.
All four status queries saw zero players. The next clock after login
advanced in every case. These are bounded timing checks, so matching
the tests does not imply identical packet timestamps.

One earlier AMD64 run on `15d3ba5` advanced 137 ticks over the eight
seconds with a setting of -1. The world kept ticking but missed the
150-tick lower bound. The repeat above used the same limits. The cause
of that slower run is unresolved. The never-joined AMD64 smoke test
found world age 19 in the automatic save at the one-second threshold.
The shutdown save still read 19 after 80 server frames.

For a separate item loss affecting Creative players, see the
[Creative inventory comparison](storage-779.md#creative-inventory-drops).

## Combined release checks

Both `9e379be` builds matched 191 observations each. We ran the 13 empty
server, six prediction and nine drop checks against the supplied Java
server for this change. The 83 click and storage and 80 mining and
ore checks used the saved Java captures for the same bundle. The three
release identifiers below are SHA-256 prefixes.

| Executable | Identifier |
| --- | --- |
| Java 26.4.1 bundle | `ca9ff6a1b27e` |
| ARM64 | `32728bdba019` |
| AMD64 | `2e4d343990d5` |

In the separate stock Survival test on the TV box, the miner knew the
block was air at confirmation for all three logs on both tries. The
first try collected only two before crafting and failed the inventory
assertion. It did not track item flight, so the cause of the missed pickup
is unknown. The repeat recorded one pickup per log without moving from
the mining position. The saved inventory contained two logs and one
crafting table. The test now checks pickup counts before crafting and
walks over the trunk site if needed. The saved inventory check is unchanged.

## Reproducing the comparison

Use a prepared private runtime, the accepted reference bundle and a fresh
output directory for each run. Stage the ARM64 executable before running on
the test device. Each test uses a separate disposable world.

```sh
python3 -B tests/bam_comparisons.py build/ref-idle --reference --groups drops prediction idle inventory mining
python3 -B tests/bam_comparisons.py build/pc-idle --exe build/bam-amd64 \
  --against build/ref-idle --groups drops prediction idle inventory mining
python3 -B tests/bam_comparisons.py build/box-idle --exe build/bam-arm64 --host "$BOX" \
  --against build/ref-idle --groups drops prediction idle inventory mining
```

The [idle test](../tests/bam_empty_pause.py) waits beyond the configured
delay, pings the empty world, reconnects, checks for a subsequent clock
packet and reads the saved age after another departure. It allows for
network and clock packet timing. The [Blood tests](../engine/pkg/xb_server/idle_tests.blood)
check the exact frame, two-player departure, tick controls, disabled
timeouts, configuration precedence and independent acknowledgments.
The [desktop smoke test](../tests/bam_smoke.py) also reads the world age
before stopping a never-joined process.
