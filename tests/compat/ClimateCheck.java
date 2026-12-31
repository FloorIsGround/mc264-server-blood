import java.util.LinkedHashSet;
import java.util.TreeMap;
import net.minecraft.SharedConstants;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.biome.NoiseBiomeChunk;
import net.minecraft.world.level.chunk.PalettedContainerFactory;
import net.minecraft.world.level.biome.BiomeManager;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.MultiNoiseBiomeSourceParameterLists;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;

/** Trace two narrow taiga and dripstone transitions using the supplied runtime. */
public final class ClimateCheck {
    private record Q(int x, int y, int z) {}

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var data = MaterialTable.load();
        var settings = data.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(NoiseGeneratorSettings.OVERWORLD).value();
        var preset = data.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST)
                .getOrThrow(MultiNoiseBiomeSourceParameterLists.OVERWORLD);
        var source = MultiNoiseBiomeSource.createFromPreset(preset);
        var biomes = data.lookupOrThrow(Registries.BIOME);
        long seed = -903298721L;
        var state = RandomState.createForTesting(data.lookupOrThrow(Registries.NOISE), seed, settings);
        var sampler = state.createClimateSampler(SamplerContext.builder().enableCaches().build());
        var sections = LevelHeightAccessor.create(-64,384);
        var factory = PalettedContainerFactory.create(data);
        for (int[] pair : new int[][]{{-4,2},{0,-1},{-1,0},{1,-1}}) {
            var chunk = new NoiseBiomeChunk(sections, new ChunkPos(pair[0],pair[1]), factory);
            chunk.fillSections(factory, (x,y,z) -> source.getNoiseBiome(sampler.sample(x,y,z)), sections);
            int count = 0;
            long signature = 1;
            for (int y=-16; y<80; y++) {
                for (int z=pair[1]*4; z<pair[1]*4+4; z++) {
                    for (int x=pair[0]*4; x<pair[0]*4+4; x++) {
                        var biome = biomes.getKey(chunk.getNoiseBiome(x,y,z).value()).getPath();
                        if (biome.equals("dripstone_caves")) {
                            int slot = (y+16)*16 + (z&3)*4 + (x&3);
                            signature = signature * 31 + slot;
                            count++;
                        }
                        if ((x == -14 && y == -3 && z == 11) || (x == 1 && y == 4 && z == -4)) {
                            System.out.printf("stored %d %d %d %s%n",x,y,z,biome);
                        }
                    }
                }
            }
            System.out.printf("tile %d %d %d %s%n",pair[0],pair[1],count,Long.toUnsignedString(signature));
        }
        var selected = new LinkedHashSet<Q>();
        var resolver = new BiomeManager((x, y, z) -> {
            selected.addLast(new Q(x, y, z));
            return source.getNoiseBiome(sampler.sample(x, y, z));
        }, BiomeManager.obfuscateSeed(seed));
        for (int[] pos : new int[][]{{-53,-12,44},{-54,-11,44},{-53,-9,46},{-53,-8,44},
                {7,18,-13},{6,20,-13},{7,21,-14},{6,21,-15},{6,24,-15}}) {
            var biome = resolver.getBiome(pos[0],pos[1],pos[2]);
            System.out.printf("cell %d %d %d %s %s%n", pos[0],pos[1],pos[2],
                    selected.getLast(),biomes.getKey(biome.value()));
        }
        for (var cell : selected) {
            for (int y = cell.y - 1; y <= cell.y + 1; y++) {
                var target = sampler.sample(cell.x, y, cell.z);
                var best = new TreeMap<String,Long>();
                for (var pair : preset.value().parameters().values()) {
                    var key = biomes.getKey(pair.getSecond().value()).getPath();
                    if (key.equals("taiga") || key.equals("dripstone_caves")) {
                        best.merge(key, pair.getFirst().fitness(target), Long::min);
                    }
                }
                System.out.printf("quart %d %d %d %d %d %d %d %d %d %s %s%n", cell.x, y, cell.z,
                        target.temperature(), target.humidity(), target.continentalness(), target.erosion(),
                        target.depth(), target.weirdness(), biomes.getKey(source.getNoiseBiome(target).value()), best);
            }
        }
    }
}
