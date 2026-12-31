import com.google.gson.Gson;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.function.Predicate;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.PalettedContainerFactory;
import net.minecraft.world.level.chunk.ProtoChunk;
import net.minecraft.world.level.chunk.UpgradeData;
import net.minecraft.world.level.levelgen.LegacyRandomSource;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.structure.BoundingBox;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.StructurePiece;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadStructurePlacement;
import net.minecraft.world.level.levelgen.structure.structures.NetherFortressStructure;

/** Compare native fortress planning with a verified, private 26.4.1 server.
 *  Optionally extract the fixed, oriented pieces as placement runs. All
 *  locations, weights, intersections and random endpoints remain dynamic.
 */
public final class FortressCheck {
    private static final List<String> TYPES = List.of(
        "BridgeStraight", "BridgeCrossing", "RoomCrossing", "StairsRoom", "MonsterThrone",
        "CastleEntrance", "CastleSmallCorridorPiece", "CastleSmallCorridorCrossingPiece",
        "CastleSmallCorridorRightTurnPiece", "CastleSmallCorridorLeftTurnPiece",
        "CastleCorridorStairsPiece", "CastleCorridorTBalconyPiece", "CastleStalkRoom",
        "BridgeEndFiller", "StartPiece");
    private static final List<Direction> FACING = List.of(
        Direction.NORTH, Direction.EAST, Direction.SOUTH, Direction.WEST);
    private final RegistryAccess data;
    private final NetherFortressStructure fortress;
    private final RandomSpreadStructurePlacement placement;
    private final LevelHeightAccessor heights = LevelHeightAccessor.create(0, 256);
    private final ProtoChunk scratch;
    private final Map<Integer, List<int[]>> pieces = new TreeMap<>();

    private FortressCheck(RegistryAccess registries) {
        data = registries;
        fortress = (NetherFortressStructure) data.lookupOrThrow(Registries.STRUCTURE)
            .getValue(Identifier.withDefaultNamespace("fortress"));
        var set = data.lookupOrThrow(Registries.STRUCTURE_SET)
            .getValue(Identifier.withDefaultNamespace("nether_complexes"));
        placement = (RandomSpreadStructurePlacement) set.placement();
        scratch = new ProtoChunk(new ChunkPos(0, 0), UpgradeData.EMPTY, heights,
                                 PalettedContainerFactory.create(data), null);
    }

    private static long fold(long h, int value) {
        return (h ^ Integer.toUnsignedLong(value)) * 1099511628211L;
    }

    private static int detail(int type, StructurePiece piece) throws ReflectiveOperationException {
        if (type != 8 && type != 9 && type != 13) return 0;
        var field = piece.getClass().getDeclaredField(type == 13 ? "selfSeed" : "isNeedingChest");
        field.setAccessible(true);
        return type == 13 ? field.getInt(piece) : (field.getBoolean(piece) ? 1 : 0);
    }

    // A one-block air gap below the local floor records the support footprint.
    // A run on that layer is extended down to real terrain by the ARM server.
    private static final class Canvas {
        private final BoundingBox box;
        private final Map<Integer, BlockState> states = new TreeMap<>();

        Canvas(BoundingBox bounds) {
            box = bounds;
        }

        int index(BlockPos p) {
            int x = p.getX() - box.minX(), z = p.getZ() - box.minZ(), y = p.getY() - box.minY() + 1;
            if (x < 0 || x > 31 || z < 0 || z > 31 || y < 0 || y > 31) return -1;
            return x | (z << 5) | (y << 10);
        }

        BlockState get(BlockPos p) {
            if (p.getY() < box.minY() - 1) return Blocks.NETHERRACK.defaultBlockState();
            return states.getOrDefault(index(p), Blocks.AIR.defaultBlockState());
        }

        List<int[]> runs() {
            List<int[]> result = new ArrayList<>();
            int[] last = null;
            for (var entry : states.entrySet()) {
                int n = entry.getKey(), state = Block.getId(entry.getValue());
                if (n < 0 || n >= 32768 || state < 0) throw new IllegalStateException("Bad local state");
                if (last != null && last[2] == state && n == last[0] + last[1] && (n & 31) != 0) {
                    last[1]++;
                } else {
                    last = new int[]{n, 1, state};
                    result.add(last);
                }
            }
            return result;
        }
    }

    @SuppressWarnings("unchecked")
    private void capture(int key, StructurePiece piece) {
        var canvas = new Canvas(piece.getBoundingBox());
        var rng = new LegacyRandomSource(0L);
        var world = (WorldGenLevel) Proxy.newProxyInstance(getClass().getClassLoader(),
            new Class<?>[]{WorldGenLevel.class}, (self, method, args) -> switch (method.getName()) {
                case "getBlockState" -> canvas.get((BlockPos) args[0]);
                case "getFluidState" -> canvas.get((BlockPos) args[0]).getFluidState();
                case "isEmptyBlock" -> canvas.get((BlockPos) args[0]).isAir();
                case "isStateAtPosition" -> ((Predicate<BlockState>) args[1]).test(canvas.get((BlockPos) args[0]));
                case "setBlock" -> {
                    int n = canvas.index((BlockPos) args[0]);
                    canvas.states.put(n, (BlockState) args[1]);
                    yield true;
                }
                case "getBlockEntity", "scheduleTick" -> null;
                case "getMinY" -> 0;
                case "getHeight" -> 256;
                case "getRandom" -> rng;
                case "getChunk" -> scratch;
                case "registryAccess" -> data;
                default -> {
                    if (method.isDefault()) yield InvocationHandler.invokeDefault(self, method, args);
                    throw new IllegalArgumentException(method.toString());
                }
            });
        var center = piece.getBoundingBox().getCenter();
        piece.postProcess(world, null, null, rng, BoundingBox.infinite(), new ChunkPos(center.getX() >> 4, center.getZ() >> 4), center);
        var cells = canvas.runs();
        if (cells.isEmpty()) throw new AssertionError("Missing writes");
        pieces.put(key, cells);
    }

    private void plan(long seed, int regionX, int regionZ, boolean trace) throws Exception {
        var pos = placement.getPotentialStructureChunk(seed, regionX * 27, regionZ * 27);
        var random = new WorldgenRandom(new LegacyRandomSource(0L));
        random.setLargeFeatureSeed(seed, pos.x(), pos.z());
        int choice = random.nextInt(5);
        random.setLargeFeatureSeed(seed, pos.x(), pos.z());
        var ctx = new Structure.GenerationContext(data, null, null, null, null, null, null,
                                                   random, seed, pos, heights, biome -> true);
        var parts = fortress.findGenerationPoint(ctx).orElseThrow().getPiecesBuilder().buildOrThrow().pieces();
        long hash = 0xcbf29ce484222325L;
        for (var part : parts) {
            int id = TYPES.indexOf(part.getClass().getSimpleName());
            int facing = FACING.indexOf(part.getOrientation());
            if (id < 0 || facing < 0) throw new AssertionError(part.getClass().getSimpleName());
            var box = part.getBoundingBox();
            int info = detail(id, part);
            int[] fields = {id, part.getGenDepth(), facing, box.minX(), box.minY(), box.minZ(),
                            box.maxX(), box.maxY(), box.maxZ(), info};
            for (int v : fields) hash = fold(hash, v);
            if (trace) System.out.println("piece " + java.util.Arrays.toString(fields));
            if (id < 13) {
                int key = (id * 4 + facing) * 2 + info;
                if (!pieces.containsKey(key)) capture(key, part);
            }
        }
        System.out.printf("fort %d %d %d %d %d %d %d %s%n", seed, regionX, regionZ,
                          pos.x(), pos.z(), choice, parts.size(), Long.toUnsignedString(hash));
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var test = new FortressCheck(MaterialTable.load());
        for (long seed : new long[]{34, 1, -903298721, 481516234200017L, 0, -99991}) {
            for (int x = -2; x <= 2; x++) {
                for (int z = -2; z <= 2; z++) test.plan(seed, x, z, seed == 34 && x == 0 && z == 0);
            }
        }
        if (test.pieces.size() != 60) throw new AssertionError("Got " + test.pieces.keySet());
        System.out.println("Shaped pieces " + test.pieces.size());
        if (args.length == 1) {
            var out = Path.of(args[0]);
            Files.writeString(out, new Gson().toJson(test.pieces) + "\n");
        }
    }
}
