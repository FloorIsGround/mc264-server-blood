import java.io.BufferedOutputStream;
import java.io.DataOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.block.Block;

/** Write the local server's harvest requirements and default tool behavior for every state. */
public final class HarvestCheck {
    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Expected protocol 779");
        Bootstrap.bootStrap();
        MaterialTable.load();
        // Identify blocks with an experience provider on this exact server build.
        // Spawners and cooked items use separate logic.
        try (var xp = Files.newBufferedWriter(Path.of(args[0]).resolveSibling("experience.tsv"),
                StandardOpenOption.CREATE_NEW)) {
            for (var block : BuiltInRegistries.BLOCK) {
                Class<?> kind;
                if (block instanceof net.minecraft.world.level.block.DropExperienceBlock)
                    kind = net.minecraft.world.level.block.DropExperienceBlock.class;
                else if (block instanceof net.minecraft.world.level.block.DropExperienceEntityBlock)
                    kind = net.minecraft.world.level.block.DropExperienceEntityBlock.class;
                else continue;
                var field = kind.getDeclaredField("xpRange");
                if (!field.trySetAccessible()) throw new IllegalAccessException("Cannot read the experience provider");
                var limits = (net.minecraft.util.valueproviders.IntProvider) field.get(block);
                xp.write(BuiltInRegistries.BLOCK.getKey(block).toString() + "\t" + limits.minInclusive()
                        + "\t" + limits.maxInclusive() + "\t" + limits.getClass().getSimpleName());
                xp.newLine();
            }
        }
        var states = Block.BLOCK_STATE_REGISTRY;
        var tools = new ArrayList<ItemStack>();
        tools.add(ItemStack.EMPTY);
        for (var item : BuiltInRegistries.ITEM) {
            var stack = item.getDefaultInstance();
            if (stack.has(DataComponents.TOOL) || item == Items.STICK) tools.add(stack);
        }
        if (states.size() != 37840 || tools.size() < 30) throw new IllegalStateException("Unexpected registry");
        try (var out = new DataOutputStream(new BufferedOutputStream(
                Files.newOutputStream(Path.of(args[0]), StandardOpenOption.CREATE_NEW)))) {
            out.writeInt(779);
            out.writeInt(states.size());
            out.writeInt(tools.size());
            for (int id = 0; id < states.size(); ++id) {
                var state = states.byId(id);
                if (Block.getId(state) != id) throw new IllegalStateException("State order");
                out.writeFloat(state.getDestroySpeed(EmptyBlockGetter.INSTANCE, BlockPos.ZERO));
                out.writeBoolean(state.requiresCorrectToolForDrops());
            }
            for (var stack : tools) {
                out.writeInt(BuiltInRegistries.ITEM.getId(stack.getItem()));
                var tool = stack.get(DataComponents.TOOL);
                out.writeInt(tool == null ? 0 : tool.damagePerBlock());
                out.writeBoolean(tool == null || tool.canDestroyBlocksInCreative());
                for (int id = 0; id < states.size(); ++id) {
                    var state = states.byId(id);
                    out.writeFloat(stack.getDestroySpeed(state));
                    out.writeBoolean(!state.requiresCorrectToolForDrops() || stack.isCorrectToolForDrops(state));
                }
            }
        }
    }
}
