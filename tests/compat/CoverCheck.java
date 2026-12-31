import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.EmptyBlockGetter;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.lighting.LightEngine;

/** Sample the light through a grass block's upper face and standing support separately. */
public final class CoverCheck {
    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        MaterialTable.load();
        var states = Block.BLOCK_STATE_REGISTRY;
        var grass = Blocks.GRASS_BLOCK.defaultBlockState();
        long light = 1, floor = 1, fluid = 1;
        int lit = 0, full = 0, dry = 0;
        for (int i = 0; i < states.size(); i++) {
            var state = states.byId(i);
            if (state == null || Block.getId(state) != i) throw new AssertionError("Registry gap");
            var shape = state.getCollisionShape(EmptyBlockGetter.INSTANCE, BlockPos.ZERO);
            if (Block.isFaceFull(shape, Direction.UP)) {
                floor = 31 * floor + i;
                full++;
            }
            if (state.getFluidState().isEmpty()) {
                fluid = 31 * fluid + i;
                dry++;
            }
            if (LightEngine.getLightDampeningInto(grass, state, Direction.UP, state.getLightDampening()) < 15) {
                light = 31 * light + i;
                lit++;
            }
        }
        System.out.println("states " + states.size());
        System.out.println("light " + lit + " " + Long.toUnsignedString(light));
        System.out.println("top " + full + " " + Long.toUnsignedString(floor));
        System.out.println("dry " + dry + " " + Long.toUnsignedString(fluid));
    }
}
