import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.zip.CRC32;

import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.BlockTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ScheduledTickAccess;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.FenceBlock;
import net.minecraft.world.level.block.FenceGateBlock;
import net.minecraft.world.level.block.IronBarsBlock;
import net.minecraft.world.level.block.StairBlock;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.Half;
import net.minecraft.world.level.block.state.properties.WallSide;

/** Sample the public connection queries and wall shape updates on a single
 * adjacent block in empty space, without starting a level or game server. */
public final class NeighborRegistry {
    private static final Direction[] SIDES = {Direction.NORTH, Direction.SOUTH, Direction.WEST, Direction.EAST};
    private final Map<BlockPos, BlockState> cells = new HashMap<>();
    private final RandomSource random = RandomSource.create(0);
    private final BlockState wall = Blocks.COBBLESTONE_WALL.defaultBlockState();
    private final FenceBlock wood = (FenceBlock) Blocks.OAK_FENCE;
    private final FenceBlock brick = (FenceBlock) Blocks.NETHER_BRICK_FENCE;
    private final IronBarsBlock pane = (IronBarsBlock) Blocks.GLASS_PANE;
    private final Set<Integer> checkedCovers = new HashSet<>();
    private final BlockState[] samples = new BlockState[16];

    private final LevelReader level = (LevelReader) Proxy.newProxyInstance(
        LevelReader.class.getClassLoader(), new Class<?>[] {LevelReader.class}, (proxy, method, args) ->
            switch (method.getName()) {
                case "getBlockState" -> cells.getOrDefault((BlockPos) args[0], Blocks.AIR.defaultBlockState());
                case "getFluidState" -> cells.getOrDefault((BlockPos) args[0], Blocks.AIR.defaultBlockState()).getFluidState();
                case "getBlockEntity" -> null;
                default -> throw new UnsupportedOperationException(method.getName());
            });
    private final ScheduledTickAccess ticks = (ScheduledTickAccess) Proxy.newProxyInstance(
        ScheduledTickAccess.class.getClassLoader(), new Class<?>[] {ScheduledTickAccess.class},
        (proxy, method, args) -> {
            if (!method.getName().equals("scheduleTick")) throw new UnsupportedOperationException(method.getName());
            return null;
        });

    private NeighborRegistry() {
        for (int pattern = 0; pattern < samples.length; pattern++) {
            var state = wall;
            for (int i = 0; i < 4; i++) {
                var arm = (pattern & (1 << i)) != 0 ? WallSide.LOW : WallSide.NONE;
                state = state.setValue(WallBlock.PROPERTY_BY_DIRECTION.get(SIDES[i]), arm);
            }
            samples[pattern] = state;
        }
    }

    private BlockState sample(BlockState base, Direction direction, BlockState adjacent) {
        var pos = BlockPos.ZERO.relative(direction);
        cells.clear();
        cells.put(pos, adjacent);
        return base.updateShape(level, ticks, BlockPos.ZERO, direction, pos, adjacent, random);
    }

    // Each side has a four-bit attachment mask, one bit per connection family.
    private int connections(BlockState other) {
        int bits = 0;
        for (int i = 0; i < 4; i++) {
            var dir = SIDES[i];
            var face = dir.getOpposite();
            boolean sturdy = other.isFaceSturdy(EmptyBlockGetter.INSTANCE, BlockPos.ZERO, face);
            var side = sample(wall, dir, other).getValue(WallBlock.PROPERTY_BY_DIRECTION.get(dir));
            int mask = (wood.connectsTo(other, sturdy, face) ? 1 : 0)
                | (brick.connectsTo(other, sturdy, face) ? 2 : 0)
                | (pane.attachsTo(other, sturdy) ? 4 : 0)
                | (side != WallSide.NONE ? 8 : 0);
            bits |= mask << (4 * i);
        }
        return bits;
    }

    private int tall(BlockState state) {
        int bits = 0;
        for (int i = 0; i < 4; i++) {
            var arm = state.getValue(WallBlock.PROPERTY_BY_DIRECTION.get(SIDES[i]));
            if (arm == WallSide.TALL) bits |= 1 << i;
        }
        return bits;
    }

    // Upper-block contact can raise individual arms. Opposed pairs and a
    // four-way intersection also need a separate post bit.
    private int cover(BlockState above) {
        var cross = sample(samples[15], Direction.UP, above);
        int bits = tall(cross);
        if (cross.getValue(BlockStateProperties.UP)) bits |= 16;
        if (sample(samples[3], Direction.UP, above).getValue(BlockStateProperties.UP)) bits |= 32;
        if (sample(samples[12], Direction.UP, above).getValue(BlockStateProperties.UP)) bits |= 64;
        if (checkedCovers.add(bits)) {
            for (int arms = 0; arms < 16; arms++) {
                var updated = sample(samples[arms], Direction.UP, above);
                boolean post = switch (arms) {
                    case 15 -> (bits & 16) != 0;
                    case 3 -> (bits & 32) != 0;
                    case 12 -> (bits & 64) != 0;
                    default -> true;
                };
                if (tall(updated) != (arms & bits) || updated.getValue(BlockStateProperties.UP) != post) {
                    throw new IllegalStateException("Unrepresentable wall cover at " + above);
                }
            }
        }
        return bits;
    }

    private static int family(Block b) {
        if (b instanceof FenceBlock) return b.defaultBlockState().is(BlockTags.WOODEN_FENCES) ? 1 : 2;
        if (b instanceof IronBarsBlock) return 3;
        if (b instanceof WallBlock) return 4;
        if (b instanceof FenceGateBlock) return 5;
        if (b instanceof StairBlock) return 6;
        return 0;
    }

    private static void table(StringBuilder out, String name, String type, List<Integer> values) {
        out.append("\npriv const ").append(name).append(": [").append(type).append("; ")
            .append(values.size()).append("] = [\n");
        for (int i = 0; i < values.size(); i++) {
            if (i % 12 == 0) out.append("    ");
            out.append("0x").append(Integer.toHexString(values.get(i))).append(',');
            out.append(i % 12 == 11 || i == values.size() - 1 ? '\n' : ' ');
        }
        out.append("]\n");
    }

    // Test oracle for all four directions and both halves. Each neighbor
    // is either air or one of the eight orientation/half combinations.
    private long stairChecksum() {
        var options = new BlockState[9];
        options[0] = Blocks.AIR.defaultBlockState();
        for (int i = 0; i < 8; i++) {
            options[i + 1] = Blocks.OAK_STAIRS.defaultBlockState()
                .setValue(BlockStateProperties.HORIZONTAL_FACING, SIDES[i % 4])
                .setValue(BlockStateProperties.HALF, i < 4 ? Half.BOTTOM : Half.TOP);
        }
        var crc = new CRC32();
        cells.clear();
        for (int neighborhood = 0; neighborhood < 9 * 9 * 9 * 9; neighborhood++) {
            int code = neighborhood;
            for (var direction : SIDES) {
                cells.put(BlockPos.ZERO.relative(direction), options[code % 9]);
                code /= 9;
            }
            var north = BlockPos.ZERO.north();
            for (int k = 1; k <= 8; k++) {
                var result = options[k].updateShape(level, ticks, BlockPos.ZERO, Direction.NORTH,
                    north, cells.get(north), random);
                int id = Block.getId(result);
                crc.update(id >>> 8);
                crc.update(id);
            }
        }
        return crc.getValue();
    }

    private void export() {
        var indices = new ArrayList<Integer>();
        var profiles = new ArrayList<Integer>();
        var offsets = new LinkedHashMap<List<Integer>, Integer>();
        int total = 0;
        for (int i = 0; i < BuiltInRegistries.BLOCK.size(); i++) {
            var block = BuiltInRegistries.BLOCK.byIdOrThrow(i);
            var records = new ArrayList<Integer>();
            for (var state : block.getStateDefinition().getPossibleStates()) {
                if (Block.getId(state) != total++) throw new IllegalStateException("Unexpected registry order");
                records.add(connections(state) | (cover(state) << 16));
            }
            if (records.stream().distinct().count() == 1) records.subList(1, records.size()).clear();
            if (!offsets.containsKey(records)) {
                offsets.put(records, profiles.size());
                profiles.addAll(records);
            }
            int offset = offsets.get(records);
            if (offset >= 4096) throw new IllegalStateException("Profile offset exceeds 12 bits");
            indices.add((offset << 4) | (records.size() > 1 ? 8 : 0) | family(block));
        }
        if (total != 37840 || indices.size() != 1311) throw new IllegalStateException("Expected registry 779");
        var out = new StringBuilder("// Protocol 779 connection profiles. Regenerate with tests/compat/check.sh --neighbors.\n");
        out.append("priv const STAIR_SHAPES_CRC: u32 = 0x").append(Long.toHexString(stairChecksum())).append("\n");
        table(out, "NEIGHBOR_BLOCKS", "u16", indices);
        table(out, "NEIGHBOR_PROFILES", "u32", profiles);
        Bootstrap.realStdoutPrintln(out.toString().stripTrailing());
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Expected protocol 779");
        Bootstrap.bootStrap();
        MaterialTable.load();
        new NeighborRegistry().export();
    }
}
