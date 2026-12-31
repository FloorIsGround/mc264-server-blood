import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.stream.IntStream;

import net.minecraft.SharedConstants;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.flag.FeatureFlags;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.CreativeModeTabs;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.material.Fluids;

/** Numeric protocol metadata for the pinned 779 library. No game runtime in the native server. */
public final class BlockRegistry {
    private final StringBuilder out = new StringBuilder();
    private final int states = Block.BLOCK_STATE_REGISTRY.size();
    private final int blocks = BuiltInRegistries.BLOCK.size();
    private final int items = BuiltInRegistries.ITEM.size();
    private final int[] wire = IntStream.range(0, states).toArray();
    private final int[] local = IntStream.range(0, states).toArray();
    private final int[] first = new int[blocks];
    private final int[] defaults = new int[blocks];
    private final int[] blockItems = new int[blocks];
    private final int[] itemStates = new int[items];
    private final int[] wall = new int[blocks];
    private final List<String> names = new ArrayList<>();

    private static void require(boolean condition, String message) {
        if (!condition) throw new IllegalStateException(message);
    }

    private void table(String name, String type, List<String> values, int width) {
        out.append("\npriv const ").append(name).append(": [").append(type).append("; ")
            .append(values.size()).append("] = [\n");
        for (int i = 0; i < values.size(); i++) {
            if (i % width == 0) out.append("    ");
            out.append(values.get(i)).append(',');
            out.append(i % width == width - 1 || i + 1 == values.size() ? '\n' : ' ');
        }
        out.append("]\n");
    }

    private void words(String name, int[] values) {
        for (int v : values) require(v >= 0 && v <= 65535, name);
        table(name, "u16", Arrays.stream(values).mapToObj(Integer::toString).toList(), 16);
    }

    private static String name(String text) {
        require(text.matches("[a-z0-9_]+"), text);
        return "\"" + text + "\"";
    }

    // Permute the registry by swapping each previously stored material into
    // its original position. All unaffected IDs stay equal to their wire ID.
    private void stableIds(Path server) throws Exception {
        var legacy = Pattern.compile("(?m)^\\s*\\((\\d+), (\\d+), (\\d+)\\),");
        int n = 0;
        for (var file : List.of("materials.blood", "natural.blood")) {
            var rows = legacy.matcher(Files.readString(server.resolve(file)));
            while (rows.find()) {
                int stateId = Integer.parseInt(rows.group(3));
                var block = Block.stateById(stateId).getBlock();
                require(BuiltInRegistries.BLOCK.getId(block) == Integer.parseInt(rows.group(2)), rows.group());
                int dest = local[stateId];
                require(dest >= n, "Duplicate legacy state " + stateId);
                int displaced = wire[n];
                wire[dest] = displaced;
                local[displaced] = dest;
                wire[n] = stateId;
                local[stateId] = n++;
            }
        }
        require(n == 244, "Expected 244 stable IDs, found " + n);
        var masks = new ArrayList<String>();
        var offsets = new ArrayList<Integer>();
        var toWire = new ArrayList<Integer>();
        var toLocal = new ArrayList<Integer>();
        for (int page = 0; page < states; page += 64) {
            long mask = 0;
            offsets.add(toWire.size());
            for (int i = page; i < Math.min(page + 64, states); i++) {
                require(local[wire[i]] == i, "Non-invertible permutation");
                if (wire[i] == i) continue;
                mask |= 1L << (i - page);
                toWire.add(wire[i]);
                toLocal.add(local[i]);
            }
            masks.add(mask == 0 ? "0" : "0x" + Long.toHexString(mask));
        }
        table("STATE_EXCEPTIONS", "u64", masks, 8);
        words("STATE_OFFSETS", integers(offsets));
        words("WIRE_EXCEPTIONS", integers(toWire));
        words("LOCAL_EXCEPTIONS", integers(toLocal));
    }

    private static int[] integers(List<Integer> values) {
        return values.stream().mapToInt(Integer::intValue).toArray();
    }

    private static int traits(BlockState s) {
        int opacity = s.getLightDampening(), light = s.getLightEmission();
        require(opacity >= 0 && opacity < 16 && light >= 0 && light < 16, "Light out of range");
        int flags = opacity | (light << 4);
        if (!s.getFluidState().isEmpty()) {
            flags |= 256;
            require(s.getFluidState().getType() == (s.is(Blocks.LAVA) ? Fluids.LAVA : Fluids.WATER),
                "Unexpected fluid type");
        }
        if (s.is(BlockTags.BLOCKS_MOTION)) flags |= 512;
        if (s.is(BlockTags.LEAVES)) flags |= 1024;
        if (s.canBeReplaced()) flags |= 2048;
        if (Heightmap.Types.MOTION_BLOCKING.isOpaque().test(s)) flags |= 4096;
        if (Heightmap.Types.MOTION_BLOCKING_NO_LEAVES.isOpaque().test(s)) flags |= 8192;
        if (s.isAir()) flags |= 16384;
        if (s.hasBlockEntity()) flags |= 32768;
        require(s.isAir() != Heightmap.Types.WORLD_SURFACE.isOpaque().test(s), "Air mismatch");
        return flags;
    }

    private void statePages() {
        // Most 32-state trait pages repeat. Block IDs increase by one at
        // boundaries, so an initial block ID and a bit set suffice per page.
        var traitOffsets = new ArrayList<Integer>();
        var pages = new LinkedHashMap<List<Integer>, Integer>();
        var flags = new ArrayList<Integer>();
        var starts = new ArrayList<Integer>();
        var boundaries = new ArrayList<String>();
        for (int page = 0; page < states; page += 32) {
            var chunk = new ArrayList<Integer>();
            int last = -1, mask = 0;
            for (int i = page; i < page + 32; i++) {
                if (i >= states) { chunk.add(0); continue; }
                chunk.add(traits(Block.stateById(wire[i])));
                var state = Block.stateById(i);
                int id = BuiltInRegistries.BLOCK.getId(state.getBlock());
                if (i == page) starts.add(id);
                else if (last != id) {
                    require(last + 1 == id, "Nonsequential block IDs");
                    mask |= 1 << (i - page);
                }
                last = id;
                require(Block.getId(state) == i, "State ID mismatch");
            }
            if (!pages.containsKey(chunk)) {
                pages.put(chunk, flags.size());
                flags.addAll(chunk);
            }
            traitOffsets.add(pages.get(chunk));
            boundaries.add(mask == 0 ? "0" : "0x" + Integer.toHexString(mask));
        }
        words("TRAIT_PAGES", integers(traitOffsets));
        table("TRAIT_WORDS", "u16", flags.stream().map(i -> "0x" + Integer.toHexString(i)).toList(), 12);
        words("BLOCK_PAGES", integers(starts));
        table("BLOCK_STEPS", "u32", boundaries, 12);
    }

    private void blockEntityTypes() {
        var types = BuiltInRegistries.BLOCK_ENTITY_TYPE;
        int[] mapped = new int[blocks];
        for (int i = 0; i < states; ++i) {
            var state = Block.stateById(i);
            if (!state.hasBlockEntity()) continue;
            int block = BuiltInRegistries.BLOCK.getId(state.getBlock());
            int found = 0;
            for (var type : types) {
                if (!type.isValid(state)) continue;
                require(found == 0, "Ambiguous block entity for " + block);
                found = types.getId(type) + 1;
            }
            require(found > 0 && (mapped[block] == 0 || mapped[block] == found),
                    "Missing or state-dependent block entity for " + block);
            mapped[block] = found;
        }
        words("BLOCK_ENTITY_TYPES", mapped);
    }

    private void itemMappings(HashSet<Item> creative) {
        Arrays.fill(itemStates, 65535);
        itemStates[0] = 0;
        int blockItems = 0, visible = 0, walls = 0;
        for (Item item : BuiltInRegistries.ITEM) {
            if (!(item instanceof BlockItem bi)) continue;
            blockItems++;
            if (creative.contains(item)) visible++;
            var primary = bi.getBlock();
            int index = BuiltInRegistries.ITEM.getId(item);
            var placement = primary.defaultBlockState();
            if (placement.is(BlockTags.LEAVES)) placement = placement.setValue(BlockStateProperties.PERSISTENT, true);
            require(primary.asItem() == item, "Unexpected primary item " + index);
            itemStates[index] = local[Block.getId(placement)];
            var aliases = new HashMap<Block, Item>();
            bi.registerBlocks(aliases, bi);
            require(aliases.containsKey(primary) && aliases.size() <= 2, "Unexpected alias count");
            for (Block alias : aliases.keySet()) {
                if (alias == primary) continue;
                int stand = BuiltInRegistries.BLOCK.getId(primary);
                require(alias.asItem() == item, "Wall item mismatch");
                wall[stand] = local[Block.getId(alias.defaultBlockState())];
                walls++;
            }
        }
        require(visible == 1154 && blockItems == 1166 && walls == 63, "Unexpected item coverage");
        words("ITEM_STATES", itemStates);
        out.append("\npriv const LAVA_BLOCK_ID: u32 = ").append(BuiltInRegistries.BLOCK.getId(Blocks.LAVA)).append("\n");
        words("WALL_STATES", wall);
    }

    private record Field(String name, int step, List<String> options) {}

    private static <T extends Comparable<T>> Field describe(Property<T> property, List<BlockState> variants) {
        var values = new ArrayList<T>();
        int step = 0;
        for (int i = 0; i < variants.size(); i++) {
            T v = variants.get(i).getValue(property);
            if (!values.contains(v)) {
                if (values.size() == 1) step = i;
                values.add(v);
            }
        }
        require(step > 0 && values.size() == property.getPossibleValues().size(), property.getName());
        int first = Block.getId(variants.get(0));
        for (int i = 0; i < variants.size(); i++) {
            var state = variants.get(i);
            int current = i / step % values.size();
            require(values.get(current).equals(state.getValue(property)), "Property order mismatch");
            for (int n = 0; n < values.size(); n++) {
                var changed = state.setValue(property, values.get(n));
                require(Block.getId(changed) == first + i + (n - current) * step, "Nonlinear property");
            }
        }
        return new Field(property.getName(), step, values.stream().map(property::getName).toList());
    }

    private void blockMetadata() {
        var layouts = new LinkedHashMap<List<Field>, Integer>();
        var fields = new ArrayList<Field>();
        var fieldStart = new int[blocks];
        var fieldCount = new int[blocks];
        for (int i = 0; i < blocks; i++) {
            var block = BuiltInRegistries.BLOCK.byIdOrThrow(i);
            names.add(name(BuiltInRegistries.BLOCK.getKey(block).getPath()));
            blockItems[i] = BuiltInRegistries.ITEM.getId(block.asItem());
            defaults[i] = local[Block.getId(block.defaultBlockState())];
            var variants = block.getStateDefinition().getPossibleStates();
            first[i] = Block.getId(variants.get(0));
            for (int j = 0; j < variants.size(); j++) {
                require(Block.getId(variants.get(j)) == first[i] + j, "Nonconsecutive block states");
            }
            var properties = new ArrayList<Field>();
            for (var key : block.defaultBlockState().getProperties()) properties.add(describe(key, variants));
            if (!layouts.containsKey(properties)) {
                layouts.put(properties, fields.size());
                fields.addAll(properties);
            }
            fieldStart[i] = layouts.get(properties);
            fieldCount[i] = properties.size();
        }
        table("BLOCK_NAMES", "str", names, 5);
        words("BLOCK_NAME_ORDER", IntStream.range(0, blocks).boxed()
            .sorted((a, b) -> names.get(a).compareTo(names.get(b))).mapToInt(i -> i).toArray());
        words("BLOCK_ITEMS", blockItems);
        words("BLOCK_FIRST", first);
        words("BLOCK_DEFAULTS", defaults);
        words("FIELD_OFFSETS", fieldStart);
        words("FIELD_COUNTS", fieldCount);
        var rows = new ArrayList<String>();
        var labels = new ArrayList<String>();
        var lists = new HashMap<List<String>, Integer>();
        for (var f : fields) {
            if (!lists.containsKey(f.options())) {
                lists.put(f.options(), labels.size());
                labels.addAll(f.options().stream().map(BlockRegistry::name).toList());
            }
            rows.add("(" + name(f.name()) + ", " + f.step() + ", " + lists.get(f.options()) + ", " + f.options().size() + ")");
        }
        table("STATE_FIELDS", "(str, u16, u16, u16)", rows, 3);
        table("FIELD_VALUES", "str", labels, 8);
    }

    private void dump(Path server, HashSet<Item> creative) throws Exception {
        require(states == 37840 && blocks == 1311 && items == 1686, "Expected 26.4.1 registry");
        out.append("// Protocol 779. Regenerate with tests/compat/check.sh --blocks.\n");
        out.append("pub const STATE_COUNT: u64 = ").append(states).append("\n");
        stableIds(server);
        statePages();
        itemMappings(creative);
        blockMetadata();
        blockEntityTypes();
        Bootstrap.realStdoutPrintln(out.toString().stripTrailing());
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        require(SharedConstants.getProtocolVersion() == 779, "Expected protocol 779");
        Bootstrap.bootStrap();
        CreativeModeTabs.tryRebuildTabContents(FeatureFlags.VANILLA_SET, false, MaterialTable.load());
        var creative = new HashSet<Item>();
        for (var stack : CreativeModeTabs.searchTab().getDisplayItems()) {
            if (stack.getComponentsPatch().isEmpty()) creative.add(stack.getItem());
        }
        if (args.length == 2) BlockRegistryCheck.verify(Path.of(args[1]));
        new BlockRegistry().dump(Path.of(args[0]), creative);
    }
}
