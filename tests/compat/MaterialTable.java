import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.Set;

import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Registry;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.RegistryDataLoader;
import net.minecraft.server.Bootstrap;
import net.minecraft.server.RegistryLayer;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.repository.ServerPacksSource;
import net.minecraft.server.packs.resources.FallbackResourceManager;
import net.minecraft.tags.BlockTags;
import net.minecraft.tags.TagLoader;
import net.minecraft.world.flag.FeatureFlags;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.CreativeModeTabs;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.block.Block;

/** Export the three distinct protocol IDs used by the workshop's local palette. */
public final class MaterialTable {
    private record Row(int item, int block, int state) {}

    // Exclude slippery surfaces, unbreakable blocks and special points of interest
    // even when their behavior is implemented outside the block class.
    private static final Set<String> EXCLUDED = Set.of(
        "packed_ice", "packed_ice_bricks", "chiseled_packed_ice", "bedrock",
        "reinforced_deepslate", "fletching_table", "lodestone");

    static RegistryAccess load() {
        var layers = RegistryLayer.createRegistryAccess();
        var base = layers.getLayer(RegistryLayer.STATIC);
        var resources = new FallbackResourceManager(PackType.SERVER_DATA, "minecraft");
        resources.push(ServerPacksSource.createVanillaPackSource().fullResources());
        var pending = TagLoader.loadTagsForExistingRegistries(resources, base);
        var loaded = RegistryDataLoader.load(resources, TagLoader.buildUpdatedLookups(base, pending),
            RegistryDataLoader.WORLD_REGISTRIES, Runnable::run).join();
        pending.forEach(Registry.PendingTags::apply);
        var registries = layers.replaceFrom(RegistryLayer.WORLD, loaded).compositeAccess();
        BuiltInRegistries.DATA_COMPONENT_INITIALIZERS.build(registries).forEach(group -> group.apply());
        return registries;
    }

    private static boolean ordinary(Block block) {
        // Reject subclasses to exclude dedicated behavior such as falling or oxidation.
        if (block.getClass() != Block.class) return false;
        var state = block.defaultBlockState();
        return state.getProperties().isEmpty() && !state.hasBlockEntity() && !state.isRandomlyTicking()
            && block.getFriction() == 0.6f && block.getSpeedFactor() == 1 && block.getJumpFactor() == 1
            && state.is(BlockTags.BLOCKS_MOTION_IN_HEIGHTMAP)
            && state.is(BlockTags.BLOCKS_MOTION_IN_HEIGHTMAP_NO_LEAVES)
            && !state.isSignalSource() && !state.hasAnalogOutputSignal() && state.getFluidState().isEmpty()
            && state.getLightEmission() == 0 && state.canOcclude() && state.isSolidRender()
            && state.isCollisionShapeFullBlock(EmptyBlockGetter.INSTANCE, BlockPos.ZERO);
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Expected protocol 779");
        Bootstrap.bootStrap();
        CreativeModeTabs.tryRebuildTabContents(FeatureFlags.VANILLA_SET, false, load());
        var rows = new ArrayList<Row>();
        rows.add(new Row(0, 0, 0));
        var names = new HashSet<String>();
        for (var stack : CreativeModeTabs.searchTab().getDisplayItems()) {
            if (stack.getItem().getClass() != BlockItem.class || !stack.getComponentsPatch().isEmpty()) continue;
            var item = (BlockItem) stack.getItem();
            var block = item.getBlock();
            var key = BuiltInRegistries.ITEM.getKey(item);
            if (EXCLUDED.contains(key.getPath()) || !ordinary(block)) continue;
            if (!names.add(key.getPath())) continue;
            int state = Block.getId(block.defaultBlockState());
            if (!key.equals(BuiltInRegistries.BLOCK.getKey(block)) || block.asItem() != item
                    || Block.stateById(state) != block.defaultBlockState()) {
                throw new IllegalStateException("Ambiguous mapping for " + key);
            }
            rows.add(new Row(BuiltInRegistries.ITEM.getId(item), BuiltInRegistries.BLOCK.getId(block), state));
        }
        rows.sort(Comparator.comparingInt(Row::item));
        if (rows.size() > 256 || !rows.get(1).equals(new Row(1, 1, 1))) {
            throw new IllegalStateException("Unexpected palette size or stone ID");
        }
        var output = new StringBuilder("pub const MATERIALS: [(u32, u32, u32); ");
        output.append(rows.size()).append("] = [\n");
        for (var row : rows) {
            output.append("    (").append(row.item()).append(", ").append(row.block())
                .append(", ").append(row.state()).append("),\n");
        }
        Bootstrap.realStdoutPrintln(output.append("]").toString());
    }
}
