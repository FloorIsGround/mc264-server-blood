import com.google.gson.Gson;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Predicate;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.RegistryAccess;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.server.Bootstrap;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.PalettedContainerFactory;
import net.minecraft.world.level.chunk.ProtoChunk;
import net.minecraft.world.level.chunk.UpgradeData;
import net.minecraft.world.level.levelgen.structure.BoundingBox;
import net.minecraft.world.level.levelgen.structure.StructurePiece;
import net.minecraft.world.level.levelgen.structure.structures.DesertPyramidPiece;
import net.minecraft.world.level.levelgen.structure.structures.JungleTemplePiece;
import net.minecraft.world.level.levelgen.structure.structures.SwampHutPiece;

/** Read the operator's 779 oriented hut and temple shapes on a level bed.
 * The native generator resolves height, terrain clipping, material rolls,
 * cellar archaeology, footings, residents and sealed loot for each site.
 */
public final class TempleStencils {
    private final RegistryAccess data;
    private final ProtoChunk scratch;
    private final Map<BlockPos,BlockState> live=new HashMap<>();
    private final List<Integer> rows=new ArrayList<>();
    private int support, random, kind, stairIndex = -1;

    private TempleStencils(RegistryAccess data) {
        this.data=data;
        scratch=new ProtoChunk(new ChunkPos(0,0), UpgradeData.EMPTY, LevelHeightAccessor.create(-64,384),
                               PalettedContainerFactory.create(data),null);
    }

    private BlockState read(BlockPos p) {
        return live.getOrDefault(p,(p.getY()<support ? Blocks.STONE : Blocks.AIR).defaultBlockState());
    }

    private void record(BlockPos p, int block, int op) {
        int x=p.getX(), y=p.getY()-64, z=p.getZ();
        if (x<0 || x>31 || z<0 || z>31 || y< -16 || y>15)
            throw new IllegalArgumentException("Out of bounds "+p);
        rows.add(x | (z<<5) | ((y+16)<<10) | (op<<15));
        rows.add(block);
    }

    private void write(BlockPos pos,BlockState state) {
        int op=random;
        random=0;
        if (op==1 && !state.is(Blocks.COBBLESTONE)) throw new IllegalArgumentException("Unexpected stone roll");
        if (op==2 && !state.is(Blocks.SANDSTONE)) throw new IllegalArgumentException("Unexpected roof roll");
        if (stairIndex>=0) {
            if (stairIndex==6 || stairIndex==7) op=stairIndex+2;
            if (++stairIndex>=8) stairIndex=-1;
        }
        if (state.is(Blocks.CHEST)) op=3;
        if (state.is(Blocks.DISPENSER)) op=4;
        if (kind!=2 && pos.getY()==support && !live.containsKey(pos) && !state.isAir()) op=5;
        record(pos,Block.getId(state),op);
        live.put(pos.immutable(),state);
    }

    private RandomSource stream(int source) {
        return (RandomSource)Proxy.newProxyInstance(getClass().getClassLoader(), new Class<?>[]{RandomSource.class},
            (self,method,args)-> {
                if (method.getName().equals("nextBoolean") && kind==1 && source==2) {
                    stairIndex=0;
                    return true;
                }
                if (method.getName().equals("nextInt") && kind==1 && (int)args[0]==3) return 0;
                if (!method.getName().equals("nextFloat") || random!=0) throw new IllegalArgumentException(method.toString());
                random=source;
                return 0.01f;
            });
    }

    @SuppressWarnings("unchecked")
    private List<Integer> sample(int id,int turn) {
        kind=id;
        support=64-(id==1?5:1);
        rows.clear();
        live.clear();
        random=0;
        int width=new int[]{7,21,12}[id],depth=new int[]{9,21,15}[id],height=new int[]{7,15,10}[id];
        int dx=(turn&1)==0 ? width : depth,dz=(turn&1)==0 ? depth : width;
        var d=new Direction[]{Direction.NORTH,Direction.EAST,Direction.SOUTH,Direction.WEST}[turn];
        var t=new CompoundTag();
        t.putIntArray("BB",new int[]{0,64,0,dx-1,63+height,dz-1});
        t.putInt("O",d.get2DDataValue());
        t.putInt("GD",0);
        t.putInt("Width",width);
        t.putInt("Depth",depth);
        t.putInt("Height",height);
        t.putInt("HPos",64);
        // The worker owns mob creation and persistence.
        t.putBoolean("Witch",true);
        t.putBoolean("Cat",true);
        StructurePiece piece=switch(id) {
            case 0 -> new SwampHutPiece(t);
            case 1 -> new DesertPyramidPiece(t);
            default -> new JungleTemplePiece(t);
        };
        var roof=stream(2);
        var world=(WorldGenLevel)Proxy.newProxyInstance(getClass().getClassLoader(),new Class<?>[]{WorldGenLevel.class},
            (self,method,args)->switch(method.getName()) {
                case "getBlockState" -> read((BlockPos)args[0]);
                case "isEmptyBlock" -> read((BlockPos)args[0]).isAir();
                case "getFluidState" -> read((BlockPos)args[0]).getFluidState();
                case "isStateAtPosition" -> ((Predicate<BlockState>)args[1]).test(read((BlockPos)args[0]));
                case "setBlock" -> { write((BlockPos)args[0],(BlockState)args[1]); yield true; }
                case "getBlockEntity","scheduleTick" -> null;
                case "getRandom" -> roof;
                case "getHeight" -> 384;
                case "getMinY" -> -64;
                case "getSeed" -> 0L;
                case "getChunk" -> scratch;
                case "registryAccess" -> data;
                default -> {
                    if (method.isDefault()) yield InvocationHandler.invokeDefault(self,method,args);
                    throw new IllegalArgumentException(method.toString());
                }
            });
        piece.postProcess(world,null,null,stream(1),BoundingBox.infinite(),new ChunkPos(0,0),piece.getBoundingBox().getCenter());
        if (piece instanceof DesertPyramidPiece pyramid) {
            for (var p:pyramid.getPotentialSuspiciousSandWorldPositions()) record(p,0,6);
        }
        if (piece instanceof SwampHutPiece) {
            int x = switch(d) { case EAST -> 5; case WEST -> dx-6; default -> 2; };
            int z = switch(d) { case NORTH -> dz-6; case SOUTH -> 5; default -> 2; };
            record(new BlockPos(x,66,z),0,7);
        }
        if (random!=0 || rows.isEmpty()) throw new IllegalStateException("Unpaired material draw");
        return List.copyOf(rows);
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion()!=779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var src=new TempleStencils(MaterialTable.load());
        var list=new ArrayList<List<Integer>>();
        for (int id=0;id<3;id++) for (int turn=0;turn<4;turn++) list.add(src.sample(id,turn));
        Files.writeString(Path.of(args[0]),new Gson().toJson(Map.of("plans",list))+"\n",
                          java.nio.file.StandardOpenOption.CREATE_NEW);
    }
}
