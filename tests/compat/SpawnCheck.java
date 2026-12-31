import net.minecraft.SharedConstants;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.NoiseSpawnFinder;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;

/** Record exact search coordinates before dry-ground selection on the supplied server. */
public final class SpawnCheck {
    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var data = MaterialTable.load();
        var settings = data.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(NoiseGeneratorSettings.OVERWORLD).value();
        var noises = data.lookupOrThrow(Registries.NOISE);
        for (long seed : new long[]{34, -903298721, 1, 481516234200017L, 0, 2, 3, 4, 5, 6, 7, 8,
                9, 10, -1, -2, -3, -4, -5, 1234, 1729, 549755813888L, -4319050723L, Long.MAX_VALUE}) {
            var state = RandomState.createForTesting(noises, seed, settings);
            var samples = state.samplersWithContext(SamplerContext.builder().enableCaches().build());
            var pos = NoiseSpawnFinder.findSpawnPosition(settings.spawnTarget(), samples);
            System.out.printf("origin %d %d %d%n", seed, pos.getX(), pos.getZ());
        }
    }
}
