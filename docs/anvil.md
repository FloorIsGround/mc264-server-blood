# Java 26.4.1 Overworld preview

Use a stable local copy of the Java world's
`dimensions/minecraft/overworld/region` directory. It must contain a complete
chunk at X = 0, Z = 0. Set `BLOOD_ANVIL_REGION` to this directory and omit
the Blood & Metal world file.

```sh
BLOOD_ANVIL_REGION="/path/to/world/dimensions/minecraft/overworld/region" \
    ./build/workshop-arm64 127.0.0.1:25565
```

**Edits last for the current session only.** The preview never writes
region files. Keep the source offline or use a snapshot because the reader
does not lock out another writer. It reads block states and biome IDs.
Entities, block entity contents, scheduled ticks, structures, saved light,
player data and world settings are outside this reader. Blood & Metal computes
lighting and heightmaps from decoded states.

Missing chunks and recognized unfinished chunks use Blood & Metal generation.
The transition can be visible at the edge of the saved area. The seed
setting affects that generated terrain. Before compaction, source chunks
have 288 KiB of state and biome arrays each. Blood stores the two state
bytes and biome IDs separately, omits uniform sections and shares repeated
biome layers.
Reduce `BLOOD_VIEW_DISTANCE` to limit memory when previewing large worlds.

## Reader contract

[read_anvil](../server/anvil.blood) accepts a directory and signed chunk
coordinates. Its return value distinguishes three cases.

| Result | Meaning |
| --- | --- |
| `Some(AnvilColumn)` | A complete column, with local 16-bit state IDs and 8-bit wire biome IDs |
| `None` | Missing region file, unallocated slot or recognized unfinished record |
| `IoError` | File access failure, corrupt record or unsupported format |

Both arrays have 98,304 entries. Use `(y + 64) * 256 + z * 16 + x` with
block-local X and Z, and convert a local state to its protocol ID with
`raw_state`. The file stores 4,096 independent biome values per section.
Each palette index occupies a fixed number of low-to-high bits within a
big-endian 64-bit word. An index never straddles two words. Singleton
palettes omit the packed array.

The reader accepts DataVersion 5141 with the lowercase `status` field and
`minecraft:full` for complete records. It requires all 24 Overworld
sections numbered -4 through 19 and the built-in block and biome registries.
The recognized unfinished stages are `structure_starts`, `noise_biomes`,
`terrain` and `initialize_light` in the Minecraft namespace. Other statuses
produce an error.

The reader checks the requested sector extent against the file length and
the other slots. It reads the 4 KiB location table and up to 255 sectors
for one record. Only inline zlib compression is accepted. External records,
gzip, LZ4 and uncompressed records are unsupported. The zlib output limit
is 2 MiB per chunk. The [NBT reader](../server/anvil_nbt.blood) skips
unneeded fields without building a tree and limits nesting and list sizes.

## Offline verification

Use the [native probe](../tests/anvil_probe.py) from the project root.
It builds an isolated executable and tests synthetic regions, including
negative coordinates, non-default block properties, mixed biome palettes,
bad sector extents, mismatched coordinates and corrupt records. It can also
compare an existing region directory with a separate
[Python reader](../tests/anvil.py). No server or JVM is started.

```sh
python3 -B tests/anvil_probe.py
python3 -B tests/anvil_probe.py "$BLOOD_ANVIL_REGION" --chunk 0 0 --chunk -1 1
python3 -B tests/anvil_probe.py "$BLOOD_ANVIL_REGION" --all
```

The per-column output gives X, Z and two hexadecimal CRC-32 values. The
first covers big-endian 16-bit protocol state IDs, the second the biome
bytes. The independent readers use the same checked-in numeric registries.
A match tests region decoding and state translation. It does not verify
delivery over TCP, client rendering or gameplay.

## Network verification

Run `python3 -B tests/region_transport.py` against the retained seed-34
fixture or pass the directory as described by `--help`. Add
`--arm-host "$BOX" --measure` for the installed ARM64 executable. The
[transport test](reference.md#verify-saved-java-data-end-to-end) compares
the actual client data after encoding, eviction and re-entry. It checks
temporary edits separately from the unchanged input files.

## Durable conversion

Use `bam --import-overworld REGION-DIR NEW-WORLD` with a stable
copy of the stopped source. The imported world uses the same 26.4.1
reader as the preview. No listener is started. Conversion requires a
complete origin and accepts up to 262,144 complete columns. It ignores
the recognized unfinished stages, checks overlapping sectors and refuses
unsupported records. The output path, sibling directory and legacy backup
must all be unused. A failed conversion can leave a partial directory.
Keep the source intact and choose a new destination before retrying.

The importer checks the source location and timestamp tables again
after each region. Up to four workers decode and compress private column
buffers. The writer sorts each bounded group by region slot and appends
it to a new `terrain.bcr` file. It publishes a `BCW4` manifest only after
the base and index are durable. Hard-link publication requires a Linux
filesystem with hard-link support. Never replace a running world's base.

The manifest has the same generation version, seed and legacy fields
as `BCW3`, with a zero legacy flag and an additional index CRC-32 before
the manifest checksum. The index `terrain.bci` starts with `BCI1`, two
32-bit counts for complete and skipped columns and a 64-bit byte length.
Each 24-byte entry contains signed 32-bit X and Z, a 64-bit byte offset,
a 32-bit length and a CRC-32 over the compressed bytes. The terrain
file starts with `BCR1`. Every zlib payload contains 98,304 state high
bytes, 98,304 state low bytes and 98,304 biome bytes in that order.
Numeric fields are big-endian. The reader validates offsets and file
lengths at startup and verifies each compressed record when requested.

A known but corrupt column fails closed. A coordinate absent from the
index uses native generation. Edited positions store their differences
in the ordinary column files. Returning a block to its imported value
removes the override. Back up both terrain files with the whole save.

### Conversion checks

```sh
python3 -B tests/import_world.py
scripts/install-workshop "$BOX"
python3 -B tests/import_world.py --arm-host "$BOX"
```

The local run compares one and four workers, corrupts disposable copies,
and confirms the importer refuses an existing output. The ARM64 run
compares the three file hashes with the workstation and removes the
temporary source regions before opening the converted world. Both runs
check all 441 reference columns over TCP, edit a non-origin block,
evict it, restart, undo the change and restart once more.
