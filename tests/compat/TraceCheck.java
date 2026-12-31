import com.google.gson.JsonParser;
import io.netty.buffer.ByteBuf;
import io.netty.buffer.Unpooled;
import java.io.BufferedReader;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.BitSet;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.regex.Pattern;

import net.minecraft.SharedConstants;
import net.minecraft.core.Registry;
import net.minecraft.core.RegistrySynchronization.PackedRegistryEntry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.ProtocolInfo;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.common.ClientboundUpdateTagsPacket;
import net.minecraft.network.protocol.configuration.ClientboundFinishConfigurationPacket;
import net.minecraft.network.protocol.configuration.ClientboundRegistryDataPacket;
import net.minecraft.network.protocol.configuration.ClientboundSelectKnownPacks;
import net.minecraft.network.protocol.configuration.ConfigurationProtocols;
import net.minecraft.network.protocol.game.ClientboundAddEntityPacket;
import net.minecraft.network.protocol.game.ClientboundLevelChunkWithLightPacket;
import net.minecraft.network.protocol.game.ClientboundLoginPacket;
import net.minecraft.network.protocol.game.ClientboundRemoveEntitiesPacket;
import net.minecraft.network.protocol.game.ClientboundRespawnPacket;
import net.minecraft.network.protocol.game.ClientboundSetEntityDataPacket;
import net.minecraft.network.protocol.game.GameProtocols;
import net.minecraft.network.protocol.login.LoginProtocols;
import net.minecraft.network.protocol.status.StatusProtocols;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.resources.RegistryDataLoader;
import net.minecraft.resources.RegistryDataLoader.NetworkedRegistryData;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.Bootstrap;
import net.minecraft.server.RegistryLayer;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.repository.KnownPack;
import net.minecraft.server.packs.repository.ServerPacksSource;
import net.minecraft.server.packs.resources.FallbackResourceManager;
import net.minecraft.tags.TagLoader;
import net.minecraft.tags.TagNetworkSerialization.NetworkPayload;
import net.minecraft.util.SimpleBitStorage;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.PalettedContainerFactory;
import net.minecraft.world.level.levelgen.Heightmap;

/** Decode the test client's recording with the release's own packet codecs. */
public final class TraceCheck {
    private final Map<ResourceKey<? extends Registry<?>>, List<PackedRegistryEntry>> entries = new HashMap<>();
    private final Map<ResourceKey<? extends Registry<?>>, NetworkPayload> tags = new HashMap<>();
    private final Map<String, Integer> counts = new TreeMap<>();
    private ProtocolInfo<?> play;
    private PalettedContainerFactory palettes;
    private int sections;
    private int minimumY;
    private int playerId;
    private ExpectedColumns expected;
    private final Map<Integer, String> tracked = new HashMap<>();
    private final Map<String, Map<Integer, Integer>> serializers = new HashMap<>();
    private int checkedFields;
    private int unknownEntities;

    private void loadEntityData(Path source) throws IOException {
        var report = JsonParser.parseString(Files.readString(source)).getAsJsonObject();
        var classes = report.getAsJsonObject("accessors");
        for (var entry : report.getAsJsonObject("types").entrySet()) {
            var fields = new HashMap<Integer, Integer>();
            for (var parent : entry.getValue().getAsJsonArray()) {
                for (var slot : classes.getAsJsonArray(parent.getAsString())) {
                    var data = slot.getAsJsonObject();
                    int index = data.get("id").getAsInt(), serializer = data.get("serializer").getAsInt();
                    var previous = fields.put(index, serializer);
                    if (previous != null && previous != serializer) {
                        throw new IllegalArgumentException("Ambiguous metadata slot " + entry.getKey() + "/" + index);
                    }
                }
            }
            serializers.put(entry.getKey(), fields);
        }
        if (serializers.get("player").get(15) != 42) throw new IllegalArgumentException("Expected protocol 779 metadata");
    }

    // A packet with a valid serializer can still fail in the client when
    // the target entity declares a different serializer for that slot.
    private void verifyMetadata(ClientboundSetEntityDataPacket packet) {
        String type = tracked.get(packet.id());
        if (type == null) {
            ++unknownEntities;
            return;
        }
        var schema = serializers.get(type);
        for (var value : packet.packedItems()) {
            Integer required = schema == null ? null : schema.get(value.id());
            if (schema == null && type.equals("player") && value.id() == 15) required = 42;
            if (schema == null && required == null) continue;
            int actual = EntityDataSerializers.getSerializedId(value.serializer());
            if (required == null || required != actual) {
                throw new IllegalArgumentException(type + " entity " + packet.id() + " field " + value.id()
                    + " needs serializer " + required + ", received " + actual);
            }
            ++checkedFields;
        }
    }

    // One local ID per block, followed by one biome ID per 4x4x4 region.
    // The network in 779 stores the expanded biome field at full resolution.
    private static final class ExpectedColumns {
        private final ByteBuffer bytes;
        private final List<Integer> states = new ArrayList<>();

        ExpectedColumns(Path file, Path server) throws IOException {
            bytes = ByteBuffer.wrap(Files.readAllBytes(file));
            var row = Pattern.compile("(?m)^\\s*\\(\\d+, \\d+, (\\d+)\\),");
            for (String name : List.of("materials.blood", "natural.blood")) {
                var matches = row.matcher(Files.readString(server.resolve(name)));
                while (matches.find()) states.add(Integer.parseInt(matches.group(1)));
            }
        }

        void check(LevelChunkSection[] layers, PalettedContainerFactory factory) {
            var ids = factory.biomeStrategy().globalMap();
            var cells = bytes.slice(bytes.position(), layers.length * 4096);
            int start = bytes.position() + cells.capacity();
            var biomes = bytes.slice(start, layers.length * 64);
            bytes.position(start + biomes.capacity());
            for (int idx = 0; idx < cells.capacity(); idx++) {
                var layer = layers[idx / 4096];
                int x = idx % 16;
                int z = idx / 16 % 16;
                int y = idx / 256;
                int state = Block.getId(layer.getBlockState(x, y % 16, z));
                int biome = ids.getIdOrThrow(layer.getBiome(x, y % 16, z));
                int region = y / 4 * 16 + z / 4 * 4 + x / 4;
                if (state != states.get(Byte.toUnsignedInt(cells.get(idx)))) {
                    throw new IllegalArgumentException("Block state mismatch at cell " + idx);
                }
                if (biome != Byte.toUnsignedInt(biomes.get(region))) {
                    throw new IllegalArgumentException("Biome mismatch at cell " + idx + " in region " + region);
                }
            }
        }
    }

    private void finishConfiguration() {
        var layers = RegistryLayer.createRegistryAccess();
        var base = layers.getLayer(RegistryLayer.STATIC);
        var pending = new ArrayList<Registry.PendingTags<?>>();
        base.registries().forEach(entry -> {
            var payload = tags.get(entry.key());
            if (payload != null) pending.add(resolveTags(entry.value(), payload));
        });
        var network = new HashMap<ResourceKey<? extends Registry<?>>, NetworkedRegistryData>();
        entries.forEach((key, list) ->
            network.put(key, new NetworkedRegistryData(list, tags.getOrDefault(key, NetworkPayload.EMPTY))));
        // Resolve absent inline entries from the release's own core pack.
        var resources = new FallbackResourceManager(PackType.SERVER_DATA, "minecraft");
        resources.push(ServerPacksSource.createVanillaPackSource().fullResources());
        var loaded = RegistryDataLoader.load(network, resources, TagLoader.buildUpdatedLookups(base, pending),
            RegistryDataLoader.SYNCHRONIZED_REGISTRIES, Runnable::run).join();
        pending.forEach(Registry.PendingTags::apply);
        var registries = layers.replaceFrom(RegistryLayer.WORLD, loaded).compositeAccess();
        // Item defaults need additional tag lookups after the registry data has loaded.
        BuiltInRegistries.DATA_COMPONENT_INITIALIZERS.build(registries).forEach(group -> group.apply());
        play = GameProtocols.CLIENTBOUND_TEMPLATE.bind(RegistryFriendlyByteBuf.decorator(registries));
        palettes = PalettedContainerFactory.create(registries);
        sections = 0;
        minimumY = 0;
        entries.clear();
        tags.clear();
    }

    private static <T> Registry.PendingTags<T> resolveTags(Registry<T> registry, NetworkPayload payload) {
        return registry.prepareTagReload(payload.resolve(registry));
    }

    private void verifyLight(BitSet filled, BitSet empty, List<byte[]> updates) {
        if (filled.intersects(empty) || filled.length() > sections + 2 || empty.length() > sections + 2
                || updates.size() != filled.cardinality() || updates.stream().anyMatch(a -> a.length != 2048)) {
            throw new IllegalArgumentException("Inconsistent light masks or section lengths");
        }
    }

    private static void verifyHeights(LevelChunkSection[] layers, Heightmap.Types type, long[] words) {
        int width = Integer.SIZE - Integer.numberOfLeadingZeros(layers.length * 16);
        var stored = new SimpleBitStorage(width, 256, words);
        for (int column = 0; column < 256; ++column) {
            int height = 0;
            scan:
            for (int i = layers.length - 1; i >= 0; --i) {
                if (layers[i].hasOnlyAir()) continue;
                for (int y = 15; y >= 0; --y) {
                    if (type.isOpaque().test(layers[i].getBlockState(column % 16, y, column / 16))) {
                        height = i * 16 + y + 1;
                        break scan;
                    }
                }
            }
            if (stored.get(column) != height) {
                throw new IllegalArgumentException(type + " height mismatch at column " + column + ": stored " + stored.get(column) + ", computed " + height);
            }
        }
    }

    // The outer packet codec treats the section buffer as opaque bytes.
    private void checkChunk(ClientboundLevelChunkWithLightPacket chunk) {
        if (sections == 0) throw new IllegalStateException("Expected play login before chunks");
        var data = chunk.chunkData().getReadBuffer();
        var layers = new LevelChunkSection[sections];
        int[] expectedEntities = {0};
        try {
            for (int i = 0; i < sections; ++i) {
                var section = new LevelChunkSection(palettes);
                int position = data.readerIndex();
                section.read(data);
                layers[i] = section;
                int[] counts = new int[2];
                section.getStates().count((state, n) -> {
                    if (!state.isAir()) counts[0] += n;
                    if (!state.getFluidState().isEmpty()) counts[1] += n;
                    if (state.hasBlockEntity()) expectedEntities[0] += n;
                });
                if (counts[0] != data.getUnsignedShort(position)
                        || counts[1] != data.getUnsignedShort(position + 2)) {
                    throw new IllegalArgumentException("Block or fluid count disagrees with palette at " + i);
                }
            }
            if (data.isReadable()) {
                throw new IllegalArgumentException("Trailing chunk section bytes " + data.readableBytes());
            }
        } finally {
            data.release();
        }
        var registrations = new java.util.BitSet();
        chunk.chunkData().forEachBlockEntityTag(chunk.x(), chunk.z(), (pos, type, tag) -> {
            int x = pos.getX() & 15, z = pos.getZ() & 15, y = pos.getY() - minimumY;
            int index = y * 256 + z * 16 + x;
            if ((pos.getX() >> 4) != chunk.x() || (pos.getZ() >> 4) != chunk.z()
                    || y < 0 || y >= sections * 16 || registrations.get(index)
                    || !type.isValid(layers[y / 16].getBlockState(x, y & 15, z))) {
                throw new IllegalArgumentException("Invalid block entity at " + pos);
            }
            registrations.set(index);
        });
        if (registrations.cardinality() != expectedEntities[0]) {
            throw new IllegalArgumentException("Expected " + expectedEntities[0] + " block entities but got "
                + registrations.cardinality() + " in " + chunk.x() + "," + chunk.z());
        }
        if (expected != null) expected.check(layers, palettes);
        var maps = chunk.chunkData().getHeightmaps();
        for (var type : Heightmap.Types.values()) {
            if (type.sendToClient() && !maps.containsKey(type)) {
                throw new IllegalArgumentException("Missing heightmap " + type);
            }
        }
        maps.forEach((type, words) -> verifyHeights(layers, type, words));
        var light = chunk.lightData();
        verifyLight(light.skyYMask(), light.emptySkyYMask(), light.skyUpdates());
        verifyLight(light.blockYMask(), light.emptyBlockYMask(), light.blockUpdates());
    }

    private void accept(Packet<?> packet) {
        switch (packet) {
            case ClientboundSelectKnownPacks offer -> {
                if (!offer.knownPacks().contains(KnownPack.vanilla("core"))) {
                    throw new IllegalArgumentException("Expected this release's core pack");
                }
            }
            case ClientboundRegistryDataPacket registry -> {
                if (entries.put(registry.registry(), registry.entries()) != null) {
                    throw new IllegalArgumentException("Repeated registry " + registry.registry());
                }
            }
            case ClientboundUpdateTagsPacket update -> tags.putAll(update.tags());
            case ClientboundFinishConfigurationPacket finish -> finishConfiguration();
            case ClientboundLoginPacket join -> {
                var dimension = join.commonPlayerSpawnInfo().dimensionType().value();
                sections = dimension.height() / 16;
                minimumY = dimension.minY();
                playerId = join.playerId();
                tracked.clear();
                tracked.put(playerId, "player");
            }
            case ClientboundRespawnPacket respawn -> {
                if (sections == 0) throw new IllegalStateException("Respawn before login");
                var dimension = respawn.commonPlayerSpawnInfo().dimensionType().value();
                sections = dimension.height() / 16;
                minimumY = dimension.minY();
                tracked.clear();
                tracked.put(playerId, "player");
            }
            case ClientboundAddEntityPacket add ->
                tracked.put(add.getId(), BuiltInRegistries.ENTITY_TYPE.getKey(add.getType()).getPath());
            case ClientboundRemoveEntitiesPacket remove -> {
                for (int id : remove.entityIds()) tracked.remove(id);
            }
            case ClientboundSetEntityDataPacket meta -> verifyMetadata(meta);
            case ClientboundLevelChunkWithLightPacket chunk -> checkChunk(chunk);
            default -> {} // Other packets receive full outer codec and byte consumption checks.
        }
        counts.merge(packet.getClass().getSimpleName(), 1, Integer::sum);
    }

    private void read(String line) {
        int split = line.indexOf(' ');
        if (split < 1) throw new IllegalArgumentException("Expected state and packet hex");
        ProtocolInfo<?> protocol = switch (line.substring(0, split)) {
            case "status" -> StatusProtocols.CLIENTBOUND;
            case "login" -> LoginProtocols.CLIENTBOUND;
            case "configuration" -> ConfigurationProtocols.CLIENTBOUND;
            case "play" -> play;
            default -> throw new IllegalArgumentException("Unknown packet state");
        };
        if (protocol == null) throw new IllegalStateException("Missing configuration before play");
        ByteBuf buf = Unpooled.wrappedBuffer(HexFormat.of().parseHex(line, split + 1, line.length()));
        try {
            var packet = protocol.codec().decode(buf);
            if (buf.isReadable()) {
                throw new IllegalArgumentException(packet.type() + " left " + buf.readableBytes() + " bytes");
            }
            accept(packet);
        } finally {
            buf.release();
        }
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Expected protocol 779");
        Bootstrap.bootStrap();
        if (args.length >= 2 && args[0].equals("--traces")) {
            for (int i = 1; i < args.length; ++i) {
                var path = Path.of(args[i]);
                Bootstrap.realStdoutPrintln("Checking " + path.getFileName());
                checkFile(new String[]{args[i]});
            }
        } else {
            checkFile(args);
        }
    }

    // The launcher can reuse a single VM. Never reuse a trace's packet
    // state, negotiated registries or entity tracking across connections.
    private static void checkFile(String[] args) throws Exception {
        var check = new TraceCheck();
        var metadata = System.getenv("ENTITY_DATA");
        if (metadata != null && !metadata.isEmpty()) check.loadEntityData(Path.of(metadata));
        if (args.length == 3) check.expected = new ExpectedColumns(Path.of(args[1]), Path.of(args[2]));
        int count = 0;
        try (BufferedReader input = Files.newBufferedReader(Path.of(args[0]))) {
            for (String line; (line = input.readLine()) != null;) {
                ++count;
                try {
                    check.read(line);
                } catch (RuntimeException e) {
                    throw new IllegalArgumentException("Rejected trace line " + count, e);
                }
            }
        }
        if (count == 0 || !check.entries.isEmpty()) throw new IllegalArgumentException("Empty or incomplete trace");
        if (check.expected != null && check.expected.bytes.hasRemaining()) {
            throw new IllegalArgumentException("Unused reference column bytes " + check.expected.bytes.remaining());
        }
        Bootstrap.realStdoutPrintln("Protocol 779 decoded " + count + " packets, checked " + check.checkedFields
            + " entity fields, " + check.unknownEntities + " metadata packets without a known entity " + check.counts);
    }
}
