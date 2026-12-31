import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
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

/** Query the private server's actual weighted start, biome filter and complete
 *  jigsaw layout. No placement data from these checks is used by the server.
 */
public final class BastionCheck {
    private static long fold(long h, int value) {
        return (h ^ Integer.toUnsignedLong(value)) * 1099511628211L;
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var data = MaterialTable.load();
        var resources = new FallbackResourceManager(PackType.SERVER_DATA, "minecraft");
        resources.push(ServerPacksSource.createVanillaPackSource().fullResources());
        var structure = (JigsawStructure) data.lookupOrThrow(Registries.STRUCTURE)
            .getValue(Identifier.withDefaultNamespace("bastion_remnant"));
        var set = data.lookupOrThrow(Registries.STRUCTURE_SET)
            .getValue(Identifier.withDefaultNamespace("nether_complexes"));
        var placement = (RandomSpreadStructurePlacement) set.placement();
        var settings = data.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(NoiseGeneratorSettings.NETHER);
        var preset = data.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST)
            .getOrThrow(MultiNoiseBiomeSourceParameterLists.NETHER);
        var source = MultiNoiseBiomeSource.createFromPreset(preset);
        var generator = new NoiseBasedChunkGenerator(source, settings);
        var heights = LevelHeightAccessor.create(0, 256);
        var levels = LevelStorageSource.createDefault(Path.of("isolated-levels"));
        Set<String> roots = new HashSet<>();
        int starts = 0, rejected = 0, changed = 0, total = 0;
        try (var access = levels.createAccess("layout")) {
            var manager = new StructureTemplateManager(resources, access, DataFixers.getDataFixer(),
                                                       data.lookupOrThrow(Registries.BLOCK));
            for (long seed : new long[]{34, 1, -903298721, 481516234200017L, 0, -99991}) {
                var state = RandomState.createForGenerator(data.lookupOrThrow(Registries.NOISE), seed, generator, heights);
                var sampler = state.createClimateSampler(SamplerContext.builder().enableCaches().build());
                var resolver = source.createResolver(sampler);
                for (int gx = -2; gx <= 2; gx++) for (int gz = -2; gz <= 2; gz++) {
                    var pos = placement.getPotentialStructureChunk(seed, gx * 27, gz * 27);
                    var rng = new WorldgenRandom(new LegacyRandomSource(0L));
                    rng.setLargeFeatureSeed(seed, pos.x(), pos.z());
                    int choice = rng.nextInt(5);
                    rng.setLargeFeatureSeed(seed, pos.x(), pos.z());
                    var ctx = new Structure.GenerationContext(data, generator, source, sampler, resolver, state,
                        manager, rng, seed, pos, heights, structure.biomes()::contains);
                    var stub = structure.findGenerationPoint(ctx).orElseThrow();
                    var center = stub.position();
                    boolean origin = structure.biomes().contains(resolver.getNoiseBiome(pos.x()*4, 33>>2, pos.z()*4));
                    boolean accepted = structure.biomes().contains(resolver.getNoiseBiome(
                        center.getX()>>2, center.getY()>>2, center.getZ()>>2));
                    if (choice >= 2 && !accepted) rejected++;
                    if (choice >= 2 && origin != accepted) changed++;
                    var parts = stub.getPiecesBuilder().buildOrThrow().pieces();
                    long hash = 0xcbf29ce484222325L;
                    for (int i = 0; i < parts.size(); i++) {
                        var part = (PoolElementStructurePiece) parts.get(i);
                        var template = ((SinglePoolElement)part.getElement()).getTemplateLocation().getPath();
                        if (i == 0) roots.add(template);
                        var box = part.getBoundingBox();
                        var loc = part.getPosition();
                        for (int k = 0; k < template.length(); k++) hash = fold(hash, template.charAt(k));
                        int[] fields = {0, part.getRotation().ordinal(), loc.getX(), loc.getY(), loc.getZ(),
                            box.minX(), box.minY(), box.minZ(), box.maxX(), box.maxY(), box.maxZ()};
                        for (int v : fields) hash = fold(hash, v);
                        if (seed == 34 && gx == 0 && gz == 0)
                            System.out.println("assembly " + template + " " + java.util.Arrays.toString(fields));
                    }
                    starts++;
                    total += parts.size();
                    System.out.printf("bastion %d %d %d %d %d %d %d %d %d %d %d %d %s%n", seed, gx, gz,
                        pos.x(), pos.z(), choice, center.getX(), center.getY(), center.getZ(),
                        accepted ? 1 : 0, origin ? 1 : 0, parts.size(), Long.toUnsignedString(hash));
                }
            }
        }
        if (roots.size() != 4 || starts != 150 || rejected == 0) throw new AssertionError(roots);
        System.out.printf("Checked %d starts, %d pieces, %d fallback fortresses, %d changed filters%n",
                          starts, total, rejected, changed);
    }
}
