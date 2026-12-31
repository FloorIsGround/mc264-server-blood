import java.io.BufferedOutputStream;
import java.io.DataOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import net.minecraft.SharedConstants;
import net.minecraft.core.registries.Registries;
import net.minecraft.data.registries.VanillaRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.levelgen.Aquifer;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.densityfunction.DensityVolume;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;

/** Sample the installed 26.4.1 aquifer at fixed densities in a disposable volume. */
public final class AquiferCheck {
    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalArgumentException("Expected protocol 779");
        Bootstrap.bootStrap();
        var registry = VanillaRegistries.createWorldLookup();
        var settings = registry.lookupOrThrow(Registries.NOISE_SETTINGS)
            .getOrThrow(NoiseGeneratorSettings.OVERWORLD).value();
        var fluid = settings.aquifers().orElseThrow();
        var water = new Aquifer.FluidStatus(settings.seaLevel(), settings.defaultFluid());
        var lava = new Aquifer.FluidStatus(-54, Blocks.LAVA.defaultBlockState());
        Aquifer.FluidPicker picker = (x, y, z) -> y < -54 ? lava : water;
        long seed = Long.parseLong(args[0]);
        var state = RandomState.createForTesting(registry.lookupOrThrow(Registries.NOISE), seed, settings);
        var random = state.getOrCreateRandomFactory(Identifier.withDefaultNamespace("aquifer"));
        var samplers = state.samplersWithContext(SamplerContext.EMPTY_UNCACHED);
        int samples = 0;
        try (var sink = new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(Path.of(args[1]))))) {
            for (int cz = -3; cz <= 3; cz++) {
                for (int cx = -4; cx <= 2; cx++) {
                    int xx = cx * 16, zz = cz * 16;
                    var volume = new DensityVolume(16, 384, 16, xx, -64, zz);
                    var aquifer = fluid.create(samplers, random, volume, picker);
                    for (int y = -64; y < 72; y++) {
                        for (int z = zz; z < zz + 16; z += 2) {
                            for (int x = xx; x < xx + 16; x += 2) {
                                double density = ((x ^ z ^ y) & 1) == 0 ? -1.0 : -0.02;
                                var result = aquifer.computeSubstance(x, y, z, density);
                                int value = result == null ? 0 : result.isAir() ? 1 :
                                    result.is(Blocks.WATER) ? 2 : result.is(Blocks.LAVA) ? 3 : -1;
                                if (value < 0) throw new IllegalStateException("Unexpected substance");
                                sink.writeByte(value);
                                samples++;
                            }
                        }
                    }
                }
            }
        }
        Bootstrap.realStdoutPrintln("Aquifer " + seed + " " + samples + " samples");
    }
}
