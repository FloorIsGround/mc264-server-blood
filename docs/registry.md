# Java 26.4.1 configuration

Blood & Metal uses protocol 779. It identifies itself as `Blood & Metal` on the
`minecraft:brand` channel, offers `minecraft:vanilla` and asks for the
built-in `minecraft` / `core` / `26.4.1` pack. The response must confirm
that exact list. The client then resolves each registry key from its own
pack. The server sends no inline NBT and has no fallback for missing packs.

The 34 tables in [registry.blood](../server/registry.blood) assign 601
dynamic IDs by alphabetical key order within each registry. Biome ID 0
means badlands and ID 42 means plains. ID 0 means overworld in the
dimension type and world clock registries.

## Tag membership

[tags.blood](../server/tags.blood) lists 807 tag names in 16 registries,
with 20,180 member references. Each row contains a key followed by numeric
registry IDs. Ranges include both ends. A key alone denotes an empty tag.
The table keeps the public registry's member order within each tag.

[configuration.blood](../server/configuration.blood) expands the rows once
when preparing the cached login data. The client uses these tags to
resolve registry entries and item components. The block tag group refers
to the full block registry, independently of which blocks the server can
place. Supplying a tag does not implement its associated gameplay.

To verify the checked-in table, use JDK 25 and the local 26.4.1 server
bundle as described in the [compatibility checks](../tests/compat/README.md).

```sh
tests/compat/check.sh --tags | cmp - server/tags.blood
```

[TagTable.java](../tests/compat/TagTable.java) reads public registry and
tag APIs. It checks dynamic ID order, uses built-in IDs for static
registries and exports only names and numeric memberships. Ordinary builds
and the native server require no Java installation. The configuration
tests check all member bounds and uniqueness, compare the terrain masks
with the emitted IDs and verify a CRC-32 over the entire tag packet body.

## Block palette and heightmaps

The 244 compact block IDs fit in a byte. Other states use a wider numeric ID and a sparse override in native worlds. See [the complete registry](blocks.md). Indices 0 through 177 use the original
[construction palette](../server/materials.blood). The remaining entries in
[natural.blood](../server/natural.blood) add terrain, fluids,
vegetation, lighting and glass.
Generation reuses existing indices for common materials such as dirt and
stone. Each row identifies an inventory item, a block for tag membership
and a state for chunk data and updates. Air, water and lava have item ID
zero. Trees use persistent leaves and vertical logs. These are static
states, so the ID tables alone do not simulate growth, decay or fluid flow.

The two motion heightmaps include cells containing a fluid. One ignores
leaves. A third heightmap includes every non-air cell. The metadata tool
verifies the motion predicates against the release library for every
selected state. Light attenuation and emission use separate four-bit
fields. For example, water attenuates by one level and lava emits 15.

Each 16 by 16 chunk spans 384 layers, Y = -64 through 319. Protocol 779
encodes biome values at full block resolution. For mixed sections the
encoder expands 64 source regions into 4,096 palette indices, one per
block. Each region covers four blocks along each axis.

## Checking the identifiers

Normal builds use the checked-in table. With Python 3.11+ and a local copy
of the official 26.4.1 server bundle, run this from the project root.

```sh
python3 scripts/registry.py .tools/protocol/server.jar | cmp - server/registry.blood
```

The script checks the archive digest and reads the entry names. It also
accepts the embedded server JAR. It never executes Java or extracts files.
The [metadata and decoder checks](../tests/compat/README.md) use the
verified server bundle as a local Java library to check the material
and natural-state tables and decode network recordings.
For a version change, verify the registry list against
`RegistryDataLoader.SYNCHRONIZED_REGISTRIES` and the packet IDs against
`ConfigurationProtocols`. Run the [compatibility check](../tests/compat/check.sh)
on a trace containing a full configuration exchange. A successful decode
alone does not establish that a graphical client joined.
