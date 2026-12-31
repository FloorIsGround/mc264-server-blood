# Inventory and storage in Java Edition 26.4.1

## Clicks and shared storage

The [menu revision logic](../engine/pkg/xb_server/menu_revisions.blood)
compares the client's predictions to server-owned contents. It tracks
the last revision a viewer received separately from the local change
counter used by equipment and recipe logic. Correct predictions suppress
redundant updates. A stale request gets one authoritative snapshot. Each
slot correction advances the revision. A cursor correction uses its own
packet. A request for the wrong window has no effect.

The gated tests below compare normalized client observations against the
supplied dedicated server. All **83** matched per native architecture.
They do not establish parity for all item combinations or all menu types.

| Probe | Observations | What it checks |
| --- | ---: | --- |
| [Personal inventory](../tests/bam_click_modes.py) | 39 | Picking up, splitting, right and left distribution, both collect directions, hotbar and offhand swaps, armor, Creative clone and drag, and slot and cursor drops |
| [Two viewers](../tests/bam_shared_storage.py) | 22 | Barrel contents, simultaneous shift-clicks, closing with a cursor stack, disconnect, reconnect, forced closure and restart |
| [Acknowledgements](../tests/bam_slot_acks.py) | 22 | Matching and incorrect predictions, stale revisions, omitted and extra slots, wrong windows and final totals in the personal inventory and barrel |

Two ordinary Survival players opened the same barrel while a separate
operator prepared the fixture. Both requested the five diamonds using
the earlier view. Exactly one player won the stack. The test allows either
winner. It also tracks the other 81 items across the barrel, both bags
and both cursors. Destroying the barrel closed both screens. The initial
ARM64 build matched 38 of 39, 21 of 22 and 8 of 22 respectively.
[Collecting partial stacks](../engine/pkg/xb_menu/collect.blood) now
respects direction and fill order.

## Creative inventory drops

The original click course checked the slots and cursor after Survival
drops. Creative uses a different packet. A negative slot in packet 57
asks the server to throw a stack. If it came from the hotbar, a separate
packet describes the remaining contents. Previously BAM accepted that
inventory update but skipped the throw. Removing items from the source
again in the throw handler would lose a second item.

The [drop comparison](../tests/bam_inventory_drops.py) checks what both
players see on the ground, what stays with the sender, the cursor, and
the receiving player's inventory. Before the fix the TV box lost all four
Creative cases. The four Survival actions and the check that a Survival
player cannot create items with the Creative packet already matched.
The [stock Creative test](../tests/bam_stock_drops.py) uses a separate
observer and mouse and keyboard inputs in a private 800 by 480 display.
It exercises Q, Ctrl+Q and a click outside the inventory.

The server checks the stack count against the effective limit before
throwing. Each accepted Creative throw adds 20 to a per-connection
counter. It drains by one per server frame. Requests at or above 1,480
are ignored. The item follows the normal throw, tracking and pickup path.

The stock Creative client on the ARM64 lab server sent one stone for Q,
five for Ctrl+Q and eleven dirt for the outside click. A second player
saw those three stacks. The separate pickup course recovered all 11 coal,
a single stone, all six dirt and an iron pickaxe with 27 damage, each in
its own Creative case. The original four Survival cases still worked.
The Survival guest could not create an item using the Creative packet.

To repeat the stock test with local client files, choose a fresh directory
and use the same isolated display prerequisites as the
[Survival route](settlement-779.md#fresh-survival).

```sh
python3 -B tests/bam_stock_drops.py build/creative-screen --exe build/bam-arm64 --host "$BOX"
```

## Returning to dirty regions

[The pressure test](../tests/bam_save_pressure.py) edits adjacent columns
on four sides of a region corner at X = 0 and Z = -512. It changes a
material and a numbered barrel slot in each column, leaves the view,
returns repeatedly, runs `save-all flush` and checks the stored blocks
and items after three stops and two restarts. All 13 observations matched
on both native architectures. A queue sample alone cannot establish
that a write and a manual save overlapped. In the first successful
desktop run the worker reported writing during both departures for
shutdown and manual save. The ARM64 samples showed pending entries
during both departures.

## What happens on an interrupted save

The changes in `c719061` cover the native save path. These tests have
different failure criteria from a Java packet comparison.

* Whole-file replacement uses the Blood filesystem's atomic, synchronized
  write directly. The previous extra rename of a fixed temporary path was
  outside that synchronization and could overwrite another file.
* The [region writer](../engine/pkg/xb_anvil/region.blood) checks sector
  ownership, bounds, codec selection, coordinates and duplicate entries
  before touching external chunks. Existing external files keep a
  compatible codec through a header change. The previous header and the
  replacement can both decode the new external payload.
* A [prepared region](../engine/pkg/xb_anvil/pending_region.blood)
  records the file identity, size and timestamps of the original and the
  private image. The game thread checks region ownership, current sequence
  and all file identities before the first rename. The
  [worker](../engine/pkg/xb_server/save_barrier.blood) synchronizes the
  directory before acknowledging the tickets. A later edit stays dirty.
  Cancellation prevents late work from installing an older image.
* Both the synchronous and background paths protect unreadable records.
  The server can still show temporary terrain after a logged read error.
  Treat such a column as unsaved. Recover the underlying file from a
  backup before playing there.

The same twelve fault cases ran against the previous writer and the
candidate. **Ten failed before, all twelve passed after.** Both versions
already passed low-space and direct write-error checks. The broader
27-case run also covered the directory barrier, existing region, network
and cancellation cases. Tests are in
[region faults](../engine/pkg/xb_anvil/region_fault_tests.blood),
[external publication](../engine/pkg/xb_anvil/region_publication_tests.blood),
[save protection](../engine/pkg/xb_server/save_guard_tests.blood) and
[save acknowledgement](../engine/pkg/xb_server/save_barrier_tests.blood).

These were simulated faults, including 24 interruption choices for each
of two completed write paths. No actual power loss was induced. The
identity check assumes one writer and ordinary filesystem semantics.
Different region files, external payloads, players and level metadata
do not participate in a single atomic transaction. An interrupted
multi-file operation can still expose a mixture of versions. Test real
process interruption and restart, lock contention and storage errors
on disposable copies before relying on crash recovery.

## Repeat the checks

Run the paired probes one target at a time with fresh output paths.
The TV command uses a staged release and a disposable world.

```sh
python3 -B tests/bam_comparisons.py build/storage-java --reference --groups inventory persistence
python3 -B tests/bam_comparisons.py build/storage-local --exe build/bam-amd64 --against build/storage-java --groups inventory persistence
python3 -B tests/bam_comparisons.py build/storage-arm --exe build/bam-arm64 --host "$TV" --against build/storage-java --groups inventory persistence
BLOOD_NO_VERDICT_CACHE=1 scripts/blood --frozen test xb_anvil xb_server -k '779 disk' -k '779 save tickets' --timeout 600
```
