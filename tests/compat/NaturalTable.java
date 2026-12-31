import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

import net.minecraft.SharedConstants;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.TagKey;
import net.minecraft.world.flag.FeatureFlags;
import net.minecraft.world.item.CreativeModeTabs;
import net.minecraft.world.item.Item;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.BlockStateProperties;
import net.minecraft.world.level.levelgen.Heightmap;

/** Append natural states to the stable construction palette. Export wire identifiers and numeric metadata. */
public final class NaturalTable {
    private static final String[] NAMES = """
        air stone dirt grass_block bedrock water sand gravel sandstone snow_block ice clay
        oak_log oak_leaves spruce_log spruce_leaves birch_log birch_leaves cactus short_grass
        fern poppy dandelion blue_orchid dead_bush podzol coarse_dirt moss_block mud packed_ice
        red_sand red_sandstone granite andesite diorite deepslate tuff calcite coal_ore copper_ore
        iron_ore gold_ore diamond_ore lapis_ore redstone_ore lava obsidian basalt smooth_basalt
        terracotta red_terracotta orange_terracotta yellow_terracotta white_terracotta brown_terracotta
        snow pumpkin acacia_log acacia_leaves azalea_leaves lily_pad sugar_cane allium cornflower
        oxeye_daisy mossy_cobblestone red_mushroom brown_mushroom bush firefly_bush leaf_litter
        flowering_azalea_leaves short_dry_grass cactus_flower red_tulip pink_tulip lily_of_the_valley
        wildflowers seagrass moss_carpet cobblestone
        glowstone sea_lantern shroomlight ochre_froglight verdant_froglight
        pearlescent_froglight glass tinted_glass
        """.strip().split("\\s+");

    // Keep each bit paired with its wire tag. The last tags below are also
    // required during registry loading and default item component binding.
    private static final String[] TAGS = """
        air replaceable blocks_motion blocks_motion_no_leaves blocks_motion_in_heightmap
        blocks_motion_in_heightmap_no_leaves causes_suffocation leaves logs snow small_flowers
        flowers grass_blocks blocks_fluid_flow washed_away_by_fluids supports_vegetation
        supports_dry_vegetation supports_sugar_cane supports_sugar_cane_adjacently supports_cactus
        supports_lily_pad support_override_cactus_flower support_override_snow_layer
        cannot_support_snow_layer cannot_support_seagrass mineable/pickaxe mineable/axe
        mineable/hoe mineable/shovel blocks_wind_charge_explosions incorrect_for_copper_tool
        incorrect_for_diamond_tool incorrect_for_gold_tool incorrect_for_iron_tool
        incorrect_for_netherite_tool incorrect_for_stone_tool incorrect_for_wooden_tool
        infiniburn_end infiniburn_nether infiniburn_overworld lightning_rods
        shears_extreme_breaking_speed shears_major_breaking_speed shears_minor_breaking_speed
        soul_speed_blocks sword_efficient sword_instantly_mines
        """.strip().split("\\s+");

    private static final String[] FLUID_TAGS = """
        water lava supports_sugar_cane_adjacently supports_lily_pad supports_frogspawn
        bubble_column_can_occupy entity_floatable swimmable
        """.strip().split("\\s+");

    private static final String[] BIOME_TAGS = """
        is_badlands is_jungle is_savanna spawns_cold_variant_farm_animals spawns_cold_variant_frogs
        spawns_coral_variant_zombie_nautilus spawns_warm_variant_farm_animals spawns_warm_variant_frogs
        is_deep_ocean is_ocean is_beach is_river is_mountain is_hill is_taiga is_forest is_cave
        is_overworld is_nether is_end
        """.strip().split("\\s+");

    private static List<BlockState> constructionStates(Path table) throws Exception {
        var states = new ArrayList<BlockState>();
        var row = Pattern.compile("\\((\\d+), (\\d+), (\\d+)\\)").matcher(Files.readString(table));
        while (row.find()) {
            var state = Block.stateById(Integer.parseInt(row.group(3)));
            if (BuiltInRegistries.BLOCK.getId(state.getBlock()) != Integer.parseInt(row.group(2))
                || BuiltInRegistries.ITEM.getId(state.getBlock().asItem()) != Integer.parseInt(row.group(1))) {
                throw new IllegalArgumentException("Material registry mismatch " + row.group());
            }
            states.add(state);
        }
        if (states.size() != 178) throw new IllegalStateException("Unexpected construction palette");
        return states;
    }

    private static int traits(BlockState state) {
        int opacity = state.getLightDampening();
        int emission = state.getLightEmission();
        if (opacity < 0 || opacity > 15 || emission < 0 || emission > 15) {
            throw new IllegalArgumentException("Invalid light level for " + state);
        }
        int flags = opacity | (emission << 4);
        if (!state.getFluidState().isEmpty()) flags |= 256;
        if (state.is(BlockTags.BLOCKS_MOTION)) flags |= 512;
        if (state.is(BlockTags.LEAVES)) flags |= 1024;
        if (state.canBeReplaced()) flags |= 2048;
        // Check that the two fast Blood predicates cover this complete palette.
        boolean motion = state.is(BlockTags.BLOCKS_MOTION) || !state.getFluidState().isEmpty();
        boolean bare = motion && !state.is(BlockTags.LEAVES);
        if (Heightmap.Types.MOTION_BLOCKING.isOpaque().test(state) != motion
                || Heightmap.Types.MOTION_BLOCKING_NO_LEAVES.isOpaque().test(state) != bare) {
            throw new IllegalArgumentException("Unexpected heightmap semantics for " + state);
        }
        return flags;
    }

    private static <T> void appendTags(StringBuilder output, String group, String[] tags,
                                       Registry<T> registry, List<T> order) {
        if (tags.length > 64) throw new IllegalStateException("Too many tags");
        var keys = new ArrayList<TagKey<T>>();
        output.append("\npriv const ").append(group).append("_TAGS: [str; ").append(tags.length).append("] = [\n");
        for (var name : tags) {
            var key = TagKey.create(registry.key(), Identifier.withDefaultNamespace(name));
            if (registry.get(key).isEmpty()) throw new IllegalArgumentException(name);
            keys.add(key);
            output.append("    \"").append(name).append("\",\n");
        }
        output.append("]\n\npriv const ").append(group).append("_TAG_MASKS: [u64; ").append(order.size()).append("] = [\n");
        for (int i = 0; i < order.size(); ++i) {
            long bits = 0;
            var holder = registry.get(registry.getIdOrThrow(order.get(i))).orElseThrow();
            for (int j = 0; j < keys.size(); j++) if (holder.is(keys.get(j))) bits |= 1L << j;
            if (i % 5 == 0) output.append("    ");
            output.append("0x%012x,".formatted(bits));
            output.append(i % 5 == 4 || i == order.size() - 1 ? "\n" : " ");
        }
        output.append("]\n");
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Expected protocol 779");
        Bootstrap.bootStrap();
        var registries = MaterialTable.load();
        CreativeModeTabs.tryRebuildTabContents(FeatureFlags.VANILLA_SET, false, registries);
        var creative = new HashSet<Item>();
        for (var item : CreativeModeTabs.searchTab().getDisplayItems()) {
            if (item.getComponentsPatch().isEmpty()) creative.add(item.getItem());
        }
        var states = constructionStates(Path.of(args[0]));
        int start = states.size();
        var output = new StringBuilder("// Protocol 779 natural IDs. Refresh using tests/compat/check.sh --natural.\n");
        for (String name : NAMES) {
            var key = Identifier.withDefaultNamespace(name);
            var block = BuiltInRegistries.BLOCK.getValue(key);
            if (!key.equals(BuiltInRegistries.BLOCK.getKey(block))) throw new IllegalArgumentException(name);
            var state = block.defaultBlockState();
            if (state.is(BlockTags.LEAVES)) state = state.setValue(BlockStateProperties.PERSISTENT, true);
            if (state.hasBlockEntity()) throw new IllegalArgumentException(name);
            if (!states.contains(state)) states.add(state);
            output.append("pub const ").append(name.toUpperCase(Locale.ROOT)).append(": u8 = ")
                .append(states.indexOf(state)).append("\n");
        }
        if (states.size() > 256) throw new IllegalStateException("Byte palette exhausted");
        output.append("pub const BLOCK_COUNT: u64 = ").append(states.size()).append("\n\n");
        output.append("priv const NATURAL_IDS: [(u32, u32, u32); ").append(states.size() - start).append("] = [\n");
        for (var state : states.subList(start, states.size())) {
            var block = state.getBlock();
            var item = block.asItem();
            int itemId = creative.contains(item) ? BuiltInRegistries.ITEM.getId(item) : 0;
            output.append("    (").append(itemId).append(", ").append(BuiltInRegistries.BLOCK.getId(block))
                .append(", ").append(Block.getId(state)).append("),\n");
        }
        output.append("]\n\npriv const TRAITS: [u16; ").append(states.size()).append("] = [\n");
        for (int i = 0; i < states.size(); ++i) {
            if (i % 10 == 0) output.append("    ");
            output.append("0x%04x,".formatted(traits(states.get(i))));
            output.append(i % 10 == 9 || i == states.size() - 1 ? "\n" : " ");
        }
        output.append("]\n");
        appendTags(output, "BLOCK", TAGS, BuiltInRegistries.BLOCK, states.stream().map(BlockState::getBlock).toList());
        var fluids = BuiltInRegistries.FLUID;
        appendTags(output, "FLUID", FLUID_TAGS, fluids, java.util.stream.IntStream.range(0, fluids.size())
            .mapToObj(fluids::byIdOrThrow).toList());

        // Use the same biome ID ordering as scripts/registry.py.
        var biomes = registries.lookupOrThrow(Registries.BIOME);
        var names = biomes.keySet().stream().sorted(java.util.Comparator.comparing(Identifier::getPath)).toList();
        appendTags(output, "BIOME", BIOME_TAGS, biomes, names.stream().map(biomes::getValue).toList());
        Bootstrap.realStdoutPrintln(output.toString().stripTrailing());
    }
}
