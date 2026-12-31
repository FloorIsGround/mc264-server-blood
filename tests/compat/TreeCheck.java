import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Set;
import java.util.Map;
import java.util.function.Predicate;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.Util;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.MultiNoiseBiomeSourceParameterLists;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.PalettedContainerFactory;
import net.minecraft.world.level.chunk.ProtoChunk;
import net.minecraft.world.level.chunk.UpgradeData;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.XoroshiroRandomSource;
import net.minecraft.world.level.levelgen.feature.TreeFeature;
import net.minecraft.world.level.levelgen.feature.FallenTreeFeature;
import net.minecraft.world.level.levelgen.feature.treedecorators.TreeDecorator;

/** Exercise the supplied Java features on the same flat test bed as the native tree probe. */
public final class TreeCheck {
    private final Map<BlockPos, BlockState> states = new HashMap<>();
    private final RegistryAccess data;
    private final ProtoChunk scratch;
    private final WorldgenRandom random;
    private final boolean swamp;
    private final String scenario;
    private static final Set<String> FEATURES = Set.of("""
        moss_patch moss_patch_ceiling clay_with_dripleaves clay_pool_with_dripleaves
        lush_caves_clay cave_vine cave_vine_in_moss sculk_vein
        sculk_patch_deep_dark sculk_patch_ancient_city large_dripstone pointed_dripstone
        dripstone_cluster iceberg_packed iceberg_blue ice_spike
        ice_crevasse sulfur_spike sulfur_spike_cluster
        forest_rock huge_red_mushroom huge_brown_mushroom disk_grass disk_sand
        """.strip().split("\\s+"));

    private final Set<BlockPos> paleTrunk = new HashSet<>();
    private final NoiseBasedChunkGenerator generator;
    private final long seed;
    private boolean pendingMoss;

    private TreeCheck(RegistryAccess registries, NoiseBasedChunkGenerator generator, long seed, String name) {
        this.generator = generator;
        this.seed = seed;
        scenario = name;
        pendingMoss = name.startsWith("pale_oak");
        data = registries;
        random = new WorldgenRandom(new XoroshiroRandomSource(seed));
        swamp = name.contains("mangrove");
        scratch = new ProtoChunk(new ChunkPos(0, 0), UpgradeData.EMPTY, LevelHeightAccessor.create(-64, 384),
                                 PalettedContainerFactory.create(data), null);
    }

    // The test level has no live ServerLevel. The moss decorator consults
    // the feature registry only after choosing a base and passing its roll.
    // Replay the shuffle on a separate stream and let the supplied patch
    // consume the original stream, with the actual Overworld generator.
    private RegistryAccess decorationRegistry() {
        if (!pendingMoss || paleTrunk.isEmpty()) return data;
        pendingMoss = false;
        var scratchRng = new WorldgenRandom(new XoroshiroRandomSource(seed));
        var ctx = new TreeDecorator.Context(world(), (p, s) -> {}, scratchRng, paleTrunk, Set.of(), Set.of());
        int before = random.getCount() - paleTrunk.size();
        for (int i = 0; i < before; i++) scratchRng.nextInt();
        var shuffled = Util.shuffledCopy(ctx.logs(), scratchRng);
        var anchor = shuffled.stream().min(Comparator.comparingInt(BlockPos::getY)).orElseThrow();
        if (scratchRng.nextFloat() >= 0.8f || scratchRng.getCount() != random.getCount()) {
            throw new AssertionError("Unexpected pale moss roll or draw count");
        }
        var patch = data.lookupOrThrow(Registries.FEATURE)
                .getValue(Identifier.withDefaultNamespace("pale_moss_patch"));
        patch.place(world(), generator, random, anchor.above());
        return RegistryAccess.EMPTY;
    }

    private BlockState base(BlockPos p) {
        if (scenario.equals("warm_ocean_vegetation")) {
            int h=seed%3==0?4:seed%3==1?9:17;
            return (p.getY()<64 ? Blocks.SAND : p.getY()<64+h ? Blocks.WATER : Blocks.AIR).defaultBlockState();
        }
        if (FEATURES.contains(scenario)) {
            int y = p.getY();
            if (scenario.startsWith("iceberg")) return (y<63 ? Blocks.WATER : Blocks.AIR).defaultBlockState();
            if (scenario.equals("ice_spike")) return (y<64 ? Blocks.SNOW_BLOCK : Blocks.AIR).defaultBlockState();
            if (scenario.equals("ice_crevasse")) return (y<64 ? Blocks.PACKED_ICE : Blocks.AIR).defaultBlockState();
            int offset = seed==88 || seed==1234 ? Math.floorDiv(p.getX()-8,4)+Math.floorDiv(p.getZ()-8,5) : 0;
            if (y>=81+offset || y<=63+offset) {
                if (scenario.startsWith("huge_")) return Blocks.GRASS_BLOCK.defaultBlockState();
                if (scenario.equals("disk_grass")) return Blocks.MUD.defaultBlockState();
                if (scenario.equals("disk_sand")) return Blocks.DIRT.defaultBlockState();
                return (scenario.startsWith("sulfur_") ? Blocks.SULFUR : Blocks.STONE).defaultBlockState();
            }
            return Blocks.AIR.defaultBlockState();
        }
        if (p.getY() < 63) return Blocks.DIRT.defaultBlockState();
        if (p.getY() == 63) return (swamp ? Blocks.MUD : Blocks.GRASS_BLOCK).defaultBlockState();
        return Blocks.AIR.defaultBlockState();
    }

    private BlockState get(BlockPos p) {
        return states.getOrDefault(p, base(p));
    }

    @SuppressWarnings("unchecked")
    private WorldGenLevel world() {
        return (WorldGenLevel) Proxy.newProxyInstance(getClass().getClassLoader(),
            new Class<?>[]{WorldGenLevel.class}, (self, method, args) -> switch (method.getName()) {
                case "getBlockState" -> get((BlockPos)args[0]);
                case "getFluidState" -> get((BlockPos)args[0]).getFluidState();
                case "isEmptyBlock" -> get((BlockPos)args[0]).isAir();
                case "isFluidAtPosition" -> ((Predicate<net.minecraft.world.level.material.FluidState>)args[1])
                        .test(get((BlockPos)args[0]).getFluidState());
                case "hasChunk" -> true;
                case "isStateAtPosition" -> ((Predicate<BlockState>)args[1]).test(get((BlockPos)args[0]));
                case "setBlock" -> {
                    var pos = ((BlockPos)args[0]).immutable();
                    var state = (BlockState)args[1];
                    var changed = get(pos) != state;
                    if (pendingMoss && (state.is(BlockTags.LOGS) || state.is(Blocks.DIRT))) paleTrunk.add(pos);
                    states.put(pos, state);
                    yield changed;
                }
                case "getBlockEntity" -> method.getReturnType() == java.util.Optional.class ? java.util.Optional.empty() : null;
                case "scheduleTick", "levelEvent", "playSound", "gameEvent", "playLocalSound" -> null;
                case "getSeed" -> 34L;
                case "getSeaLevel" -> 63;
                case "getMinY" -> -64;
                case "getHeight" -> {
                    if (args == null) yield 384;
                    var type = (net.minecraft.world.level.levelgen.Heightmap.Types)args[0];
                    int x = (int)args[1], z = (int)args[2], y = 120;
                    while (y > 55 && !type.isOpaque().test(get(new BlockPos(x, y, z)))) y--;
                    yield y + 1;
                }
                case "getRandom" -> random;
                case "getChunk" -> scratch;
                case "registryAccess" -> decorationRegistry();
                default -> {
                    if (method.isDefault()) yield InvocationHandler.invokeDefault(self, method, args);
                    throw new IllegalArgumentException(method.toString());
                }
            });
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var registries = MaterialTable.load();
        var registry = registries.lookupOrThrow(Registries.FEATURE);
        var settings = registries.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(NoiseGeneratorSettings.OVERWORLD);
        var preset = registries.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST)
                .getOrThrow(MultiNoiseBiomeSourceParameterLists.OVERWORLD);
        var generator = new NoiseBasedChunkGenerator(MultiNoiseBiomeSource.createFromPreset(preset), settings);
        if (args.length == 1 && args[0].equals("--flowers")) {
            var providers = registries.lookupOrThrow(Registries.BLOCK_STATE_PROVIDER);
            for (var name : java.util.List.of("flower_flower_forest", "flower_meadow", "flower_plain")) {
                var type = providers.getValue(net.minecraft.resources.Identifier.withDefaultNamespace(name));
                var check = new TreeCheck(registries, generator, 34, name);
                var area = check.world();
                for (int i=0; i<8192; i++) {
                    int k = i % 4096;
                    int x = i<4096 ? k-2048 : k*14519-29700000;
                    int y = (i*73)%384 - 64;
                    int z = i<4096 ? (k*769)%4096-2048 : 29500000-k*14411;
                    var state = type.getState(area,check.random,new BlockPos(x,y,z));
                    System.out.println("provider "+name+" "+i+" "+Block.getId(state)+" "+check.random.getCount());
                }
            }
            return;
        }
        boolean features = args.length!=0;
        boolean reefs = features && args[0].equals("--reefs");
        for (var key : registry.keySet().stream().sorted().toList()) {
            var f = registry.getValue(key);
            String name=key.getPath();
            if (reefs) {
                if (!name.equals("warm_ocean_vegetation")) continue;
            } else if (features) {
                if (!FEATURES.contains(name)) continue;
                if (!args[0].equals("--features") && !java.util.Arrays.asList(args).contains(name)) continue;
            } else if (!(f instanceof TreeFeature || f instanceof FallenTreeFeature)) continue;
            long[] seeds = reefs ? java.util.stream.LongStream.range(1,257).toArray() : new long[]{1,34,88,1234};
            for (long seed : seeds) {
                var t = new TreeCheck(registries, generator, seed, key.getPath());
                int y = name.contains("ceiling") || name.startsWith("cave_vine") ? 80 :
                    name.contains("cluster") || name.equals("large_dripstone") ? 71 : 64;
                boolean ok = f.place(t.world(), generator, t.random, new BlockPos(8, y, 8));
                var out = new StringBuilder((features ? "feature " : "tree ") + key + " " + seed + " " + ok + " " + t.random.nextInt());
                t.states.forEach((p, state) -> {
                    if (state != t.base(p)) out.append(" ").append(p.getX()).append(",").append(p.getY())
                        .append(",").append(p.getZ()).append(",").append(Block.getId(state));
                });
                System.out.println(out);
            }
        }
    }
}
