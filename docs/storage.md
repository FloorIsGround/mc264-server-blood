# World storage

Open one world per server process and give it a single writer. Pass an empty
path for an in-memory world. For a persistent world, the parent directory
must already exist. Blood & Metal creates a manifest and a sibling directory
on first use. The creation seed is ignored on later opens.

For example, a world at `world.bcw` has these files.

| Path | Purpose |
| --- | --- |
| `world.bcw` | Generation settings and format version |
| `world.bcw.d/players.bcp` | Saved characters and inventories |
| `world.bcw.d/animals.bca` | Summoned animals |
| `world.bcw.d/terrain.bci`, `world.bcw.d/terrain.bcr` | Immutable base for converted Overworlds only |
| `world.bcw.d/clock.bct` | Active game ticks and daylight on clean shutdown |
| `world.bcw.d/c.-3.23.bce` | All edits for chunk X = -3, Z = 23 |
| `world.bcw.legacy.bak` | Unchanged original workshop file after a BCW1 or BCW2 import |

**Back up the manifest and its entire directory together after a clean stop.**
Include the legacy backup if present. A missing member of the manifest and
directory pair prevents startup. A missing individual chunk file means that
chunk has no edits. Losing such a file therefore loses the edits it contained.

Generated chunks create no files. The caller supplies the complete current
set of differences for each edited chunk. Restoring the generated contents
removes the chunk file. An explicit edit to air is distinct from no edit.
Serialize writes in update order for a given chunk. Each file replacement
uses a sibling temporary file, a stable file flush, rename and directory
flush. Deletion also flushes the directory. Changes spanning several chunks
can reach storage separately.

## Format

All integers are big-endian. The 19-byte BCW3 manifest contains four ASCII
bytes `BCW3`, a two-byte generator version (1), an eight-byte unsigned seed,
a one-byte legacy flag (0 or 1) and a four-byte CRC-32 over the first 15 bytes.
Reject unknown generator versions so unedited terrain cannot silently change.

### Clock

A new world starts at game tick zero with daylight at noon (6,000). Both
counters advance once per active tick. Only daylight changes when a player
uses `/time set` or `/time add`. A clean shutdown writes 24 bytes to
`clock.bct` after the chunk flush. The first four bytes are `BCT1`, followed
by unsigned 64-bit game ticks, unsigned 64-bit daylight and a 32-bit CRC-32
of the first 20 bytes. A missing clock uses the initial defaults. An invalid
clock prevents startup. A crash can lose clock changes since the last stop.

### Player profiles

The server indexes profiles by login UUID. A nil UUID uses the validated
case-folded login name. This is an identifier, with no ownership check.
Anyone with LAN access can claim another identity. Treat the directory
as private. A persistent world retains up to 512 profiles. Additional new
players receive a session-only warning.

`BCP1` stores the seed, legacy flag, 16-bit count, fixed 178-byte entries
and a CRC-32. Entries contain identity, three double coordinates, two
float angles, flight, selection, XP and 36 triples of a 16-bit wire state
and a byte count. The reader checks positions, stack limits, duplicate
identities and world metadata before applying any record.

If any profile carries an offhand item, the writer emits `BCP2`. Every entry
then has 181 bytes, including one extra state and count. The current build
reads both versions. It writes `BCP1` again when all offhands are empty.
For a rollback to older code, restore a complete pre-upgrade snapshot
to keep inventory, world and container revisions together.

The owner snapshots active players every 600 ticks and on logout. One
worker writes at most one profile snapshot at a time. A changed profile
stays dirty during an older write. Failures retry after two seconds.
Shutdown captures online players and flushes any newer records after
joining workers. A crash can lose recent changes. Containers and profiles
are separate files, so transferring an item is not a cross-file atomic
operation.

### Simulation and restart

A clean stop lets pending falls, flows and controls settle without
advancing player time or opening new columns. The stop budget is 32,768
steps or two seconds. If work remains, the server flushes the current
states and reports an unsuccessful shutdown. A process crash can leave
a transient update unfinished. See [circuits](power.md) for sleeping
devices and [summons](entities.md) for the bounded `BCA1` snapshot.

### Chunk records

A `BCE1` or `BCE2` header precedes a single zlib stream. In both formats
the first eight decompressed bytes are two signed 32-bit coordinates X, Z.
They must match the chunk file name. The records follow in input order.

| Format | Contents after the coordinates |
| --- | --- |
| `BCE1` | A 16-bit palette length, that many 32-bit state IDs, then one 24-bit cell index and 8-bit palette slot per edit |
| `BCE2` | One 24-bit cell index and 16-bit protocol state ID per edit |

The writer keeps the original `BCE1` encoding when every edited block fits
the first 244 local states. Otherwise it writes `BCE2` for the entire
chunk. This permits more than 256 states in one column. Restoring the last
extended state can return the file to `BCE1`. Older readers require a
backup from before any `BCE2` edits.

The cell index is `(y + 64) * 256 + z * 16 + x`, with local x and z from 0
to 15 and absolute y from -64 to 319. Each file holds 1 to 98,304 distinct
indices. Both formats store protocol 779 state IDs in the range 0 to
37,839. Changing protocol versions requires reviewing the state ID mapping.

Reads refuse symbolic links at the manifest, sidecar directory, backup
during migration and chunk file. Use a trusted parent directory. Chunk
files without block entities are limited to 512 KiB on disk. After decompression the limit is
394,250 bytes for `BCE1` and 491,528 bytes for `BCE2`. A malformed chunk
returns a load error, so callers must keep it intact and avoid substituting
generated terrain.

## Block entities

A nonempty sign or container and its owning block share one durable file.
The writer uses a `BCE3` envelope only when a column has extra records.
The envelope contains signed 32-bit X and Z, a 32-bit length, the previous
`BCE1` or `BCE2` state snapshot of that length, a 16-bit record count,
the records and a CRC-32 covering everything before the checksum.
The embedded state length may be zero when the underlying terrain already
contains the block.

Each record holds a 24-bit local cell index, an 8-bit kind (1 for signs,
2 for inventory), a 16-bit length and a versioned payload. The per-column
limits are 128 records and 65,536 total payload bytes. A single payload
can occupy at most 8,192 bytes. Duplicate indices, unknown versions,
malformed contents or a mismatch with the block type prevent the column
from loading. The server never rewrites an unreadable source.

Deleting the last record returns the file to a plain state snapshot.
Restoring the original terrain and removing all records removes the file.
An older executable cannot read a newer format. Restore matching backups
when rolling back. The transient world also retains sign and container
data across evictions, with an eight MiB payload budget.

## Importing a workshop

The first open validates the old file, writes and verifies a byte-for-byte
backup, then compares each of the 25 workshop chunks to its original flat
deck. The base deck is stone at y = 64 and air through y = 79. Only the
differences are saved, including holes. The legacy flag tells the generator
to preserve the deck under those edits.

The server replaces the legacy file with BCW3 only after all expected
chunk files have been verified. If migration stops early, open the original
world again with the same seed. The importer reuses identical files and
refuses a conflicting backup or chunk. In a conflict, preserve all copies
and compare them before attempting recovery. The legacy backup represents
the time of import and never receives later edits.

To verify an import before any further edits, run
`python3 tests/verify_migration.py world.bcw` from the project root.
The checker reads the original backup and compares all 102,400 workshop
cells with the deck and its saved overrides.
