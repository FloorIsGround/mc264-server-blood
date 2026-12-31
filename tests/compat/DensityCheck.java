import java.io.BufferedOutputStream;
import java.io.DataOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import net.minecraft.SharedConstants;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.MultiNoiseBiomeSourceParameterLists;
import net.minecraft.world.level.biome.TheEndBiomeSource;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.densityfunction.DensityVolume;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;

/** Capture volume samples before structure offsets, aquifers and surface rules. */
public final class DensityCheck {
    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var data = MaterialTable.load();
        var presets = data.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST);
        var noises = data.lookupOrThrow(Registries.NOISE);
        for (String spec : Files.readAllLines(Path.of(args[0]))) {
            String[] input = spec.strip().split("\\s+");
            String name = input[0];
            long seed = Long.parseLong(input[1]);
            boolean nether = input[2].equals("the_nether");
            boolean end = input[2].equals("the_end");
            if (!nether && !end && !input[2].equals("overworld")) throw new IllegalArgumentException(input[2]);
            var settings = data.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(end ? NoiseGeneratorSettings.END
                    : nether ? NoiseGeneratorSettings.NETHER : NoiseGeneratorSettings.OVERWORLD);
            var source = end ? TheEndBiomeSource.create(data.lookupOrThrow(Registries.BIOME))
                    : MultiNoiseBiomeSource.createFromPreset(presets.getOrThrow(nether
                            ? MultiNoiseBiomeSourceParameterLists.NETHER : MultiNoiseBiomeSourceParameterLists.OVERWORLD));
            var generator = new NoiseBasedChunkGenerator(source, settings);
            int low = nether || end ? 0 : -64;
            int size = nether || end ? 128 : 384;
            var heights = LevelHeightAccessor.create(low,nether || end ? 256 : size);
            var state = RandomState.createForGenerator(noises, seed, generator, heights);
            var pool = state.acquireDensityBufferPool();
            try (var dest = new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(
                    Path.of(args[1]).resolve(name+".floats"), StandardOpenOption.CREATE_NEW)))) {
                var field = settings.value().noiseRouter().finalDensity();
                for (int i = 3; i < input.length; i += 2) {
                    int x = Integer.parseInt(input[i]), z = Integer.parseInt(input[i + 1]);
                    var volume = new DensityVolume(16,size,16,x*16,low,z*16);
                    var context = SamplerContext.builder().useBufferArena(pool).enableCaches().build();
                    var sampler = state.samplersWithContext(context).get(field);
                    try (var samples = sampler.sampleVolume(volume)) {
                        for (int dx = 0; dx < 16; ++dx)
                            for (int dz = 0; dz < 16; ++dz)
                                for (int dy = 0; dy < size; ++dy)
                                    dest.writeFloat(samples.get(volume.indexUnchecked(dx,dy,dz)));
                    }
                }
            } finally {
                state.releaseDensityBufferPool(pool);
            }
            System.out.println("Density "+name+" "+(input.length-3)/2);
        }
        System.exit(0);
    }
}
