import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.BitSet;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Set;

import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.FallingBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.DoubleBlockHalf;

/** Measure single-neighbor support using public 779 canSurvive queries.
 * Multi-neighbor plants and time-dependent behavior are outside this table. */
public final class SupportRegistry {
    private static final Set<String> TYPES = Set.of("""
        TorchBlock WallTorchBlock RedstoneTorchBlock RedstoneWallTorchBlock
        LeverBlock ButtonBlock LadderBlock TripWireHookBlock
        RailBlock PoweredRailBlock DetectorRailBlock
        CropBlock CarrotBlock PotatoBlock BeetrootBlock TorchflowerCropBlock
        PitcherCropBlock StemBlock AttachedStemBlock NetherWartBlock
        FlowerBlock TallFlowerBlock DoublePlantBlock FlowerBedBlock EyeblossomBlock
        FireflyBushBlock BushBlock TallGrassBlock DryVegetationBlock ShortDryGrassBlock
        TallDryGrassBlock WitherRoseBlock SaplingBlock AzaleaBlock SweetBerryBushBlock
        CactusFlowerBlock LeafLitterBlock NetherRootsBlock NetherSproutsBlock NetherFungusBlock
        AmethystClusterBlock HangingRootsBlock LanternBlock WeatheringLanternBlock
        StandingSignBlock WallSignBlock CeilingHangingSignBlock BannerBlock WallBannerBlock
        PressurePlateBlock WeightedPressurePlateBlock ComparatorBlock RepeaterBlock RedstoneWireBlock
        CandleBlock CakeBlock CandleCakeBlock CarpetBlock WoolCarpetBlock SnowLayerBlock
        DoorBlock WeatheringCopperDoorBlock CocoaBlock ShelfMushroomBlock
        """.strip().split("\\s+"));

    private final BlockPos[] adjacent = new BlockPos[6];
    private final long[] records = new long[Block.BLOCK_STATE_REGISTRY.size()];
    private final LinkedHashMap<BitSet, Integer> predicates = new LinkedHashMap<>();
    private final HashMap<Key, Integer> classes = new HashMap<>();
    private BlockState support;
    private int face;

    private final LevelReader level = (LevelReader) Proxy.newProxyInstance(
        LevelReader.class.getClassLoader(), new Class<?>[] {LevelReader.class}, (proxy, method, args) ->
            switch (method.getName()) {
                case "getBlockState" -> adjacentState((BlockPos) args[0]);
                case "getBlockEntity" -> null;
                case "isEmptyBlock" -> adjacentState((BlockPos) args[0]).isAir();
                // Test crop substrate in daylight. This simulation has no crop growth.
                case "getRawBrightness", "getBrightness", "getMaxLightLevel" -> 15;
                case "canSeeSky" -> true;
                default -> throw new UnsupportedOperationException(method.getName());
            });

    private SupportRegistry() {
        for (int i = 0; i < 6; i++) adjacent[i] = BlockPos.ZERO.relative(Direction.from3DDataValue(i));
    }

    private BlockState adjacentState(BlockPos pos) {
        if (face == -1) {
            for (int i = 0; i < 6; i++) if (adjacent[i].equals(pos)) face = i;
        }
        if (face == -1 || !adjacent[face].equals(pos)) {
            throw new IllegalStateException("Expected a single support position");
        }
        return support;
    }

    private record Key(Class<?> family, int face, boolean attached) {}

    private int predicate(BlockState candidate) {
        var allowed = new BitSet(records.length);
        for (int i = 0; i < records.length; i++) {
            support = Block.stateById(i);
            if (candidate.canSurvive(level, BlockPos.ZERO)) allowed.set(i);
        }
        if (allowed.isEmpty()) throw new IllegalArgumentException("No valid support for " + candidate);
        return predicates.computeIfAbsent(allowed, key -> predicates.size());
    }

    private int rule(BlockState state) {
        Block b = state.getBlock();
        if (b instanceof FallingBlock) return 1;
        if (!TYPES.contains(b.getClass().getSimpleName())) return 0;
        // Lower halves use the substrate. Their matching upper halves are
        // removed together by the owner of the edit.
        if (state.hasProperty(BlockStateProperties.DOUBLE_BLOCK_HALF)
                && state.getValue(BlockStateProperties.DOUBLE_BLOCK_HALF) == DoubleBlockHalf.UPPER) return 0;
        face = -1;
        support = Blocks.AIR.defaultBlockState();
        if (state.canSurvive(level, BlockPos.ZERO) || face == -1) {
            throw new IllegalArgumentException("Unexpected free state " + state);
        }
        var key = new Key(b.getClass(), face, state.getValueOrElse(BlockStateProperties.ATTACHED, false));
        int test = classes.computeIfAbsent(key, ignored -> predicate(state));
        return ((test + 1) << 3) | face;
    }

    private static void write(StringBuilder out, String name, String type, List<Long> values) {
        out.append("\npriv const ").append(name).append(": [").append(type).append("; ")
            .append(values.size()).append("] = [\n");
        for (int i = 0; i < values.size(); i++) {
            if (i % 10 == 0) out.append("    ");
            out.append("0x").append(Long.toHexString(values.get(i))).append(',');
            out.append(i % 10 == 9 || i + 1 == values.size() ? '\n' : ' ');
        }
        out.append("]\n");
    }

    private void export() {
        var counted = new java.util.HashSet<String>();
        int falling = 0, supported = 0;
        for (int i = 0; i < records.length; i++) {
            var state = Block.stateById(i);
            records[i] = rule(state);
            if (state == state.getBlock().defaultBlockState()) {
                if (records[i] == 1) falling++;
                if (records[i] > 1) {
                    supported++;
                    counted.add(state.getBlock().getClass().getSimpleName());
                }
            }
        }
        if (!counted.equals(TYPES) || predicates.size() > 48 || records.length != 37840) {
            var missing = new java.util.HashSet<>(TYPES);
            missing.removeAll(counted);
            throw new IllegalStateException("Unexpected support coverage " + missing + " / " + predicates.size());
        }
        predicates.forEach((allowed, index) -> {
            for (int i = allowed.nextSetBit(0); i >= 0; i = allowed.nextSetBit(i + 1)) {
                records[i] |= 1L << (16 + index);
            }
        });
        var offsets = new LinkedHashMap<List<Long>, Integer>();
        var base = new ArrayList<Long>();
        var data = new ArrayList<Long>();
        for (int i = 0; i < BuiltInRegistries.BLOCK.size(); i++) {
            var block = BuiltInRegistries.BLOCK.byIdOrThrow(i);
            var entries = new ArrayList<Long>();
            for (var state : block.getStateDefinition().getPossibleStates()) entries.add(records[Block.getId(state)]);
            if (entries.stream().distinct().count() == 1) entries.subList(1, entries.size()).clear();
            if (!offsets.containsKey(entries)) {
                offsets.put(entries, data.size());
                data.addAll(entries);
            }
            long offset = offsets.get(entries);
            if (offset >= 32768) throw new IllegalStateException("Support index out of range");
            base.add(entries.size() > 1 ? offset | 32768 : offset);
        }
        var out = new StringBuilder("// Protocol 779 support metadata. Regenerate with tests/compat/check.sh --support.\n");
        out.append("// ").append(supported).append(" supported block types, ").append(falling)
            .append(" gravity types, ").append(predicates.size()).append(" distinct support tests.\n");
        write(out, "SUPPORT_OFFSETS", "u16", base);
        write(out, "SUPPORT_DATA", "u64", data);
        Bootstrap.realStdoutPrintln(out.toString().stripTrailing());
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Expected protocol 779");
        Bootstrap.bootStrap();
        MaterialTable.load();
        new SupportRegistry().export();
    }
}
