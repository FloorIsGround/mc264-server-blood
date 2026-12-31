import java.io.BufferedOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassTransform;
import java.lang.classfile.CodeBuilder;
import java.lang.classfile.CodeElement;
import java.lang.classfile.CodeTransform;
import java.lang.classfile.instruction.ReturnInstruction;
import java.lang.constant.ClassDesc;
import java.lang.constant.MethodTypeDesc;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Consumer;
import java.util.zip.DeflaterOutputStream;

import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.levelgen.structure.BoundingBox;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.CarvingMask;
import net.minecraft.world.level.levelgen.NoiseColumn;
import net.minecraft.world.level.levelgen.material.MaterialRuleContext;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.chunk.status.WorldGenContext;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.placement.PlacedFeature;

/**
 * Diagnostic-only events for an isolated run of the supplied 779 reference.
 * The observer runs only inside the disposable reference process.
 * The callbacks inspect existing fields without drawing from a random stream.
 */
public final class GenerationTrace {
    private static final Path ROOT = Path.of(System.getProperty("trace.dir","."));
    private static final Set<String> COLUMNS = new HashSet<>(java.util.List.of(
            System.getProperty("trace.columns","").split(",")));
    private static final ThreadLocal<GenerationTrace> ACTIVE = new ThreadLocal<>();
    private static final AtomicInteger ORDER = new AtomicInteger();
    private static final boolean INPUTS = Boolean.getBoolean("trace.materials");
    private static final boolean HISTORY = Boolean.getBoolean("trace.history");
    private record MaterialInputs(DataOutputStream out, int low, int span) {}
    private static final ThreadLocal<MaterialInputs> COLUMN = new ThreadLocal<>();
    private final WorldGenLevel level;
    private final java.util.IdentityHashMap<Object,BlockPos> sections = new java.util.IdentityHashMap<>();
    private final DataOutputStream events;
    private WorldgenRandom source;
    private int from;
    private boolean interested;
    private static final Set<String> REQUEST = Set.copyOf(java.util.Arrays.asList(
            System.getProperty("trace.placements","").split(",")));

    private static String key(WorldGenLevel level, ChunkAccess chunk) {
        var pos = chunk.getPos();
        return level.getLevel().dimension().identifier().getPath() + "_" + pos.x() + "_" + pos.z();
    }

    private static DataOutputStream stream(String name) throws IOException {
        return new DataOutputStream(new BufferedOutputStream(new DeflaterOutputStream(
                new BufferedOutputStream(Files.newOutputStream(ROOT.resolve(name))))));
    }

    private GenerationTrace(WorldGenLevel level, ChunkAccess owner, String key) throws IOException {
        // Bulk ore placement writes directly to sections rather than the level.
        for (int dx = -1; dx <= 1; dx++) for (int dz = -1; dz <= 1; dz++) {
            int x = owner.getPos().x()+dx;
            int z = owner.getPos().z()+dz;
            var col = level.getChunk(x,z,ChunkStatus.TERRAIN,false);
            if (col == null) throw new IOException("Missing adjacent terrain");
            var slices = col.getSections();
            for (int i = 0; i < slices.length; i++) {
                sections.put(slices[i],new BlockPos(16*x,col.getMinY()+16*i,16*z));
            }
        }
        this.level = level;
        events = stream(key + ".events");
        events.writeInt(ORDER.getAndIncrement());
    }

    public static void startColumn(Object region, Object column) throws IOException {
        if (!INPUTS) return;
        var chunk = (ChunkAccess)column;
        var name = key((WorldGenLevel)region,chunk);
        if (COLUMNS.contains(name)) {
            COLUMN.set(new MaterialInputs(stream(name+".materials"),chunk.getMinY(),chunk.getHeight()));
        }
    }

    public static void materialColumn(Object column, Object carving, int x, int z) throws IOException {
        var input = COLUMN.get();
        if (input==null) return;
        var noise = (NoiseColumn)column;
        var mask = (CarvingMask.Column)carving;
        var out = input.out();
        out.writeInt(x);
        out.writeInt(z);
        out.writeInt(noise.topBlockY());
        out.writeInt(noise.surfaceGradientX());
        out.writeInt(noise.surfaceGradientZ());
        for (int y=input.low();y<input.low()+input.span();y++) {
            var state=noise.getBlock(y);
            int code = state==NoiseColumn.SOLID ? 1 : state==NoiseColumn.AIR ? 0 : 2+Block.getId(state);
            if (code>32767) throw new IOException("Unexpected fluid");
            out.writeShort(code | (mask!=null && mask.isCarved(y) ? 32768 : 0));
        }
    }

    public static void materialDepth(Object obj) throws IOException {
        var input = COLUMN.get();
        if (input==null) return;
        var ctx = (MaterialRuleContext)obj;
        input.out().writeInt(ctx.surfaceDepth());
        input.out().writeInt(ctx.getMinSurfaceLevel());
    }

    public static void terrain(Object region, Object column) throws IOException {
        var input = COLUMN.get();
        if (input!=null) {
            COLUMN.remove();
            input.out().close();
        }
        writeColumn(region,column,".terrain");
        var level = (WorldGenLevel)region;
        var chunk = (ChunkAccess)column;
        var name = key(level, chunk);
        if (COLUMNS.contains(name)) recordStructures(level,chunk,name);
    }

    private static String bounds(BoundingBox b) {
        return b.minX()+" "+b.minY()+" "+b.minZ()+" "+b.maxX()+" "+b.maxY()+" "+b.maxZ();
    }

    // Keep structure origins separate from overlapping references.
    // Read existing starts without loading neighbors or changing their order.
    private static void recordStructures(WorldGenLevel level, ChunkAccess chunk, String name) throws IOException {
        var structures = level.registryAccess().lookupOrThrow(Registries.STRUCTURE);
        var rows = new StringBuilder();
        for (var ref : chunk.getAllReferences().entrySet()) {
            var id = structures.getKey(ref.getKey());
            var owners = ref.getValue().toLongArray();
            java.util.Arrays.sort(owners);
            for (long v : owners)
                rows.append("ref ").append(id).append(' ').append(ChunkPos.getX(v)).append(' ')
                    .append(ChunkPos.getZ(v)).append('\n');
        }
        for (var start : chunk.getAllStarts().values()) {
            if (start.getPieces().isEmpty()) continue;
            var id = structures.getKey(start.getStructure());
            rows.append("start ").append(id).append(' ').append(start.getPieces().size())
                .append(' ').append(bounds(start.getBoundingBox())).append('\n');
            for (var part : start.getPieces()) {
                var kind = BuiltInRegistries.STRUCTURE_PIECE.getKey(part.getType());
                rows.append("piece ").append(id).append(' ').append(kind).append(' ')
                    .append(part.getGenDepth()).append(' ').append(part.getOrientation()).append(' ')
                    .append(bounds(part.getBoundingBox())).append('\n');
            }
        }
        if (!rows.isEmpty()) Files.writeString(ROOT.resolve(name+".pieces"),rows);
    }

    public static void complete(Object context, Object column) throws IOException {
        var level = ((WorldGenContext)context).level();
        var chunk = (ChunkAccess)column;
        writeColumn(level,chunk,".complete");
        if (!HISTORY) return;
        var key = key(level,chunk);
        if (!COLUMNS.contains(key)) return;
        // A later save can contain fewer bees and fewer brushable blocks.
        // Observe existing block entities before the first simulation tick.
        var lines = new java.util.ArrayList<String>();
        for (var p : chunk.getBlockEntitiesPos()) {
            var data = chunk.getBlockEntityNbtForSaving(p,level.registryAccess());
            if (data == null) continue;
            String table = data.getStringOr("LootTable", "");
            int bees = data.getListOrEmpty("bees").size();
            if (table.isEmpty() && bees == 0) continue;
            lines.add(p.getX()+" "+p.getY()+" "+p.getZ()+" "+data.getLongOr("LootTableSeed",0L)
                    +" "+bees+" "+(table.isEmpty() ? "-" : table));
        }
        lines.sort(String::compareTo);
        Files.write(ROOT.resolve(key+".initial"), lines);
    }

    private static void writeColumn(Object region, Object column, String suffix) throws IOException {
        var chunk = (ChunkAccess)column;
        var key = key((WorldGenLevel)region, chunk);
        if (!COLUMNS.contains(key) && !(HISTORY && suffix.equals(".terrain"))) return;
        try (var out = stream(key + suffix)) {
            for (var section : chunk.getSections()) {
                for (int y = 0; y < 16; y++) for (int z = 0; z < 16; z++) for (int x = 0; x < 16; x++) {
                    out.writeShort(Block.getId(section.getBlockState(x, y, z)));
                }
            }
        }
    }

    public static void begin(Object region, Object column) throws IOException {
        var level = (WorldGenLevel)region;
        String k = key(level, (ChunkAccess)column);
        if (HISTORY && COLUMNS.contains(k)) {
            var registry = level.registryAccess().lookupOrThrow(Registries.STRUCTURE);
            var refs = new java.util.ArrayList<String>();
            for (var entry : ((ChunkAccess)column).getAllReferences().entrySet()) {
                if (entry.getValue().size() < 2) continue;
                String prefix = registry.getKey(entry.getKey()).toString() + " ";
                for (long pos : entry.getValue().toLongArray())
                    refs.add(prefix + ChunkPos.getX(pos) + " " + ChunkPos.getZ(pos));
            }
            if (!refs.isEmpty()) Files.write(ROOT.resolve(k+".references"), refs);
        }
        if (HISTORY || COLUMNS.contains(k)) ACTIVE.set(new GenerationTrace(level, (ChunkAccess)column, k));
    }

    private void flushFeature() throws IOException {
        if (source == null) return;
        events.writeByte(3);
        events.writeInt(source.getCount()-from);
    }

    public static void seed(Object source, int index, int stage) throws IOException {
        var log = ACTIVE.get();
        if (log == null) return;
        log.flushFeature();
        log.interested = false;
        log.source = (WorldgenRandom)source;
        log.from = log.source.getCount();
        log.events.writeByte(1);
        log.events.writeInt(stage);
        log.events.writeInt(index);
    }

    public static void name(Object placed) throws IOException {
        var log = ACTIVE.get();
        if (log == null) return;
        var reg = log.level.registryAccess().lookupOrThrow(Registries.PLACED_FEATURE);
        log.events.writeByte(2);
        String key = String.valueOf(reg.getKey((PlacedFeature)placed));
        log.interested = REQUEST.contains(key.replaceFirst("^minecraft:", ""));
        log.events.writeUTF(key);
    }

    public static void placement(Object type, Object pos) throws IOException {
        var log = ACTIVE.get();
        if (log == null || !log.interested) return;
        var p = (BlockPos)pos;
        log.events.writeByte(5);
        log.events.writeInt(log.source.getCount()-log.from);
        log.events.writeInt(p.getX());
        log.events.writeInt(p.getY());
        log.events.writeInt(p.getZ());
        log.events.writeShort(Block.getId(log.level.getBlockState(p)));
        log.events.writeShort(Block.getId(log.level.getBlockState(p.below())));
        log.events.writeUTF(type.getClass().getSimpleName());
        if (type instanceof net.minecraft.world.level.levelgen.feature.TreeFeature tree) {
            var registry = log.level.registryAccess().lookupOrThrow(Registries.FEATURE);
            log.events.writeByte(6);
            log.events.writeUTF(String.valueOf(registry.getKey(tree)));
        }
    }

    public static void endTree(boolean placed) throws IOException {
        var log=ACTIVE.get();
        if (log==null || !log.interested) return;
        log.events.writeByte(7);
        log.events.writeInt(log.source.getCount()-log.from);
        log.events.writeBoolean(placed);
    }

    public static void change(Object section, int x, int y, int z, Object value) throws IOException {
        var log = ACTIVE.get();
        if (log == null) return;
        var p = log.sections.get(section);
        if (p == null) return;
        log.events.writeByte(4);
        log.events.writeInt(p.getX()+x);
        log.events.writeInt(p.getY()+y);
        log.events.writeInt(p.getZ()+z);
        log.events.writeShort(Block.getId((BlockState)value));
    }

    public static void finish() throws IOException {
        var log = ACTIVE.get();
        if (log == null) return;
        ACTIVE.remove();
        log.flushFeature();
        log.events.close();
    }

    private interface Boundary {
        byte[] observe(byte[] bytes);
    }

    private static final java.util.Map<String, Boundary> HOOKS = new java.util.HashMap<>();

    private static void observe(String resource, String method, String result,
                                Consumer<CodeBuilder> first, Consumer<CodeBuilder> last) {
        String path = "net/minecraft/world/level/"+resource;
        HOOKS.put(path, bytes -> {
            var cf = ClassFile.of();
            var hook = new CodeTransform() {
                public void atStart(CodeBuilder code) {
                    if (first != null) first.accept(code);
                }
                public void accept(CodeBuilder code, CodeElement element) {
                    if (last != null && element instanceof ReturnInstruction) last.accept(code);
                    code.with(element);
                }
            };
            var model = cf.parse(bytes);
            var selected = model.methods().stream().filter(m -> m.methodName().equalsString(method) &&
                    m.methodType().stringValue().endsWith(result)).toList();
            if (selected.size() != 1) throw new IllegalStateException(path+" method count "+selected.size());
            return cf.transformClass(model, ClassTransform.transformingMethodBodies(selected.getFirst()::equals, hook));
        });
    }

    // The order-only run observes entry, without intercepting writes or
    // reading adjacent terrain. Keep disk activity out of the measured path.
    private static final java.util.concurrent.ConcurrentLinkedQueue<String> starts =
            new java.util.concurrent.ConcurrentLinkedQueue<>();

    public static void mark(Object region, Object column) {
        starts.add(key((WorldGenLevel)region, (ChunkAccess)column));
    }

    private static void observeOrder() {
        var two = MethodTypeDesc.ofDescriptor("(Ljava/lang/Object;Ljava/lang/Object;)V");
        observe("chunk/ChunkGenerator", "applyBiomeDecoration", ")V",
                b -> b.aload(1).aload(2).invokestatic(ClassDesc.of("GenerationTrace"), "mark", two), null);
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            try {
                Files.write(ROOT.resolve("starts.txt"), starts, java.nio.file.StandardOpenOption.CREATE_NEW);
            } catch (IOException e) {
                throw new java.io.UncheckedIOException(e);
            }
        }));
    }

    private static void observeFeatures() {
        var self = ClassDesc.of("GenerationTrace");
        var none = MethodTypeDesc.of(java.lang.constant.ConstantDescs.CD_void);
        var one = MethodTypeDesc.ofDescriptor("(Ljava/lang/Object;)V");
        var two = MethodTypeDesc.ofDescriptor("(Ljava/lang/Object;Ljava/lang/Object;)V");
        var index = MethodTypeDesc.ofDescriptor("(Ljava/lang/Object;II)V");
        observe("levelgen/NoiseBasedChunkGenerator", "buildTerrain", "/ChunkAccess;",
                b -> b.aload(5).aload(1).invokestatic(self, "startColumn", two),
                b -> b.aload(5).aload(1).invokestatic(self, "terrain", two));
        if (INPUTS) {
            var inputs = MethodTypeDesc.ofDescriptor("(Ljava/lang/Object;Ljava/lang/Object;II)V");
            observe("levelgen/ChunkTerrainBuilder", "fillColumn", ")V",
                    b -> b.aload(2).aload(5).iload(3).iload(4).invokestatic(self, "materialColumn", inputs), null);
            observe("levelgen/material/MaterialRuleContext","updateXZ",")V",
                    null,b -> b.aload(0).invokestatic(self,"materialDepth",one));
        }
        observe("chunk/ChunkGenerator", "applyBiomeDecoration", ")V",
                b -> b.aload(1).aload(2).invokestatic(self, "begin", two), b -> b.invokestatic(self, "finish", none));
        observe("levelgen/WorldgenRandom", "setFeatureSeed", ")V",
                b -> b.aload(0).iload(3).iload(4).invokestatic(self, "seed", index), null);
        observe("levelgen/placement/FeaturePlacer", "placeWithBiomeCheck", ")Z",
                b -> b.aload(1).invokestatic(self, "name", one), null);
        if (!REQUEST.equals(Set.of(""))) {
            for (String type : java.util.List.of("BambooFeature", "RandomSelectorFeature",
                    "TreeFeature", "SimpleBlockFeature", "SpeleothemClusterFeature",
                    "SpeleothemFeature", "MultifaceGrowthFeature", "SculkPatchFeature",
                    "VegetationPatchFeature", "BlockColumnFeature", "SimpleRandomSelectorFeature",
                    "IcebergFeature", "OreFeature", "SequenceFeature", "DeltaFeature",
                    "SteppedColumnClusterFeature", "FallenTreeFeature")) {
                observe("levelgen/feature/" + type, "place", "/BlockPos;)Z",
                        b -> b.aload(0).aload(4).invokestatic(self,"placement",two),
                        type.equals("TreeFeature") ? b -> b.dup().invokestatic(self,"endTree",
                            MethodTypeDesc.ofDescriptor("(Z)V")) : null);
            }
        }
        var change = MethodTypeDesc.ofDescriptor("(Ljava/lang/Object;IIILjava/lang/Object;)V");
        observe("chunk/LevelChunkSection", "setBlockState", "Z)Lnet/minecraft/world/level/block/state/BlockState;",
                null, b -> b.aload(0).iload(1).iload(2).iload(3).aload(4).invokestatic(self, "change", change));
        observe("chunk/status/ChunkStatusTasks", "generateSpawn", "/CompletableFuture;",
                b -> b.aload(0).aload(3).invokestatic(self, "complete", two), null);
    }

    /** Register only world-generation events with the test JVM at startup. */
    public static void premain(String options, java.lang.instrument.Instrumentation instrumentation) {
        java.lang.constant.ConstantDescs.CD_void.displayName();
        if (Boolean.getBoolean("trace.orderOnly")) observeOrder();
        else observeFeatures();
        instrumentation.addTransformer(new java.lang.instrument.ClassFileTransformer() {
            @Override
            public byte[] transform(ClassLoader loader, String name, Class<?> existing,
                                    java.security.ProtectionDomain domain, byte[] bytes) {
                Boundary b = HOOKS.get(name);
                if (b == null) return null;
                try {
                    return b.observe(bytes);
                } catch (RuntimeException ex) {
                    ex.printStackTrace();
                    return null;
                }
            }
        });
    }
}
