# Edited water and lava

In a clear area, try `/setblock ~2 ~2 ~ water` or
`/setblock ~2 ~2 ~ lava`. Remove the source at the same coordinates
with `/setblock ~2 ~2 ~ air` while standing in the same place.
Nearby streams drain unless another source feeds them.

Water and lava fall into ordinary air first. Once they reach a floor,
water can travel seven horizontal steps and lava three. Each horizontal step costs one level for water or two for lava. A fall
restores vertical flow. Once the first falling cell is present, a suspended
source can spill into adjacent openings as well. Streams favor immediate
drops over flooding a shelf. A draining patch can weaken over several
updates before it disappears. A water source on a large flat floor
covers at most 113 cells, including its source. Lava covers 25.

Contact with pure water on any face turns an edited lava source into
obsidian and flowing lava into cobblestone. The server skips hardening
when a player occupies the target. A subsequent nearby edit can retry.
Fluid never replaces plants, containers or waterlogged builds.

## Scope and persistence

Only pure liquids in the column's edit records can start or feed a
stream. A nearby edit wakes them. Generated and imported liquids stay
where they are. Breaking a waterlogged block can release water.
Breaking a flowing water cell clears it, and an upstream source can
refill it.

Fluid states use the existing protocol 779 level values and ordinary
column edits. All players who have received the affected column see
block updates. The save includes the latest committed levels. A clean stop settles pending updates within the
[shutdown budget](storage.md#simulation-and-restart). A fresh nearby edit can wake
an interrupted stream.

The simulation stops at unloaded boundaries. It never requests terrain.
A later edit at a loaded boundary can extend the flow. This model omits
buckets, renewable sources, current forces, fire and temperature effects.

## Work limits

| Liquid | Interval | Cells checked per batch | Direct writes per batch |
| --- | --- | --- | --- |
| Water | 5 ticks | up to 32 | up to 16 |
| Lava | 30 ticks | up to 12 | up to 8 |

Up to eight contact reactions run separately per tick. Each liquid has a FIFO queue with up to 512 distinct positions. Together
they can hold work in up to 32 resident columns. Each external block or
support change touching an edited liquid permits up to 768 new cells.
The shared allowance caps at 2,304 outstanding cells and resets to zero
when both queues drain. Recession and hardening require no growth
allowance. New work that exceeds a limit waits for a later nearby edit
to wake that area. The timers can finish queued work while the gameplay
clock is paused.

## Checks

Run these from the project root. The TCP test starts its own disposable
native servers on loopback, connects two viewers, restarts the saved
world and verifies the channel drains across a chunk boundary.

```sh
scripts/workshop-blood test fluids_tests.blood support_tests.blood play_tests.blood --engine native
scripts/build-workshop amd64
python3 -B tests/fluids.py
```
