import java.nio.file.Path;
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
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.templatesystem.StructureTemplateManager;
import net.minecraft.world.level.storage.LevelStorageSource;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.world.level.levelgen.structure.placement.ConcentricRingsStructurePlacement;
import net.minecraft.world.level.levelgen.structure.pieces.StructurePieceSerializationContext;

/** Summaries of structure ownership, piece bounds, orientation and local choices. */
public final class StrongholdCheck {
    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var data = MaterialTable.load();
        var resources = new FallbackResourceManager(PackType.SERVER_DATA, "minecraft");
        resources.push(ServerPacksSource.createVanillaPackSource().fullResources());
        var groups = data.lookupOrThrow(Registries.STRUCTURE_SET);

        var settings = data.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(NoiseGeneratorSettings.OVERWORLD);
        var preset = data.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST)
            .getOrThrow(MultiNoiseBiomeSourceParameterLists.OVERWORLD);
        var source = MultiNoiseBiomeSource.createFromPreset(preset);
        var generator = new NoiseBasedChunkGenerator(source, settings);
        var heights = LevelHeightAccessor.create(-64, 384);
        var levels = LevelStorageSource.createDefault(Path.of("isolated-levels"));
        var set = groups.getValue(Identifier.withDefaultNamespace("strongholds"));
        var spread = (ConcentricRingsStructurePlacement)set.placement();
        var stronghold = (net.minecraft.world.level.levelgen.structure.structures.StrongholdStructure)
                set.structures().getFirst().structure().value();
        try (var access = levels.createAccess("layout")) {
            var templates = new StructureTemplateManager(resources, access, DataFixers.getDataFixer(),
                                                        data.lookupOrThrow(Registries.BLOCK));
            for (long seed : new long[]{34, 1, -903298721, 481516234200017L, 0, -99991}) {
                var state = RandomState.createForGenerator(data.lookupOrThrow(Registries.NOISE), seed, generator, heights);
                var sampler = state.createClimateSampler(SamplerContext.builder().enableCaches().build());
                var resolver = source.createResolver(sampler);
                var placements = net.minecraft.world.level.chunk.ChunkGeneratorStructureState.createForNormal(
                    state,seed,new net.minecraft.world.level.ChunkPos(0,0),source,groups);
                var ordered = placements.getRingPositionsFor(spread);
                if (ordered.size()!=spread.count()) throw new AssertionError("Missing rings");
                var context = new StructurePieceSerializationContext(data,templates);
                var output = new StringBuilder(64*1024);
                int index=0;
                for (var pos : ordered) {
                    var rng = new WorldgenRandom(new LegacyRandomSource(0));
                    rng.setLargeFeatureSeed(seed,pos.x(),pos.z());
                    var request = new Structure.GenerationContext(data,generator,source,sampler,resolver,
                        state,templates,rng,seed,pos,heights,stronghold.biomes()::contains);
                    var stub = stronghold.findGenerationPoint(request).orElseThrow();
                    var pieces = stub.getPiecesBuilder().buildOrThrow().pieces();
                    output.append("ring ").append(seed).append(' ').append(index++).append(' ')
                        .append(pos.x()).append(' ').append(pos.z()).append(' ').append(pieces.size()).append('\n');
                    for (var p : pieces) {
                        var tag = p.createTag(context);
                        for (String key : new String[]{"BB","GD","id","O"}) tag.remove(key);
                        var b=p.getBoundingBox();
                        output.append("piece ").append(BuiltInRegistries.STRUCTURE_PIECE.getKey(p.getType()).getPath())
                            .append(' ').append(p.getGenDepth()).append(' ').append(p.getOrientation())
                            .append(' ').append(b.minX()).append(' ').append(b.minY()).append(' ').append(b.minZ())
                            .append(' ').append(b.maxX()).append(' ').append(b.maxY()).append(' ').append(b.maxZ())
                            .append(' ').append(tag).append('\n');
                    }
                    if (output.length()>49152) { System.out.print(output); output.setLength(0); }
                }
                System.out.print(output);
            }
        }
    }
}
