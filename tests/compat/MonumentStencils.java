import com.google.gson.Gson;
import java.lang.reflect.Array;
import java.lang.reflect.InvocationHandler;
import java.lang.reflect.Proxy;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.function.Predicate;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.RegistryAccess;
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
import net.minecraft.world.level.levelgen.structure.structures.OceanMonumentPieces;

/** Probe the local 779 masonry palette on synthetic stone and water beds.
 * Extract the shell without its children. Derive independent wall, floor
 * and ceiling options from isolated rooms. No generated sites, world
 * seeds, actual room graphs or player worlds enter this table.
 */
public final class MonumentStencils {
    private static final String[] TYPES={"Entry","Core","DoubleXY","DoubleYZ","DoubleZ","DoubleX","DoubleY",
            "SimpleTop","Simple","Simple","Simple","Wing","Wing","Penthouse"};
    private static final String ROOT=OceanMonumentPieces.class.getName()+"$";
    private static final int WATER=-1, CAP=-2;
    private final Class<?> room;
    private final RegistryAccess data;
    private final ProtoChunk scratch;
    private final Map<BlockPos,BlockState> writes=new HashMap<>();
    private boolean wet, shell;
    private int design;

    private MonumentStencils(RegistryAccess data) throws Exception {
        this.data=data;
        room=Class.forName(ROOT+"RoomDefinition");
        scratch=new ProtoChunk(new ChunkPos(0,0),UpgradeData.EMPTY,LevelHeightAccessor.create(-64,384),
                                PalettedContainerFactory.create(data),null);
    }

    private static Object get(Object key,String name) throws Exception {
        var f=key.getClass().getDeclaredField(name);
        f.setAccessible(true);
        return f.get(key);
    }

    private Object node(int index) throws Exception {
        var ctor=room.getDeclaredConstructor(int.class);
        ctor.setAccessible(true);
        return ctor.newInstance(index);
    }

    private Object graph(boolean high,int axis,int options) throws Exception {
        Object[] cells=new Object[4];
        for(int i=0;i<4;i++) cells[i]=node((high?25:0)+(i/2)*25+(i%2)*(axis==2?5:1));
        var extra=node(75);
        for(int i=0;i<4;i++) {
            var links=get(cells[i],"connections");
            var open=(boolean[])get(cells[i],"hasOpening");
            var flags=options>>(6*i);
            for(int j=0;j<6;j++) {
                var other=j==1 && i<2 ? cells[i+2] : j==axis && (i&1)==0 ? cells[i+1] : extra;
                if(j==1 && (flags&2)!=0 && (i>=2 || (design!=2 && design!=3 && design!=6))) other=null;
                Array.set(links,j,other);
                open[j]=j!=1 && (flags&(1<<j))!=0;
            }
        }
        return cells[0];
    }

    private final RandomSource stream=(RandomSource)Proxy.newProxyInstance(getClass().getClassLoader(),
        new Class<?>[]{RandomSource.class},(self,method,args)->switch(method.getName()){
            case "nextBoolean" -> false;
            case "nextInt" -> {
                int bound=(int)args[0];
                if(bound!=3) throw new IllegalStateException("Unexpected room roll "+bound);
                yield design==7?0:design-8;
            }
            default -> throw new IllegalStateException(method.toString());
        });

    private StructurePiece create(boolean high,int bits) throws Exception {
        if(shell) {
            var shape=new OceanMonumentPieces.MonumentBuilding(RandomSource.create(0),0,0,Direction.SOUTH);
            ((List<?>)get(shape,"childPieces")).clear();
            return shape;
        }
        if(design==13) return new OceanMonumentPieces.OceanMonumentPenthouse(Direction.SOUTH,
                new BoundingBox(0,39,0,13,43,13));
        if(design>=11) return new OceanMonumentPieces.OceanMonumentWingRoom(Direction.SOUTH,
                new BoundingBox(0,39,0,22,46,20),design-11);
        var type=Class.forName(ROOT+"OceanMonument"+TYPES[design]+"Room");
        var root=graph(high,design==3 || design==4 ? 2 : 5,bits);
        var piece=(StructurePiece)(design<8
                ?type.getConstructor(Direction.class,room).newInstance(Direction.SOUTH,root)
                :type.getConstructor(Direction.class,room,RandomSource.class).newInstance(Direction.SOUTH,root,stream));
        var b=piece.getBoundingBox();
        piece.move(-b.minX(),39-b.minY(),-b.minZ());
        return piece;
    }

    private BlockState read(BlockPos p) {
        return writes.getOrDefault(p,(wet && (!shell || p.getY()>=39)?Blocks.WATER:Blocks.STONE).defaultBlockState());
    }

    private static final class ElderMarker extends RuntimeException {}

    @SuppressWarnings("unchecked")
    private WorldGenLevel world() {
        return (WorldGenLevel)Proxy.newProxyInstance(getClass().getClassLoader(),new Class<?>[]{WorldGenLevel.class},
            (self,method,args)->switch(method.getName()) {
                case "getBlockState" -> read((BlockPos)args[0]);
                case "isEmptyBlock" -> read((BlockPos)args[0]).isAir();
                case "getFluidState" -> read((BlockPos)args[0]).getFluidState();
                case "isStateAtPosition" -> ((Predicate<BlockState>)args[1]).test(read((BlockPos)args[0]));
                case "setBlock" -> { writes.put(((BlockPos)args[0]).immutable(),(BlockState)args[1]); yield true; }
                case "getBlockEntity","scheduleTick" -> null;
                case "getSeaLevel" -> 63;
                case "getHeight" -> 384;
                case "getMinY" -> -64;
                case "getSeed" -> 0L;
                case "getChunk" -> scratch;
                case "getLevel" -> throw new ElderMarker();
                case "registryAccess" -> data;
                default -> {
                    if(method.isDefault()) yield InvocationHandler.invokeDefault(self,method,args);
                    throw new IllegalArgumentException(method.toString());
                }
            });
    }

    private Map<Integer,Integer> sample(boolean high,int bits,boolean flooded) throws Exception {
        wet=flooded;
        writes.clear();
        StructurePiece piece=create(high,bits);
        boolean elder=false;
        try {
            piece.postProcess(world(),null,null,stream,BoundingBox.infinite(),new ChunkPos(0,0),BlockPos.ZERO);
        } catch (ElderMarker last) {
            // The last operation of a wing or penthouse is requesting a
            // server level to spawn its guardian. The worker owns this.
            elder=true;
        }
        if(elder!=(design>=11 && !shell)) throw new IllegalArgumentException("Unexpected resident");
        var result=new TreeMap<Integer,Integer>();
        for(var e:writes.entrySet()) {
            var p=e.getKey();
            int x=p.getX(),y=p.getY()-39,z=p.getZ();
            if(shell) {
                // Water written over previously placed masonry is a real
                // opening. It also removes ice originally in that cell.
                if(x<0 || x>=58 || z<0 || z>=58 || y<0 || y>=32) throw new IllegalArgumentException("shell "+p);
            } else if(x<0 || x>=32 || z<0 || z>=32 || y< -1 || y>=31) throw new IllegalArgumentException("room "+p);
            int state=Block.getId(e.getValue());
            if(state<=0 || state>65535) throw new IllegalArgumentException("state "+state);
            result.put(x|(z<<6)|((y+1)<<12),!shell && e.getValue().is(Blocks.WATER)?WATER:state);
        }
        return result;
    }

    private Map<Integer,Integer> materials(boolean high,int bits) throws Exception {
        var a=sample(high,bits,false);
        var b=sample(high,bits,true);
        for(var e:b.entrySet()) {
            int state=a.getOrDefault(e.getKey(),0);
            if(state==0 && e.getValue()==Block.getId(Blocks.PRISMARINE.defaultBlockState())) a.put(e.getKey(),CAP);
            // A water write observed on an already flooded bed means
            // masonry was placed and then cut away for this opening.
            else if(state==WATER && e.getValue()==WATER) a.put(e.getKey(),Block.getId(Blocks.WATER.defaultBlockState()));
            else if(state!=e.getValue()) throw new IllegalStateException("unresolved wet material "+design+" "+e);
        }
        return a;
    }

    private record Switch(int mask,int off,int on) {}

    private List<Integer> roomData(boolean high) throws Exception {
        var base=materials(high,0);
        var rules=new TreeMap<Integer,Switch>();
        base.forEach((k,v)->rules.put(k,new Switch(0,v,v)));
        for(int i=0;i<24 && design<11;i++) {
            var flipped=materials(high,1<<i);
            var coords=new TreeSet<Integer>(flipped.keySet());
            coords.addAll(base.keySet());
            for(int k:coords) {
                int a=base.getOrDefault(k,0), b=flipped.getOrDefault(k,0);
                if(a==b) continue;
                var prev=rules.put(k,new Switch(1<<i,a,b));
                if(prev!=null && prev.mask!=0) throw new IllegalStateException("coupled options "+design+" "+k);
            }
        }
        // Some corners disappear only when both joining walls are
        // open. Detect those conjunctions with one closed wall at a time.
        var all=materials(high,0xffffff);
        var options=new TreeSet<Integer>(all.keySet());
        options.addAll(base.keySet());
        var singleClosed=new HashMap<Integer,Map<Integer,Integer>>();
        for(int k:options) {
            int both=all.getOrDefault(k,0), initial=base.getOrDefault(k,0);
            var rule=rules.get(k);
            if(rule!=null && rule.on==both) continue;
            int mask=0;
            for(int bit=1;bit<1<<24;bit<<=1) {
                if(!singleClosed.containsKey(bit)) singleClosed.put(bit,materials(high,0xffffff^bit));
                if(singleClosed.get(bit).getOrDefault(k,0)!=both) mask|=bit;
            }
            if(Integer.bitCount(mask)!=2) throw new IllegalStateException("unknown joint "+design+" "+k);
            rules.put(k,new Switch(mask,initial,both));
        }
        for(int check:new int[]{0xffffff,0x06ef39,0x95ba62,0xa64ced,0x555555,0xaaaaaa,0xcccccc,0xf0f0f0}) {
            var test=new TreeMap<Integer,Integer>();
            rules.forEach((k,v)->{
                int c=(v.mask&check)==v.mask?v.on:v.off;
                if(c!=0) test.put(k,c);
            });
            if(!test.equals(materials(high,check))) throw new IllegalStateException("combined options "+design);
        }
        var row=new ArrayList<Integer>();
        rules.forEach((k,v)->{
            row.add(k);
            row.add(v.mask);
            row.add(v.off);
            row.add(v.on);
        });
        return row;
    }

    private void export(Path path) throws Exception {
        shell=true;
        var envelope=new ArrayList<Integer>();
        sample(false,0,true).forEach((k,v)->{envelope.add(k);envelope.add(v);});
        shell=false;
        var rooms=new ArrayList<List<Integer>>();
        for(design=0;design<TYPES.length;design++) {
            rooms.add(roomData(false));
            rooms.add(roomData(true));
        }
        Files.writeString(path,new Gson().toJson(Map.of("parts",List.of(envelope,rooms)))+"\n",
                          java.nio.file.StandardOpenOption.CREATE_NEW);
        System.out.println("Monument shell "+envelope.size()/2+" blocks, "+rooms.size()+" room patterns");
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if(SharedConstants.getProtocolVersion()!=779) throw new IllegalStateException("Version mismatch");
        Bootstrap.bootStrap();
        new MonumentStencils(MaterialTable.load()).export(Path.of(args[0]));
    }
}
