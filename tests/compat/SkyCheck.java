import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;
import net.minecraft.SharedConstants;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LightChunk;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.lighting.LevelLightEngine;
import net.minecraft.world.level.material.FluidState;

/** Replay client section lifetimes with the supplied 26.4.1 light engine.
 * This only applies network layers. No terrain is regenerated or relit.
 */
public final class SkyCheck implements LightChunkGetter, BlockGetter {
    @Override public LightChunk getChunkForLighting(int x, int z) { return null; }
    @Override public BlockGetter getLevel() { return this; }
    @Override public int getMinY() { return -64; }
    @Override public int getHeight() { return 384; }
    @Override public BlockEntity getBlockEntity(BlockPos p) { throw new AssertionError(); }
    @Override public BlockState getBlockState(BlockPos p) { throw new AssertionError(); }
    @Override public FluidState getFluidState(BlockPos p) { throw new AssertionError(); }

    private final Map<ChunkPos, int[]> visible = new HashMap<>();
    private final LevelLightEngine engine = new LevelLightEngine(this, false, true);
    private int errors;

    private void frame(int kind, DataInputStream in) throws Exception {
        ChunkPos p = new ChunkPos(in.readInt(), in.readInt());
        if (kind == 9) {
            visible.get(p)[in.readUnsignedByte()] = in.readUnsignedShort() + getMinY();
            return;
        }
        int mask = 0;
        if (kind == 39) {
            visible.remove(p);
            engine.setLightEnabled(p, false);
            for (int y=-5; y<=20; y++)
                engine.queueSectionData(LightLayer.SKY, SectionPos.of(p, y), null);
        } else {
            if (kind == 47) {
                mask = in.readInt();
                int[] surface = new int[256];
                for (int i=0; i<surface.length; i++) surface[i] = in.readUnsignedShort() + getMinY();
                visible.put(p, surface);
            } else if (kind != 50) throw new AssertionError("Bad record " + kind);
            int data = in.readInt(), empty = in.readInt();
            if ((data & empty) != 0 || ((data | empty) >>> 26) != 0) throw new AssertionError();
            for (int i=0; i<26; i++) {
                if (((data | empty) & (1<<i)) == 0) continue;
                var layer = (data & (1<<i)) == 0 ? new DataLayer() : new DataLayer(in.readNBytes(2048));
                engine.queueSectionData(LightLayer.SKY, SectionPos.of(p, i-5), layer);
            }
            engine.setLightEnabled(p, true);
        }
        if (kind != 50)
            for (int i=0; i<24; i++)
                engine.updateSectionStatus(SectionPos.of(p, i-4), (mask & (1<<i)) == 0);
    }

    private void flush() {
        int remaining = 100;
        while (engine.hasLightWork()) {
            if (--remaining < 0) throw new AssertionError("Stuck light queue");
            engine.runLightUpdates();
        }
    }

    private void sample(String name) {
        if (visible.isEmpty()) throw new AssertionError("No loaded chunks at " + name);
        flush();
        var sky = engine.getLayerListener(LightLayer.SKY);
        int dark = 0, zero = 0, bad = 0;
        String first = "";
        for (var item : visible.entrySet()) {
            boolean ok = true;
            for (int i=0; i<256; i++) {
                var p = item.getKey().getBlockAt(i&15, item.getValue()[i], i>>4);
                int value = sky.getLightValue(p);
                if (value == 15) continue;
                if (dark++ == 0) first = " first=" + p.toShortString() + " sky=" + value;
                if (value == 0) zero++;
                ok = false;
            }
            if (!ok) bad++;
        }
        System.out.printf("%s columns=%d dark=%d black=%d badChunks=%d%s%n", name,
                visible.size()*256, dark, zero, bad, first);
        errors += dark;
    }

    private void replay(Path path, int burst) throws Exception {
        int pending = 0;
        boolean checkpoint = false;
        try (var in = new DataInputStream(new BufferedInputStream(Files.newInputStream(path)))) {
            while (true) {
                int kind = in.readUnsignedByte();
                if (kind == 0) break;
                if (kind == 1) {
                    StringBuilder label = new StringBuilder();
                    int c;
                    while ((c=in.readUnsignedByte()) != 10) {
                        if (label.length() > 80) throw new AssertionError();
                        label.append((char)c);
                    }
                    checkpoint = true;
                    sample(path.getFileName() + " burst=" + burst + " " + label);
                    pending = 0;
                } else {
                    checkpoint = false;
                    frame(kind, in);
                    if (++pending == burst) {
                        flush();
                        pending = 0;
                    }
                }
            }
            if (!checkpoint) throw new AssertionError("Missing final checkpoint");
            if (in.read() != -1) throw new AssertionError("Leftover stream");
        }
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        Bootstrap.bootStrap();
        boolean report = args.length > 0 && args[0].equals("--report");
        if (args.length <= (report ? 1 : 0)) throw new IllegalArgumentException("Expected .sky streams");
        int problems = 0;
        for (int i=report ? 1 : 0; i<args.length; i++) {
            for (int burst : new int[]{1, 16, 4096}) {
                var check = new SkyCheck();
                check.replay(Path.of(args[i]), burst);
                problems += check.errors;
            }
        }
        if (!report && problems != 0) throw new AssertionError("Dark surface cells " + problems);
    }
}
