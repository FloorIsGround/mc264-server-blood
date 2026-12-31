# Attachment support and falling blocks

Blood & Metal checks support when a player places a block. A successful edit
also notifies nearby blocks that depend on the changed cell. Loading
generated terrain or opening an imported world does not schedule a scan.
The server leaves unrelated existing builds alone.

## Which blocks need support

The [support table](../server/support_data.blood) covers 277 block types
that depend on one adjacent cell. The table includes floor and wall
torches, buttons, levers, ladders, rails, lanterns, signs, pressure plates,
crops, saplings, flowers, carpets and the lower halves of doors. A hanging
lantern uses the cell above. A wall torch facing east uses the west cell.

For example, a floor torch can stand on a fence post. A rail needs a
stronger foundation. Both can stand on the legacy stone platform or a
grass block. Wheat requires farmland. Ordinary placement with unknown
support is refused. An explicit `/setblock` edit can author an otherwise
unsupported attachment. It will be checked if its supporting cell changes.

If the player removes the supporting cell, an attachment is checked again
at the next queue opportunity. A restored support, a replacement block or
a missing column cancels removal. A detached waterlogged block leaves
water. Double-height plants and doors remove a matching upper half while
preserving an unrelated block in that position.

## Gravity and update limits

The 23 gravity types are sand, red sand, gravel, the dragon egg, the three
anvil conditions and all 16 concrete powders. Placing one in midair or
removing its support starts a descent. Each update moves a block down by
one cell. The server sends ordinary block changes for the vacated and
occupied cells. A player occupying the destination delays movement.

Gravity only enters air. Liquids, plants, torches and other occupied cells
stop a fall. The protected spawn floor and bottom of the world are also
limits. There are no falling entities, impact damage, powder hydration
or item drops from a lost attachment. Crop support uses daylight and
does not model growth. Multi-neighbor survival conditions such as those
of scaffolding and sugar cane are outside this implementation.

The owner processes up to 64 queued positions each tick. Repeated
notifications for one position share a queue entry. At 4,096 queued
positions, additional distinct notifications are skipped and counted in
`World.support.skipped`. An affected block can then remain unchanged until
another nearby edit. Pending work temporarily retains its target column.
It never requests a missing neighbor. Work drains even while world age
is paused. A saved edit records the current block positions. The transient
queue is not persisted across a shutdown.

## Checks

[SupportRegistry.java](../tests/compat/SupportRegistry.java) calls the
pinned release library's public `canSurvive` method using one adjacent
state at a time. It groups the selected classes by orientation and
attachment mode, checks their support against all 37,840 possible states
and merges identical results into 23 predicates. The fixture supplies
daylight and no dynamic block entities. It does not start a Java server.

Run the following from the checkout with Blood and the pinned library
available.

```sh
scripts/workshop-blood test support_tests.blood
tests/compat/check.sh --support | cmp - server/support_data.blood
```

For an empty disposable TCP instance, run
`python3 -B tests/support.py HOST PORT`. The test places and removes a
wall torch, checks rejection of a torch on a bottom slab, watches sand
descend four cells and reloads the edited column.
