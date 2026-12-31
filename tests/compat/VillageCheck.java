import java.nio.file.Path;
import java.util.ArrayList;
import net.minecraft.SharedConstants;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Bootstrap;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.repository.ServerPacksSource;
import net.minecraft.server.packs.resources.FallbackResourceManager;
import net.minecraft.util.datafix.DataFixers;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.MultiNoiseBiomeSourceParameterLists;
import net.minecraft.world.level.levelgen.LegacyRandomSource;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;
import net.minecraft.world.level.levelgen.structure.PoolElementStructurePiece;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.placement.RandomSpreadStructurePlacement;
import net.minecraft.world.level.levelgen.structure.pools.SinglePoolElement;
import net.minecraft.world.level.levelgen.structure.structures.JigsawStructure;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplateManager;
import net.minecraft.world.level.storage.LevelStorageSource;

/** Resolve the local 779 generator's biome-filtered jigsaw candidates.
 *  Include both directions of every terrain junction in the fingerprints.
 */
public final class VillageCheck {
    private static Object field(Object ref, String key) throws ReflectiveOperationException {
        for (Class<?> owner=ref.getClass(); owner!=null; owner=owner.getSuperclass()) {
            try {
                var f=owner.getDeclaredField(key);
                f.setAccessible(true);
                return f.get(ref);
            } catch (NoSuchFieldException keepLooking) {}
        }
        throw new NoSuchFieldException(key);
    }

    // Include internal boxes, every participating room's openings and the
    // top connections separately from the bounding structure piece.
    private static void monument(net.minecraft.world.level.levelgen.structure.StructurePiece outer)
            throws ReflectiveOperationException {
        var faces=java.util.List.of(net.minecraft.core.Direction.NORTH, net.minecraft.core.Direction.EAST,
                                    net.minecraft.core.Direction.SOUTH, net.minecraft.core.Direction.WEST);
        for (var raw:(java.util.List<?>)field(outer,"childPieces")) {
            var child=(net.minecraft.world.level.levelgen.structure.StructurePiece)raw;
            var type=child.getClass().getSimpleName().replace("OceanMonument","").replace("Room","");
            if (type.equals("Simple") || type.equals("Wing")) type+=field(child,"mainDesign");
            var root=field(child,"roomDefinition");
            int index=-1, ports=0, capped=0;
            if(root!=null) {
                index=(int)field(root,"index");
                Object[] cells={root,null,null,null};
                if(type.contains("DoubleX")) cells[1]=((Object[])field(root,"connections"))[5];
                if(type.contains("DoubleZ") || type.equals("DoubleYZ")) cells[1]=((Object[])field(root,"connections"))[2];
                if(type.contains("Y")) for(int i=0;i<2;i++) {
                    if(cells[i]!=null) cells[2+i]=((Object[])field(cells[i],"connections"))[1];
                }
                for(int i=0;i<4;i++) if(cells[i]!=null) {
                    var openings=(boolean[])field(cells[i],"hasOpening");
                    for(int j=0;j<6;j++) if(openings[j]) ports|=1<<(6*i+j);
                    if(((Object[])field(cells[i],"connections"))[1]==null) capped|=1<<i;
                }
            }
            var b=child.getBoundingBox();
            System.out.printf("segment monument/%s %d 0 %d %d %d %d %d %d %d %d %d%n",type,
                    faces.indexOf(child.getOrientation()),index,ports,capped,
                    b.minX(),b.minY(),b.minZ(),b.maxX(),b.maxY(),b.maxZ());
        }
    }

    private static long fold(long h, int value) {
        return (h ^ Integer.toUnsignedLong(value)) * 1099511628211L;
    }

    private record Layout(int size, long value) {}

    private static Layout digest(Structure.GenerationStub stub, boolean details) {
        long hash = 0xcbf29ce484222325L;
        var parts = stub.getPiecesBuilder().buildOrThrow().pieces();
        for (var piece : parts) {
            var part = (PoolElementStructurePiece) piece;
            var name = part.getElement() instanceof SinglePoolElement single
                ? single.getTemplateLocation().getPath() : "*";
            for (int k = 0; k < name.length(); k++) hash = fold(hash, name.charAt(k));
            var pos = part.getPosition();
            var b = part.getBoundingBox();
            int[] values = {0, part.getRotation().ordinal(), pos.getX(), pos.getY(), pos.getZ(),
                b.minX(), b.minY(), b.minZ(), b.maxX(), b.maxY(), b.maxZ(),
                part.getGroundLevelDelta(), part.getJunctions().size()};
            for (int i : values) hash = fold(hash, i);
            if (details) System.out.println("piece " + name + " " + java.util.Arrays.toString(values));
            for (var j : part.getJunctions()) {
                int[] fields = {j.getSourceX(), j.getSourceGroundY(), j.getSourceZ(), j.getDeltaY()};
                for (int i : fields) hash = fold(hash, i);
                if (details) System.out.println("link " + java.util.Arrays.toString(fields));
            }
        }
        if (details) System.out.println("parts " + parts.size());
        return new Layout(parts.size(), hash);
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var data = MaterialTable.load();
        var resources = new FallbackResourceManager(PackType.SERVER_DATA, "minecraft");
        resources.push(ServerPacksSource.createVanillaPackSource().fullResources());
        var groups = data.lookupOrThrow(Registries.STRUCTURE_SET);
        String[] families = args.length == 0 ? new String[]{"villages"} : args;
        boolean end = families[0].equals("end_cities");
        boolean nether = families[0].equals("ruined_portals");
        var settings = data.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(end ? NoiseGeneratorSettings.END
                : nether ? NoiseGeneratorSettings.NETHER : NoiseGeneratorSettings.OVERWORLD);
        var preset = data.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST)
            .getOrThrow(nether ? MultiNoiseBiomeSourceParameterLists.NETHER : MultiNoiseBiomeSourceParameterLists.OVERWORLD);
        net.minecraft.world.level.biome.BiomeSource source = end
                ? net.minecraft.world.level.biome.TheEndBiomeSource.create(data.lookupOrThrow(Registries.BIOME))
                : MultiNoiseBiomeSource.createFromPreset(preset);
        var generator = new NoiseBasedChunkGenerator(source, settings);
        var heights = end || nether ? LevelHeightAccessor.create(0,256) : LevelHeightAccessor.create(-64,384);
        var levels = LevelStorageSource.createDefault(Path.of("isolated-levels"));
        boolean scattered = end || nether || families[0].equals("shipwrecks");
        boolean details = Boolean.getBoolean("villages.details");
        int radius = Integer.getInteger("villages.radius", families[0].equals("abandoned_camp") ? 4 : 2);
        try (var access = levels.createAccess("layout")) {
            var templates = new StructureTemplateManager(resources, access, DataFixers.getDataFixer(),
                                                        data.lookupOrThrow(Registries.BLOCK));
            var library = new java.util.IdentityHashMap<Object,String>();
            if (scattered) {
                var folders = java.util.Set.of("shipwreck","underwater_ruin","ruined_portal","igloo","woodland_mansion","end_city");
                for (var key : templates.listTemplates().toList()) {
                    if (folders.contains(key.getPath().split("/")[0])) {
                        templates.get(key).ifPresent(t -> library.put(t,key.getPath()));
                    }
                }
            }
            for (long seed : new long[]{34, 1, -903298721, 481516234200017L, 0, -99991}) {
                var state = RandomState.createForGenerator(data.lookupOrThrow(Registries.NOISE), seed, generator, heights);
                var sampler = state.createClimateSampler(SamplerContext.builder().enableCaches().build());
                var resolver = source.createResolver(sampler);
                var placements = net.minecraft.world.level.chunk.ChunkGeneratorStructureState.createForNormal(
                    state,seed,new net.minecraft.world.level.ChunkPos(0,0),source,groups);
                for (String family : families) {
                    var group = groups.getValue(Identifier.withDefaultNamespace(family));
                    var placement = (RandomSpreadStructurePlacement) group.placement();
                    long signature = 0xcbf29ce484222325L;
                    if (scattered) radius = family.equals("buried_treasures") ? 90 : end ? 9 : 5;
                    int starts = 0, size = 0;
                    for (int gx = -radius; gx <= radius; gx++) for (int gz = -radius; gz <= radius; gz++) {
                        var pos = placement.getPotentialStructureChunk(seed, gx * placement.spacing(), gz * placement.spacing());
                        if (!placement.isStructureChunk(placements,pos.x(),pos.z())) continue;
                        var choice = new WorldgenRandom(new LegacyRandomSource(0L));
                        choice.setLargeFeatureSeed(seed, pos.x(), pos.z());
                        var order = new ArrayList<>(group.structures());
                        while (!order.isEmpty()) {
                            var entry = order.remove(choice.nextInt(order.size()));
                            if (entry.weight() != 1) throw new IllegalStateException("Expected equal weights");
                            var rng = new WorldgenRandom(new LegacyRandomSource(0L));
                            rng.setLargeFeatureSeed(seed, pos.x(), pos.z());
                            var village = entry.structure().value();
                            var ctx = new Structure.GenerationContext(data, generator, source, sampler, resolver,
                                state, templates, rng, seed, pos, heights, village.biomes()::contains);
                            var result = scattered ? village.findValidGenerationPoint(ctx)
                                : ((JigsawStructure)village).findGenerationPoint(ctx);
                            if (result.isEmpty()) continue;
                            var stub = result.orElseThrow();
                            var at = stub.position();
                            if (!village.biomes().contains(resolver.getNoiseBiome(
                                at.getX() >> 2, at.getY() >> 2, at.getZ() >> 2))) continue;
                            if (scattered) {
                                var id = data.lookupOrThrow(Registries.STRUCTURE).getKey(village);
                                System.out.printf("layout %d %s %d %d %d %d %s %d %d %d%n",
                                    seed, family, gx, gz, pos.x(), pos.z(), id.getPath(), at.getX(), at.getY(), at.getZ());
                                for (var part : stub.getPiecesBuilder().buildOrThrow().pieces()) {
                                    String key = "*";
                                    var anchor = net.minecraft.core.BlockPos.ZERO;
                                    int flip = 0;
                                    if (part instanceof net.minecraft.world.level.levelgen.structure.TemplateStructurePiece piece) {
                                        key = library.get(piece.template());
                                        if (key == null) throw new IllegalStateException("Unindexed structure " + id);
                                        anchor = piece.templatePosition();
                                        flip = piece.placeSettings().getMirror().ordinal();
                                    }
                                    var box = part.getBoundingBox();
                                    System.out.printf("segment %s %d %d %d %d %d %d %d %d %d %d %d%n",
                                        key, part.getRotation() == null ? -1 : part.getRotation().ordinal(), flip, anchor.getX(), anchor.getY(), anchor.getZ(),
                                        box.minX(), box.minY(), box.minZ(), box.maxX(), box.maxY(), box.maxZ());
                                    size++;
                                    if (family.equals("ocean_monuments")) monument(part);
                                }
                                starts++;
                                break;
                            }
                            System.out.printf("%s %d %d %d %d %d %d %d %d %d%n",
                                family.equals("villages") ? "village" : family + "_start", seed, gx, gz, pos.x(), pos.z(),
                                group.structures().indexOf(entry), at.getX(), at.getY(), at.getZ());
                            Layout layout = digest(stub, details);
                            System.out.println("digest " + Long.toUnsignedString(layout.value()));
                            int[] keys = {gx, gz, pos.x(), pos.z(), group.structures().indexOf(entry),
                                at.getX(), at.getY(), at.getZ()};
                            for (int k : keys) signature = fold(signature, k);
                            signature = (signature ^ layout.value()) * 1099511628211L;
                            size += layout.size();
                            starts++;
                            break;
                        }
                    }
                    System.out.printf("%s %d %d %d %s%n", family, seed, starts, size, Long.toUnsignedString(signature));
                }
            }
        }
    }
}
