import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.util.HashSet;
import java.util.Set;
import java.util.function.Predicate;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.XoroshiroRandomSource;

/** Capture placement and random draws in a bounded, synthetic patch crossing X and Z zero. */
public final class GlowstoneCheck {
    private final Set<BlockPos> lights = new HashSet<>();
    private final WorldgenRandom random;
    private final boolean walls;

    private GlowstoneCheck(long seed, boolean walls) {
        random = new WorldgenRandom(new XoroshiroRandomSource(seed));
        this.walls = walls;
    }

    private BlockState get(BlockPos p) {
        if (lights.contains(p)) return Blocks.GLOWSTONE.defaultBlockState();
        if (p.getY() >= 65 || (walls && ((p.getX() - 3 * p.getZ() + p.getY()) & 7) == 0)) {
            return Blocks.NETHERRACK.defaultBlockState();
        }
        return Blocks.AIR.defaultBlockState();
    }

    @SuppressWarnings("unchecked")
    private WorldGenLevel world() {
        return (WorldGenLevel) Proxy.newProxyInstance(getClass().getClassLoader(),
                new Class<?>[]{WorldGenLevel.class}, (self, method, args) -> {
                    return switch (method.getName()) {
                        case "getBlockState" -> get((BlockPos) args[0]);
                        case "isStateAtPosition" -> ((Predicate<BlockState>) args[1]).test(get((BlockPos) args[0]));
                        case "isEmptyBlock" -> get((BlockPos) args[0]).isAir();
                        case "getRandom" -> random;
                        case "setBlock" -> {
                            if (!((BlockState) args[1]).is(Blocks.GLOWSTONE)) throw new AssertionError("Unexpected block");
                            yield lights.add(((BlockPos) args[0]).immutable());
                        }
                        default -> {
                            if (method.isDefault()) yield InvocationHandler.invokeDefault(self, method, args);
                            throw new IllegalArgumentException(method.toString());
                        }
                    };
                });
    }

    private long fingerprint() {
        long hash = 1469598103934665603L;
        int seen = 0;
        for (int i = 0; i < 2700; i++) {
            var p = new BlockPos(i % 15 - 7, 64 - i / 225, i / 15 % 15 - 7);
            if (lights.contains(p)) {
                hash = (hash ^ i) * 1099511628211L;
                seen++;
            }
        }
        if (seen != lights.size()) throw new AssertionError("Outside configured area");
        return hash;
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var registry = MaterialTable.load().lookupOrThrow(Registries.FEATURE);
        var feature = registry.getValue(Identifier.withDefaultNamespace("glowstone_extra"));
        if (feature == null) throw new IllegalStateException("Missing glowstone feature");
        for (long seed : new long[]{1, 34, -903298721, 481516234200017L}) {
            for (boolean walls : new boolean[]{false, true}) {
                var test = new GlowstoneCheck(seed, walls);
                if (!feature.place(test.world(), null, test.random, new BlockPos(0, 64, 0))) {
                    throw new AssertionError("Missing growth");
                }
                System.out.println("spread " + seed + " " + walls + " " + test.random.getCount()
                        + " " + test.lights.size() + " " + Long.toUnsignedString(test.fingerprint()));
            }
        }
    }
}
