import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.MultiNoiseBiomeSourceParameterLists;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.PalettedContainerFactory;
import net.minecraft.world.level.chunk.ProtoChunk;
import net.minecraft.world.level.chunk.UpgradeData;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.WorldgenRandom;
import net.minecraft.world.level.levelgen.XoroshiroRandomSource;

/** Exercise every configured ore against mixed substrates, air and chunk seams. */
public final class OreCheck {
    private final ProtoChunk[] columns = new ProtoChunk[9];
    private final RegistryAccess data;

    OreCheck(RegistryAccess data) {
        this.data = data;
        var states = PalettedContainerFactory.create(data);
        for (int z=-1; z<=1; z++) for (int x=-1; x<=1; x++)
            columns[(z+1)*3+x+1] = new ProtoChunk(new ChunkPos(x,z),UpgradeData.EMPTY,
                    LevelHeightAccessor.create(-64,384),states,null);
    }

    ProtoChunk column(int x,int z) {
        if (Math.abs(x)>1 || Math.abs(z)>1) throw new AssertionError("Out of fixture");
        return columns[(z+1)*3+x+1];
    }
    ProtoChunk column(BlockPos p) { return column(p.getX()>>4,p.getZ()>>4); }

    static BlockState initial(int x,int y,int z,int i,boolean nether,boolean ice) {
        int mix=(x*7+y*11+z*13+i)&31;
        if ((i&1)!=0 && mix<3) return Blocks.AIR.defaultBlockState();
        if (nether) return Blocks.NETHERRACK.defaultBlockState();
        // Some successful replacement rules leave their host unchanged.
        // Those must still admit the second member of a sequence.
        if (ice && (i&3)==0) return Blocks.STONE.defaultBlockState();
        if (ice && (i&2)!=0) return (mix<16?Blocks.PACKED_ICE:Blocks.CALCITE).defaultBlockState();
        return (mix<16? Blocks.STONE : mix<28? Blocks.DEEPSLATE: Blocks.TUFF).defaultBlockState();
    }

    WorldGenLevel level() {
        return (WorldGenLevel)Proxy.newProxyInstance(getClass().getClassLoader(),
            new Class<?>[]{WorldGenLevel.class},(self,method,args)->switch(method.getName()) {
                case "getChunk" -> args[0] instanceof BlockPos p?column(p):column((int)args[0],(int)args[1]);
                case "getBlockState" -> column((BlockPos)args[0]).getBlockState((BlockPos)args[0]);
                case "getFluidState" -> column((BlockPos)args[0]).getFluidState((BlockPos)args[0]);
                case "setBlock" -> {
                    var p=(BlockPos)args[0];
                    yield column(p).setBlockState(p,(BlockState)args[1],(int)args[2])!=args[1];
                }
                case "getMinY" -> -64;
                case "getHeight" -> args==null?384:73;
                case "hasChunk","ensureCanWrite","anyHeightMatches" -> true;
                case "registryAccess" -> data;
                default -> {
                    if (method.isDefault()) yield InvocationHandler.invokeDefault(self,method,args);
                    throw new IllegalArgumentException(method.toString());
                }
            });
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var registries = MaterialTable.load();
        var registry = registries.lookupOrThrow(Registries.FEATURE);
        var settings = registries.lookupOrThrow(Registries.NOISE_SETTINGS).getOrThrow(NoiseGeneratorSettings.OVERWORLD);
        var preset = registries.lookupOrThrow(Registries.MULTI_NOISE_BIOME_SOURCE_PARAMETER_LIST)
                .getOrThrow(MultiNoiseBiomeSourceParameterLists.OVERWORLD);
        var generator = new NoiseBasedChunkGenerator(MultiNoiseBiomeSource.createFromPreset(preset), settings);
        var probe = new OreCheck(registries);
        var level = probe.level();
        var pos = new BlockPos.MutableBlockPos();
        int types=0;
        for (var key : registry.keySet().stream().sorted().toList()) {
            boolean ice=key.getPath().startsWith("ice_cave_ore_");
            if (!ice && !key.getPath().startsWith("ore_")) continue;
            types++;
            boolean nether=switch(key.getPath().substring(4)) {
                case "ancient_debris_large","ancient_debris_small","blackstone","gravel_nether",
                     "magma","nether_gold","quartz","soul_sand" -> true;
                default -> false;
            };
            // Large capsules are the most sensitive to trigonometric rounding.
            int runs=key.getPath().equals("ore_andesite")?544:32;
            for (int i=0;i<runs;i++) {
                long seed=1L+i*104729L;
                var rng=new WorldgenRandom(new XoroshiroRandomSource(seed));
                for (int z=-14;z<=14;z++) for (int x=-14;x<=14;x++) for (int y=56;y<=72;y++) {
                    pos.set(x,y,z);
                    probe.column(pos).setBlockState(pos,initial(x,y,z,i,nether,ice),2);
                }
                var feature=registry.getValue(key);
                boolean ok=feature.place(level,generator,rng,new BlockPos(0,64,0));
                var row=new StringBuilder("feature "+key+" "+seed+" "+ok+" "+rng.nextInt());
                for (int z=-14;z<=14;z++) for (int x=-14;x<=14;x++) for (int y=56;y<=72;y++) {
                    pos.set(x,y,z);
                    var state=probe.column(pos).getBlockState(pos);
                    if (state!=initial(x,y,z,i,nether,ice)) row.append(' ').append(x).append(',').append(y)
                        .append(',').append(z).append(',').append(Block.getId(state));
                }
                System.out.println(row);
            }
        }
        if (types!=48) throw new IllegalStateException("Unexpected ore registry");
    }
}
