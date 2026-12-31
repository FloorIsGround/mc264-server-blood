import java.util.HashMap;
import java.util.Map;
import net.minecraft.SharedConstants;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.MultiNoiseBiomeSourceParameterLists;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.XoroshiroRandomSource;
import net.minecraft.world.level.levelgen.densityfunction.SamplerContext;

/** Locate candidate windows using climate and placement draws, before
 * generating any terrain. Validate actual outcomes with complete traces. */
public final class TerrainScout {
    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if(SharedConstants.getProtocolVersion()!=779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var data=MaterialTable.load();
        var settings=data.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(NoiseGeneratorSettings.OVERWORLD);
        var preset=data.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST)
                .getOrThrow(MultiNoiseBiomeSourceParameterLists.OVERWORLD);
        var source=MultiNoiseBiomeSource.createFromPreset(preset);
        var generator=new NoiseBasedChunkGenerator(source,settings);
        var biomes=data.lookupOrThrow(Registries.BIOME);
        long[] seeds=args.length==0 ? new long[]{34,1,-903298721,481516234200017L}
                : java.util.Arrays.stream(args[0].split(",")).mapToLong(Long::parseLong).toArray();
        for(long seed : seeds) for(boolean end:new boolean[]{false,true}) {
            net.minecraft.world.level.biome.BiomeSource alternate=end
                    ?net.minecraft.world.level.biome.TheEndBiomeSource.create(biomes)
                    :MultiNoiseBiomeSource.createFromPreset(data.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST)
                        .getOrThrow(MultiNoiseBiomeSourceParameterLists.NETHER));
            var extra=new NoiseBasedChunkGenerator(alternate,data.lookupOrThrow(Registries.NOISE_SETTINGS)
                    .getOrThrow(end?NoiseGeneratorSettings.END:NoiseGeneratorSettings.NETHER));
            var state=RandomState.createForGenerator(data.lookupOrThrow(Registries.NOISE),seed,extra,LevelHeightAccessor.create(0,256));
            var resolver=alternate.createResolver(state.createClimateSampler(SamplerContext.builder().enableCaches().build()));
            var seen=new java.util.HashSet<String>();
            for(int r=0;r<=20;r++) for(int i= -r;i<=r;i++) for(int j= -r;j<=r;j++) {
                if(Math.max(Math.abs(i),Math.abs(j))!=r) continue;
                int x=12*i,z=12*j;
                var biome=resolver.getNoiseBiome(x*4+2,16,z*4+2);
                String name=biomes.getKey(biome.value()).getPath();
                if(seen.add(name)) System.out.printf("other %d %s %s %d %d%n",seed,end?"the_end":"the_nether",name,x,z);
            }
        }
        for(long seed : seeds) {
            var state=RandomState.createForGenerator(data.lookupOrThrow(Registries.NOISE),seed,generator,
                                                      LevelHeightAccessor.create(-64,384));
            var resolver=source.createResolver(state.createClimateSampler(SamplerContext.builder().enableCaches().build()));
            var draws=new WorldgenRandom(new XoroshiroRandomSource(seed));
            Map<String,Integer> count=new HashMap<>();
            int wells=0;
            for(int r=0;r<=1100;r++) {
                int step=Math.max(1,2*r);
                for(int i=0;i<=2*r;i++) for(int j=0;j<=2*r;j+=i==0 || i==2*r ? 1 : step) {
                    int x=i-r,z=j-r;
                    if(r<=900 && x%8==0 && z%8==0) for(int height:new int[]{68,-16,144}) {
                        var biome=resolver.getNoiseBiome(x*4+2,height>>2,z*4+2);
                        String name=biomes.getKey(biome.value()).getPath();
                        int n=count.getOrDefault(name,0);
                        if(n>=12) continue;
                        int coral=(int)Math.ceil(20*Biome.BIOME_INFO_NOISE.get(x/25.0,z/25.0));
                        if(name.equals("warm_ocean") && (coral<6 || height!=68)) continue;
                        count.put(name,n+1);
                        System.out.printf("site %d %s %d %d %d %d%n",seed,name,x,z,height,coral);
                    }
                    if(wells==20) continue;
                    // 779 places the well at step four, feature index two.
                    long salt=draws.setDecorationSeed(seed,x*16,z*16);
                    draws.setFeatureSeed(salt,2,4);
                    if(draws.nextFloat()>=0.001f) continue;
                    int px=x*16+draws.nextInt(16),pz=z*16+draws.nextInt(16);
                    var biome=resolver.getNoiseBiome(px>>2,16,pz>>2);
                    if(!biomes.getKey(biome.value()).getPath().equals("desert")) continue;
                    System.out.printf("well %d %d %d %d %d%n",seed,x,z,px,pz);
                    wells++;
                }
            }
            System.out.printf("survey %d %d %d%n",seed,count.size(),wells);
        }
    }
}
