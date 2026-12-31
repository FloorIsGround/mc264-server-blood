# Power circuits

Place a lever, two pieces of redstone dust and a redstone lamp in a
straight line on a solid floor. Turning on the lever powers the first
wire at 15 and the second at 14. Turning it off drains the dust. The lamp
stays lit for four more simulation ticks. A new input during that delay
keeps the lamp lit.

## Supported behavior

* Levers toggle. Redstone blocks provide continuous power. Stone and
  polished blackstone buttons release after 20 simulation ticks. Wooden
  buttons release after 30. Pressing an active button again leaves the
  original deadline in place. Removing a button cancels its timer.
* Ordinary stone and wooden pressure plates react to a player's feet.
  The server checks at most four nearby cells per player. An active
  plate checks occupancy every 20 simulation ticks and releases when
  empty. Other entities and weighted plates do not drive circuits.
* Repeaters accept input from the rear and send full power forward.
  Clicking cycles delays of 2, 4, 6 and 8 simulation ticks. A shorter
  pulse lasts for the configured delay. An active repeater aimed into
  the side locks the current output until the side signal drops. For
  example, `repeater[facing=west,delay=2]` reads the west neighbor and
  powers its east neighbor after four ticks.
* Floor and wall redstone torches invert power at the mounting block
  after two simulation ticks. They send power away from the mount and
  can energize a solid block above. Eight off edges within 60 ticks
  trigger a 160-tick cooldown. The server keeps up to 1,024 recent
  torch histories in memory.
* Dust forms lines, corners, junctions and isolated crosses. Each wire
  after the first loses one level. A wire can climb one solid step with
  headroom or descend the same step. Changes can cross loaded chunk
  borders. A loop drains after its last power source is removed.
* A control can power neighbors directly or through its mounting block.
  Dust powers receivers below and along its connected arms. It can drive
  a receiver through one opaque block. Dust never feeds another wire
  through that block.
* Lamps respond to continuous power. Each rising edge switches a copper
  bulb, including the waxed and oxidized variants. The bulb keeps its
  light setting when power drops.
* Doors, trapdoors and gates open or close on a power change. Either
  half can power a matching door pair. An unrelated edit leaves a
  manually opened unpowered gate alone. The server preserves orientation,
  hinge, wall attachment and waterlogging.

## Work limits and persistence

Committed edits and player steps activate circuits. Terrain generation and
chunk loading never start a search for circuitry. Missing chunks are never
requested. An unavailable input can leave an existing
signal in place until a later edit with the area resident. While work is
pending, the owning column and its immediate ring are exempt from eviction
so a button can release after the last player leaves.

The [owner queue](../server/power.blood) deduplicates positions. A tick
evaluates up to 128 wires, 128 receivers and 64 expired timers. Dust
settles before and after delayed devices share their new outputs. Both
passes share the same evaluation budget. Each pass coalesces repeated
updates to a wire into one state change. Large builds may settle over
several ticks. Each position queue holds 4,096 entries and up to 1,024
timers can be active. Overflow increments
`World.power.skipped`. A missed notification can leave a circuit stale
until another edit. If no timer is available a lamp shuts off immediately
or a button requests an immediate release.

Changes use the same loaded-column checks, edit limits, block update
packets, light rebuilds and world saves as manual edits. Buttons and
pressure plates release even when world age is paused. Automatic torch,
repeater and player-contact updates apply only to edited blocks.

A clock stops when no player can see its active devices. A dormant
position retains no running timer or column. When a player receives
new chunks, the server rechecks up to 32 dormant positions per tick.
Up to 1,024 dormant devices can resume from their current inputs.
Pausing can lose a short pulse or interrupt a cooldown. Timers,
dormant positions and torch histories are absent from the save
format. A clock may need a nearby edit after server restart.

## Scope and checks

This implementation approximates conducting blocks with fully opaque
states. It does not model all shapes, dust dot selection, comparators,
pistons, observers or exact subtick ordering. The event queue can combine
several changes made in one tick.

Run the native state and behavior checks from the project root.

```sh
scripts/workshop-blood test power_tests.blood power_pulse_tests.blood --engine native
```

With a fresh disposable server listening on a loopback test port, run
`python3 -B tests/power.py 127.0.0.1 PORT`. The test places a circuit
across a chunk boundary, checks both players' block packets and a late
joiner's chunk data, switches the input to a button and removes the build.

Run `python3 -B tests/power_pulse.py 127.0.0.1 PORT` on a fresh disposable
server to check a two-player pressure plate circuit, a repeater delay
change, torch inversion and the ordered updates to a lamp across a
chunk boundary.
