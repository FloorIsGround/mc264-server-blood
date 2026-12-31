# Containers

Use the main hand on a chest, trapped chest, copper chest, barrel or
shulker box. A single block has 27 shared slots. Paired chests have 54.
Crouch with a block selected to place it against the container. Ender
chests are outside this shared inventory model.

Both screens also include 27 personal storage slots and nine hotbar
slots. Plain block items use the default protocol 779 stack
limits. Of the 1,166 supported items, 1,088 stack to 64, 43 stack to 16
and 35 must stay single. For example, signs and banners stack to 16,
while shulker boxes each use a full slot.

| Input | Effect |
| --- | --- |
| Left click | Pick up a stack, merge as much as fits, or swap with a different item. Click its source to cancel. |
| Right click | Pick up the larger half or place one held item. |
| Shift-click | Merge into existing stacks in the opposite inventory, then fill a free slot. Any excess stays at the source. |
| Number key 1 to 9 | Swap the entire menu slot with that hotbar slot. |
| Escape | Close the screen and release any unfinished pickup. |

The server accepts plain creative block stacks in the hotbar and main
inventory. Unsupported items, oversized stacks and custom components
receive a correction. Drag distribution, cloning and throwing from the
container screen are unsupported. Shulker boxes cannot contain other
shulker boxes. Opening a trapped chest has no redstone effect.

## Double chests

Place two matching chests side by side while looking in the same
direction. Both must face the same way and neither can already belong
to a pair. Regular, trapped and copper chests only join their own block
type, including the same oxidation and waxing state.

To keep a new chest separate, crouch while placing it on the floor.
To align and join one deliberately, crouch and place it against a
matching single chest's side. A plain `/setblock` placement can also join
a matching neighbor. Specify `chest[type=single]` to keep it separate.

Opening either half shows the same 54 shared slots. The right state owns
the top three rows and the left state owns the bottom three. Both chunks
must have reached the player. The server opens both lids for the first
viewer and closes them for the last. Changing either half closes every
viewer and releases their pending pickups.

**Empty the half you intend to break.** Its contents are deleted. The
other half keeps its own 27 slots and becomes a single chest. Rejoining
it puts those slots back on the appropriate side. If a partner's column
is unavailable, the server refuses a split until both sides are loaded.

Each half keeps a separate ordinary record in its owning column. A failed
second write rolls back the first before a viewer or save worker sees the
move. Column files are saved independently, so a forced stop during a
cross-column save can leave different revisions on disk. Use a clean
shutdown to flush both sides.

## Storage and multiplayer

A pickup hides the reserved quantity only for the person holding it.
Those items stay in the source slot until placement succeeds. Other
viewers can still move them. The first successful placement updates
all viewers, cancels conflicting pickups and invalidates earlier click
revisions. A full swap reserves the displaced stack at the source.
Swapping a split stack with a different item instead requires an empty
player slot to hold the displaced stack. Closing or disconnecting
releases any outstanding reservation.

Each click checks the current menu ID, revision, player inventory and stored contents.
The server computes the transfer from its own slots and sends a complete
snapshot, including the cursor. It ignores predicted item values. An
unsupported or stale click gets a correction. A failed storage write leaves
both inventories unchanged. Each player can open or click up to 12 times
per tick. Further clicks close the menu until the next tick.

The block must be in a delivered chunk within five blocks of the eye. The
server checks for motion-blocking cells along the line to its center.
Moving out of reach, losing visibility, teleporting or replacing the
block closes the menu. A first viewer opens the lid and the last viewer
closes it. Lid animations are transient.

In a saved world, committed items belong to the column's BCE3 record.
Version 1 stores a version byte and sorted entries containing a zero-based
slot and big-endian 16-bit protocol 779 block state ID. Each entry implies
one item. Version 2 adds a count byte to each entry and requires at most
109 bytes of payload. The writer uses version 1 whenever all occupied
slots contain one item. Emptying a container removes its record. Replacing
the underlying block type **deletes the contents** without item drops.
Move items out before breaking the block. Shulker box items do not carry
the placed block's inventory.

## Verification

The stack test starts two successive local servers on the same temporary
world and checks the stored quantities, two-viewer updates, split and
merge, item drops and partial pickup. The double-chest test moves items
between the columns at X = -1 and X = 0, checks concurrent viewers and
restarts twice to verify both directions of a split.

```sh
scripts/workshop-blood test chests_tests.blood packs_tests.blood containers_tests.blood entities_tests.blood tiles_tests.blood --engine native
scripts/build-workshop amd64
python3 -B tests/packs.py
python3 -B tests/chests.py --trace build/chests.txt
tests/compat/check.sh build/chests.txt
```

The container test edits blocks near spawn. Start a fresh, disposable
two-player instance on a test port. The optional final command checks the
captured server packets against the [protocol library](../tests/compat/README.md).

```sh
python3 tests/containers.py 127.0.0.1 25575 --trace build/containers.txt
tests/compat/check.sh build/containers.txt
```
