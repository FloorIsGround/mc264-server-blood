import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.HashSet;

import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.material.Fluids;

/** Read actual native API results, with no generated Blood data as an oracle. */
final class BlockRegistryCheck {
    private static void check(boolean yes, String key, int index) {
        if (!yes) throw new IllegalArgumentException(key + " mismatch at " + index);
    }

    private static <T extends Comparable<T>> String value(BlockState state, Property<T> key) {
        return key.getName(state.getValue(key));
    }

    private static <T extends Comparable<T>> int change(BlockState state, Property<T> key, String label) {
        return Block.getId(state.setValue(key, key.getValue(label).orElseThrow()));
    }

    static void verify(Path file) throws IOException {
        var blocks = BuiltInRegistries.BLOCK;
        var items = BuiltInRegistries.ITEM;
        int n = Block.BLOCK_STATE_REGISTRY.size();
        var indices = new HashSet<Integer>();
        int props = 0, walls = 0, checks = 0;
        try (var in = new DataInputStream(new BufferedInputStream(Files.newInputStream(file)))) {
            for (int wire = 0; wire < n; wire++) {
                int local = in.readUnsignedShort();
                check(local < n && indices.add(local), "Unique local ID", wire);
                check(in.readUnsignedShort() == wire, "Wire ID", wire);
                var s = Block.stateById(wire);
                check(in.readUnsignedShort() == blocks.getId(s.getBlock()), "Block", wire);
                check(in.readUnsignedShort() == items.getId(s.getBlock().asItem()), "Item", wire);
                int flags = in.readUnsignedShort();
                check((flags & 15) == s.getLightDampening(), "Dampening", wire);
                check(((flags >> 4) & 15) == s.getLightEmission(), "Emission", wire);
                check(((flags & 256) != 0) == !s.getFluidState().isEmpty(), "Fluid", wire);
                check(((flags & 512) != 0) == s.is(BlockTags.BLOCKS_MOTION), "Motion", wire);
                check(((flags & 1024) != 0) == s.is(BlockTags.LEAVES), "Leaves", wire);
                check(((flags & 2048) != 0) == s.canBeReplaced(), "Replaceable", wire);
                check(((flags & 4096) != 0) == Heightmap.Types.MOTION_BLOCKING.isOpaque().test(s),
                    "Motion height", wire);
                check(((flags & 8192) != 0) == Heightmap.Types.MOTION_BLOCKING_NO_LEAVES.isOpaque().test(s),
                    "Bare height", wire);
                check(((flags & 16384) != 0) == s.isAir(), "Air", wire);
                check(((flags & 32768) != 0) == s.hasBlockEntity(), "Block entity", wire);
                int fluid = s.getFluidState().isEmpty() ? 0 : s.getFluidState().getType() == Fluids.WATER ? 1 : 2;
                check(in.readUnsignedByte() == fluid, "Fluid kind", wire);
            }
            for (int i = 0; i < blocks.size(); i++) {
                var block = blocks.byIdOrThrow(i);
                var state = block.defaultBlockState();
                check(in.readUnsignedShort() == Block.getId(state), "Default state", i);
                check(in.readUTF().equals(blocks.getKey(block).getPath()), "Name", i);
                check(in.readUnsignedShort() == Block.getId(state), "Name lookup", i);
                int count = in.readUnsignedByte();
                check(count == state.getProperties().size(), "Property count", i);
                var visited = new HashSet<String>();
                for (int k = 0; k < count; k++) {
                    String name = in.readUTF();
                    var key = block.getStateDefinition().getProperty(name);
                    check(key != null && visited.add(name), "Property " + name, i);
                    check(in.readUTF().equals(value(state, key)), "Default value " + name, i);
                    int options = in.readUnsignedShort();
                    check(options == key.getPossibleValues().size(), "Option count", i);
                    var seen = new HashSet<String>();
                    for (int j = 0; j < options; j++) {
                        String label = in.readUTF();
                        int changed = change(state, key, label);
                        check(seen.add(label) && in.readUnsignedShort() == changed, name + "=" + label, i);
                        props++;
                    }
                }
            }
            for (int i = 0; i < items.size(); i++) {
                var item = items.byIdOrThrow(i);
                int expected = i == 0 ? 0 : 65535;
                Block wall = null;
                if (item instanceof BlockItem bi) {
                    var block = bi.getBlock();
                    var state = block.defaultBlockState();
                    if (state.is(BlockTags.LEAVES)) state = state.setValue(BlockStateProperties.PERSISTENT, true);
                    expected = Block.getId(state);
                    var forms = new HashMap<Block, Item>();
                    bi.registerBlocks(forms, item);
                    for (var entry : forms.keySet()) {
                        if (entry != block) { wall = entry; walls++; }
                    }
                }
                check(in.readUnsignedShort() == expected, "Item placement", i);
                if (expected == 65535 || i == 0) continue;
                for (int face = 0; face < 6; face++) {
                    var placed = Block.stateById(in.readUnsignedShort());
                    var target = wall != null && face >= 2 ? wall : Block.stateById(expected).getBlock();
                    check(placed.getBlock() == target, "Face " + face, i);
                    if (wall != null && face >= 2) {
                        check(placed.getValue(BlockStateProperties.HORIZONTAL_FACING) ==
                            Direction.from3DDataValue(face), "Wall orientation " + face, i);
                    }
                    checks++;
                }
            }
            check(in.read() == -1, "Trailing data", 0);
        }
        System.err.printf("PASS %d wire states, %d blocks, %d property assignments, %d item mappings, "
            + "%d placement faces, %d wall variants%n", n, blocks.size(), props, items.size(), checks, walls);
    }
}
