import com.google.gson.Gson;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.function.Predicate;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.RegistryAccess;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.PalettedContainerFactory;
import net.minecraft.world.level.chunk.ProtoChunk;
import net.minecraft.world.level.chunk.UpgradeData;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.block.EndPortalFrameBlock;
import net.minecraft.world.level.levelgen.structure.BoundingBox;
import net.minecraft.world.level.levelgen.structure.pieces.StructurePieceSerializationContext;

/**
 * Make the operator's private orientation and furnishing table. Probe isolated
 * pieces on an inert stone bed. Exclude the procedural shell. Keep placement
 * order and annotate random operations for the native stream at generation time.
 */
public final class StrongholdRooms {
    static final String[] KINDS = {"shs","shph","shlt","shrt","shrc","shssd","shsd","sh5c","shcc","shli","shpr","shfc"};
    static final int[] WIDTH = {5,9,5,5,11,5,5,10,5,14,11,5};
    static final int[] LENGTH = {7,11,5,5,11,8,5,11,7,15,16,3};
    static final int[] HEIGHT = {5,5,5,5,7,11,11,9,5,11,8,5};
    static final int[] VARIANTS = {4,1,1,1,5,1,1,16,1,2,1,2};
    static final Direction[] DIRS = {Direction.NORTH,Direction.EAST,Direction.SOUTH,Direction.WEST};
    static final String[] DOORS = {"OPENING","WOOD_DOOR","GRATES","IRON_DOOR"};
    private final RegistryAccess data;
    private final ProtoChunk scratch;
    private final StructurePieceSerializationContext context;
    private final Map<BlockPos, BlockState> changed = new java.util.HashMap<>();
    private final List<Integer> cells = new ArrayList<>();
    private int draws, remainingShell;

    StrongholdRooms(RegistryAccess data) {
        this.data = data;
        scratch = new ProtoChunk(new ChunkPos(0,0), UpgradeData.EMPTY, LevelHeightAccessor.create(-64,384),
                                 PalettedContainerFactory.create(data),null);
        context = new StructurePieceSerializationContext(data,null);
    }

    BlockState read(BlockPos pos) { return changed.getOrDefault(pos, Blocks.STONE.defaultBlockState()); }

    private void write(BlockPos p, BlockState s) {
        changed.put(p.immutable(),s);
        int role = 0;
        if (draws==1 && s.is(Blocks.CRACKED_STONE_BRICKS)) role=1;
        else if (draws==1 && s.is(Blocks.WALL_TORCH)) role=2;
        else if (draws==1 && s.is(Blocks.COBWEB)) role=3;
        else if (draws==0 && s.is(Blocks.CHEST)) role=4;
        else if (s.is(Blocks.END_PORTAL_FRAME) && (draws==0 || draws==12)) role=5;
        else if (draws==0 && s.is(Blocks.SPAWNER)) role=6;
        else if (draws!=0) throw new IllegalStateException("Unrecognized random operation "+draws+" "+s);
        draws=0;
        if (remainingShell>0) {
            if (role!=1 && !s.is(Blocks.CAVE_AIR)) throw new IllegalStateException("Unexpected shell "+s);
            remainingShell--;
            return;
        }
        int x=p.getX()+1, z=p.getZ()+1, y=p.getY()-63;
        int state=Block.getId(s);
        if (x<0 || x>=32 || z<0 || z>=32 || y<0 || y>=32 || state<0 || state>65535)
            throw new IllegalStateException("Invalid interior coordinate or state");
        int other=0;
        if (role==5) {
            other=Block.getId(s.setValue(EndPortalFrameBlock.HAS_EYE,true));
            if (other==state || other>=65536) throw new IllegalStateException("Invalid frame");
        }
        cells.add(x | z<<5 | y<<10 | role<<15);
        cells.add(state | other<<16);
    }

    @SuppressWarnings("unchecked")
    private List<Integer> capture(int kind,int flags,int dir,int door) {
        int h=kind==9 && flags==0?6:HEIGHT[kind];
        int length=kind==11?flags:LENGTH[kind];
        int dx=dir%2==0?WIDTH[kind]:length;
        int dz=dir%2==0?length:WIDTH[kind];
        var nbt=new CompoundTag();
        nbt.putIntArray("BB",new int[]{0,64,0,dx-1,63+h,dz-1});
        nbt.putInt("O",DIRS[dir].get2DDataValue());
        nbt.putInt("GD",4);
        nbt.putString("EntryDoor",DOORS[door]);
        nbt.putBoolean("Left",(flags&1)!=0);
        nbt.putBoolean("Right",(flags&2)!=0);
        nbt.putInt("Type",flags);
        nbt.putInt("Steps",flags);
        nbt.putBoolean("Tall",flags!=0);
        nbt.putBoolean("Source",false);
        nbt.putBoolean("Mob",false);
        nbt.putBoolean("Chest",false);
        for (int i=0;i<4;i++)
            nbt.putBoolean(new String[]{"leftLow","leftHigh","rightLow","rightHigh"}[i], (flags&(1<<i))!=0);
        var type = BuiltInRegistries.STRUCTURE_PIECE.getValue(Identifier.withDefaultNamespace(KINDS[kind]));
        var piece = type.load(context,nbt);
        var rng = (RandomSource)Proxy.newProxyInstance(getClass().getClassLoader(),
            new Class<?>[]{RandomSource.class},(self,method,args)-> {
                if (!method.getName().equals("nextFloat")) throw new IllegalArgumentException(method.toString());
                draws++;
                return 0.01f;
            });
        var level = (WorldGenLevel) Proxy.newProxyInstance(getClass().getClassLoader(),
            new Class<?>[]{WorldGenLevel.class},(self,method,args)->switch(method.getName()) {
                case "getBlockState" -> read((BlockPos)args[0]);
                case "getFluidState" -> read((BlockPos)args[0]).getFluidState();
                case "isEmptyBlock" -> read((BlockPos)args[0]).isAir();
                case "isStateAtPosition" -> ((Predicate<BlockState>)args[1]).test(read((BlockPos)args[0]));
                case "setBlock" -> { write((BlockPos)args[0],(BlockState)args[1]); yield true; }
                case "getBlockEntity","scheduleTick" -> null;
                case "getHeight" -> 384;
                case "getMinY" -> -64;
                case "getRandom" -> rng;
                case "getChunk" -> scratch;
                case "registryAccess" -> data;
                default -> {
                    if (method.isDefault()) yield InvocationHandler.invokeDefault(self,method,args);
                    throw new IllegalArgumentException(method.toString());
                }
            });
        cells.clear(); changed.clear(); draws=0;
        remainingShell = kind==11 ? 0 : dx*dz*h;
        piece.postProcess(level,null,null,rng,BoundingBox.infinite(),new ChunkPos(0,0),piece.getBoundingBox().getCenter());
        if (draws!=0 || remainingShell!=0) throw new IllegalStateException("Incomplete profile");
        return List.copyOf(cells);
    }

    static List<List<Integer>> slots(int n) {
        var out=new ArrayList<List<Integer>>();
        for (int i=0;i<n;i++) out.add(List.of());
        return out;
    }

    Map<String,List<List<Integer>>> build() {
        var bodies=slots(12*16*4);
        var doors=slots(12*4*4);
        for (int k=0;k<KINDS.length;k++) for (int d=0;d<4;d++) for (int j=0;j<VARIANTS[k];j++) {
            int f=k==11?j+2:j;
            var all=capture(k,f,d,0);
            var body=all.subList(k<10?18:0,all.size());
            bodies.set((k*16+f)*4+d,body);
            if (k>=10) continue;
            // Factor out the common door from every combination of side exits.
            for (int door=0;door<4;door++) {
                int id=(k*4+d)*4+door;
                var full=door==0?all:capture(k,f,d,door);
                int split=full.size()-body.size();
                if (split<0 || !full.subList(split,full.size()).equals(body))
                    throw new IllegalStateException("Nonseparable door "+KINDS[k]);
                var prefix=full.subList(0,split);
                if (j>0 && !prefix.equals(doors.get(id))) throw new IllegalStateException("Inconsistent door");
                doors.set(id,prefix);
            }
        }
        var result = new TreeMap<String,List<List<Integer>>>();
        result.put("doors",doors); result.put("rooms",bodies);
        return result;
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion()!=779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        var output=new StrongholdRooms(MaterialTable.load()).build();
        var path=Path.of(args[0]);
        Files.writeString(path,new Gson().toJson(output)+"\n",java.nio.file.StandardOpenOption.CREATE_NEW);
        System.out.println("Wrote "+Files.size(path)+" bytes");
    }
}
