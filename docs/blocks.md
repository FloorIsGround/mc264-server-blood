# Block states in protocol 779

Blood & Metal includes all 37,840 states and 1,311 block types in Java
26.4.1. The native server reads [numeric registry metadata](../server/blocks_data.blood)
compiled into the executable. It needs no Java installation or game files.

## Names and properties

`named_state` accepts a short identifier or the `minecraft:` namespace.
Unspecified properties keep the block's default values. The parser rejects
unknown names, duplicated properties and unsupported values. For example,
`minecraft:oak_stairs[half=top,facing=east,waterlogged=true]` selects an
upside-down, east-facing stair containing water.

`state_name` returns the short block name. `state_property` reads a single
property and `with_property` changes one without resetting the rest.
[blocks.blood](../server/blocks.blood) maps property values to state IDs
using the spacing of states in the release registry. The generator verifies
each possible change for every source state with the library's `setValue`.

## Mapping and traits

The first 244 local indices preserve existing construction and terrain
states. Remaining local IDs and wire IDs form a reversible permutation.
`local_state` accepts a wire ID and checks bounds. `raw_state` converts a
valid local ID for chunk palettes and block updates. Local IDs fit in
unsigned 16 bits. A wire ID can exceed 32,767.

`state_traits` uses two indexed reads into deduplicated 32-state pages.
Each cell in a page describes one local state with the following bits.

| Bits | Meaning |
| --- | --- |
| 0 through 3 | Light attenuation |
| 4 through 7 | Light emission |
| 8 | Contains a fluid |
| 9 | Member of the motion-blocking tag |
| 10 | Leaves |
| 11 | Replaceable |
| 12 | Motion-blocking heightmap |
| 13 | Motion-blocking heightmap excluding leaves |
| 14 | Air, including cave air and void air |
| 15 | Has a block entity |

`state_fluid` returns 0 for empty, 1 for water including waterlogged
states, and 2 for lava. The generator checks this convention for every
fluid-bearing state.

## Placement and interactions

The item lookup covers the 1,686 item registry entries. It maps all
1,166 block items, including the 1,154 found in the ordinary creative
search tab. The other 12 include restricted or hidden items. A mapping
does not grant command execution or provide a block entity's contents.
Item zero represents an empty slot. Items without a block mapping return
no state. Placed leaves use the persistent variant.

[Placement](../server/blocks_placement.blood) selects the standing or wall
form for all 63 paired block items. It uses clicked direction, look angles,
hit height and water to select properties such as axis, facing, rotation,
stair half, slab type and waterlogging. Local interactions include wooden
and copper doors and trapdoors, fence gates, levers, detector inversion,
repeater delay, comparator mode and note index.

Paired placements include beds, doors and tall plants. Breaking a valid
pair removes its matching half. Merging two slabs produces a dry double
slab. Fences, walls, gates, panes, bars and stairs recompute nearby
connections on edits. [Support and gravity](support.md) covers attachments
and falling blocks. The server handles contents for [signs](signs.md) and
[selected containers](containers.md).

When a chunk includes a block entity, its position and type must be
present in the packet even if no additional data is needed for rendering.
The Java check verifies completeness, type, position and uniqueness.
Registering a block entity does not implement that block's server logic.
Custom item components, specialized inventories and many interactions
remain incomplete. The six-face test below checks orientation and block
type independently of world simulation.

## Verification

With the local pinned server bundle and JDK 25 available as described in
[the compatibility guide](../tests/compat/README.md), run the following
from the project root.

```sh
scripts/workshop-blood test blocks_tests.blood
python3 -B tests/block_registry.py
```

The Python check builds an isolated native probe, then compares its output
with the original library through [BlockRegistryCheck.java](../tests/compat/BlockRegistryCheck.java).
It covers all state IDs and traits, default states and names, 7,625 single
property changes from defaults, every item mapping and 6,996 placement
faces. It also regenerates the table and compares it byte for byte.

To inspect regenerated data before replacing a table, write it to a
temporary file and compare it.

```sh
tests/compat/check.sh --blocks > .tools/blocks_candidate.blood
diff -u server/blocks_data.blood .tools/blocks_candidate.blood
```

Use `python3 -B tests/blocks.py HOST PORT` only against an empty,
disposable server. It edits blocks, leaves the area, verifies restored
states after reloading and clears the test edits.
