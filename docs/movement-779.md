# Movement and spectator generation in 26.4.1

The [movement lab](../tests/bam_movement_checks.py) matched 27 observations and
the [two-player spectator lab](../tests/bam_spectator_chunks.py) matched six more
against the supplied Java server. Both native executables used the engine at
`8f1486c`. These 33 checks bring the [serial comparison](../tests/bam_comparisons.py)
to 796 observations per architecture. These include related cases and are not
a percentage of all game behavior.

## What the client saw

* At rest, a 10-block step in a single movement packet was accepted. A
  10.1-block step was corrected in all four modes. The probe inspected the
  resulting server position as well as the correction. Turning the player
  check off allowed the tested 18-block step. Diagonal and vertical checks
  also used all three components.
* Equipped airborne players could start a glide. The tests checked flags,
  pose, two points of wear after two seconds, landing, removal of wings and
  the near-broken cutoff. The gliding cases accepted a 17-block step and
  corrected 18. Both relevant rules could disable the gliding speed check.
  The [implementation](../engine/pkg/xb_server/movement_limits.blood) also
  accounts for velocity and caps the allowance from multiple movement
  packets in one server tick.
* With spectator generation off, a player could move to x=240.5 without
  loading the destination while another player kept spawn active. Turning
  generation back on restored the moving player's terrain. Turning it off
  again withheld the second distant destination. Creative restored it.
  The active window, position and destination availability were compared.
  Java also sent withdrawals for pending chunk sends. BAM had no such
  pending withdrawals on this route. Exact packet order remains open.

## ARM64 on the TV box

Seed 34, four workers, 1.8 GHz cap, view 8, simulation 3. Each leg collected
280 timed server ticks after setup. The probe used a setup teleport and a
return teleport, with real movement packets during the timed leg. It checked
a marker on return. A single reported TPS value can hide both late ticks
and missing outer chunks.

| Speed in blocks/s | TPS | P95 tick work | Max tick work | Over 50 ms | Mean cores | New chunks | Mean view coverage |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 22 | 20.00 | 31.04 ms | 54.11 ms | 3 | 2.93 | 425 | 94.57% |
| 36 | 20.00 | 37.87 ms | 53.57 ms | 2 | 3.60 | 610 | 78.70% |

No timed movement corrections or missing chunks in the nearest 3 by 3
were observed. The process peaked at 327 MiB. The full run, including
setup and return, had seven ticks above budget out of 866, and no failed
save images. This is a short Creative flight test. It cannot establish an
unbounded sustained speed or all Elytra physics.

The separate [mixed-mob test](../tests/bam_mob_load.py) used 400 ticks
per row. Each row ran at 20.00 TPS with zero measured ticks above 50 ms.

| Mobs | Seen moving | P95 tick work | Maximum |
| ---: | ---: | ---: | ---: |
| 16 | 15 | 12.36 ms | 38.48 ms |
| 32 | 31 | 8.42 ms | 22.66 ms |
| 64 | 63 | 11.58 ms | 29.24 ms |

Use the [release test instructions](commands-779.md) for the shared setup.
The full sweep includes both movement labs. To repeat just this group with
new result directories and a staged ARM64 executable, use the following.

```sh
set -eu
run=$(mktemp -d build/movement-check.XXXXXXXX)
python3 -B tests/bam_comparisons.py "$run/java" --reference --groups movement
for arch in amd64 arm64
do
    set --
    if [ "$arch" = arm64 ]; then set -- --host "$BAM_BOX"; fi
    python3 -B tests/bam_comparisons.py "$run/$arch" --exe "build/bam-$arch" --against "$run/java" --groups movement "$@"
done
```
