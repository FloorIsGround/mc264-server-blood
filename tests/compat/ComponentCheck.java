import com.google.gson.JsonElement;
import com.google.gson.JsonParser;
import com.mojang.serialization.DynamicOps;
import com.mojang.serialization.JsonOps;
import io.netty.buffer.Unpooled;
import java.io.BufferedOutputStream;
import java.io.DataOutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.BitSet;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.TreeSet;
import net.minecraft.SharedConstants;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.component.TypedDataComponent;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.Bootstrap;
import net.minecraft.util.Unit;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.world.entity.decoration.painting.PaintingVariant;
import net.minecraft.world.item.JukeboxPlayable;
import net.minecraft.world.item.JukeboxSong;
import net.minecraft.world.item.component.MapPostProcessing;
import net.minecraft.world.item.equipment.trim.ArmorTrim;
import net.minecraft.world.item.equipment.trim.TrimMaterial;
import net.minecraft.world.item.equipment.trim.TrimPattern;

/** Local compatibility evidence only. Emit one bounded record per Java item default. */
public final class ComponentCheck {
    private static final BitSet seen = new BitSet();
    private static int count;
    private final RegistryFriendlyByteBuf buf;
    private final DynamicOps<JsonElement> ops;

    private ComponentCheck() {
        var registries = MaterialTable.load();
        ops = registries.createSerializationContext(JsonOps.INSTANCE);
        buf = new RegistryFriendlyByteBuf(Unpooled.buffer(), registries);
    }

    private <T> void sample(DataOutputStream out, int item, DataComponentType<T> type, T value) throws Exception {
        int key = BuiltInRegistries.DATA_COMPONENT_TYPE.getId(type);
        if (key < 0 || key >= 123) throw new AssertionError(key);
        buf.clear();
        type.streamCodec().encode(buf, value);
        int size = buf.readableBytes();
        if (size > 1048576) throw new AssertionError(size);
        byte[] raw = new byte[size];
        buf.readBytes(raw);
        if (item == -1) System.out.println("Synthetic component " + key + " " + HexFormat.of().formatHex(raw));
        out.writeInt(item);
        out.writeInt(key);
        out.writeInt(size);
        out.write(raw);
        seen.set(key);
        count++;
    }

    private <T> void typed(DataOutputStream out, int item, TypedDataComponent<T> pair) throws Exception {
        sample(out, item, pair.type(), pair.value());
    }

    private <T> void example(DataOutputStream out, int id, DataComponentType<T> type, String json) throws Exception {
        if (BuiltInRegistries.DATA_COMPONENT_TYPE.getId(type) != id) throw new AssertionError();
        var value = type.codec().parse(ops, JsonParser.parseString(json)).getOrThrow();
        sample(out, -1, type, value);
    }

    // Synthetic values cover the types absent from ordinary item defaults.
    private record Probe(int id, String input) {}

    private void predicates(DataOutputStream out) throws Exception {
        // Each concrete matcher has its own sample, followed by an exact
        // match, a presence check, a nested match and direct holders.
        var types = BuiltInRegistries.DATA_COMPONENT_TYPE;
        var cases = List.of(
            new Probe(15,"{\"predicates\":{\"minecraft:damage\":{\"durability\":{\"min\":2},\"damage\":4}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:enchantments\":[{\"enchantments\":\"minecraft:efficiency\",\"levels\":{\"min\":2}}]}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:stored_enchantments\":[{\"enchantments\":\"minecraft:efficiency\",\"levels\":{\"min\":1}}]}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:potion_contents\":{\"potions\":\"minecraft:water\"}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:custom_data\":\"{test:1b}\"}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:container\":{\"items\":{\"size\":1}}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:bundle_contents\":{\"items\":{\"size\":{\"min\":2}}}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:firework_explosion\":{\"shape\":\"star\",\"has_trail\":true}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:fireworks\":{\"flight_duration\":2}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:writable_book_content\":{\"pages\":{\"size\":1}}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:written_book_content\":{\"author\":\"Test\",\"generation\":0}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:attribute_modifiers\":{\"modifiers\":{\"size\":{\"min\":1}}}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:trim\":{\"pattern\":\"minecraft:coast\"}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:jukebox_playable\":{\"song\":\"minecraft:cat\"}}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:villager/variant\":\"minecraft:taiga\"}}"),
            new Probe(14,"{\"components\":{\"minecraft:custom_name\":{\"text\":\"Sample\"},\"minecraft:damage\":7}}"),
            new Probe(15,"{\"predicates\":{\"minecraft:glider\":{}}}"),
            new Probe(14,"{\"blocks\":\"#minecraft:planks\",\"components\":{\"minecraft:can_break\":{\"blocks\":\"minecraft:stone\"}}}"),
            new Probe(64,"{\"sound_event\":{\"sound_id\":\"test:bell\",\"range\":18},\"use_duration\":2.5,\"range\":20,\"durability_damage\":3,\"description\":\"Test signal\"}"),
            new Probe(65,"{\"palette_id\":\"test:copper\",\"description\":\"Sample\"}")
        );
        int failures = 0;
        for (var row : cases) {
            var type = types.byIdOrThrow(row.id());
            try {
                example(out, row.id(), type, row.input());
            } catch (RuntimeException ex) {
                System.err.println("Predicate sample " + row + " " + ex);
                failures++;
            }
        }
        if (failures != 0) throw new AssertionError(failures + " samples rejected");
        // The saved painting codec accepts registry keys. Its network
        // holder can also carry a direct value, which needs no resource file.
        var id = Identifier.parse("test:panel");
        var text = Component.literal("Test");
        var panel = new PaintingVariant(2, 2, id, Optional.of(text), Optional.empty());
        sample(out, -1, DataComponents.PAINTING_VARIANT, Holder.direct(panel));
        var material = Holder.direct(new TrimMaterial(id, text));
        var pattern = Holder.direct(new TrimPattern(id, text, true));
        sample(out, -1, DataComponents.TRIM, new ArmorTrim(material, pattern));
        var sound = Holder.direct(SoundEvent.createFixedRangeEvent(Identifier.parse("test:bell"), 12));
        var event = new JukeboxSong(sound, text, 2.5f, 3);
        sample(out, -1, DataComponents.JUKEBOX_PLAYABLE, new JukeboxPlayable(Holder.direct(event)));
    }

    private void examples(DataOutputStream out) throws Exception {
        sample(out, -1, DataComponents.UNBREAKABLE, Unit.INSTANCE);
        sample(out, -1, DataComponents.CREATIVE_SLOT_LOCK, Unit.INSTANCE);
        sample(out, -1, DataComponents.INTANGIBLE_PROJECTILE, Unit.INSTANCE);
        sample(out, -1, DataComponents.WAXED, Unit.INSTANCE);
        sample(out, -1, DataComponents.MAP_POST_PROCESSING, MapPostProcessing.SCALE);
        sample(out, -1, DataComponents.ADDITIONAL_TRADE_COST, 3);
        var values = Map.<Integer, String>ofEntries(
            Map.entry(0, "{\"sample\":2}"),
            Map.entry(6, "{\"text\":\"Sample\"}"),
            Map.entry(14, "[{\"blocks\":\"minecraft:stone\"}]"),
            Map.entry(15, "[{\"blocks\":\"#minecraft:planks\"}]"),
            Map.entry(17, "{\"floats\":[0.5,1.25],\"flags\":[true,false],\"strings\":[\"sample\"],\"colors\":[1193046]}"),
            Map.entry(35, "\"test:small\""),
            Map.entry(48, "26367"),
            Map.entry(49, "12"),
            Map.entry(58, "{\"title\":\"Test\",\"author\":\"Test\",\"pages\":[{\"text\":\"Page\"}]}"),
            Map.entry(59, "{\"pattern\":\"minecraft:coast\",\"material\":\"minecraft:copper\"}"),
            Map.entry(63, "{\"id\":\"minecraft:barrel\",\"sample\":3}"),
            Map.entry(70, "{\"target\":{\"dimension\":\"minecraft:overworld\",\"pos\":[1,70,-1]},\"tracked\":false}"),
            Map.entry(71, "{\"shape\":\"star\",\"colors\":[1,2],\"fade_colors\":[7],\"has_trail\":true}"),
            Map.entry(73, "{\"name\":\"LocalFixture\"}"),
            Map.entry(74, "\"test:quiet\""),
            Map.entry(76, "\"blue\""),
            Map.entry(81, "{\"id\":\"minecraft:stone\",\"count\":1}"),
            Map.entry(82, "{\"items\":\"minecraft:tripwire_hook\"}"),
            Map.entry(83, "{\"loot_table\":\"test:box\",\"seed\":123}"),
            Map.entry(89, "\"minecraft:taiga\""),
            Map.entry(90, "\"minecraft:black\""),
            Map.entry(91, "\"minecraft:big\""),
            Map.entry(92, "\"cyan\""),
            Map.entry(93, "\"snow\""),
            Map.entry(94, "\"small\""),
            Map.entry(95, "\"blue\""),
            Map.entry(96, "\"glitter\""),
            Map.entry(97, "\"red\""),
            Map.entry(98, "\"lime\""),
            Map.entry(99, "\"brown\""),
            Map.entry(100, "\"gold\""),
            Map.entry(101, "\"minecraft:temperate\""),
            Map.entry(102, "\"minecraft:classic\""),
            Map.entry(103, "\"minecraft:temperate\""),
            Map.entry(104, "\"minecraft:moody\""),
            Map.entry(106, "\"minecraft:picky\""),
            Map.entry(107, "\"minecraft:warm\""),
            Map.entry(108, "\"minecraft:temperate\""),
            Map.entry(109, "\"chestnut\""),
            Map.entry(110, "\"minecraft:aztec\""),
            Map.entry(111, "\"gray\""),
            Map.entry(112, "\"cyan\""),
            Map.entry(113, "\"minecraft:black\""),
            Map.entry(114, "\"minecraft:royal\""),
            Map.entry(115, "\"gray\""),
            Map.entry(116, "\"pink\""),
            Map.entry(117, "\"green\"")
        );
        var types = BuiltInRegistries.DATA_COMPONENT_TYPE;
        for (int id : new TreeSet<>(values.keySet())) {
            var type = types.byIdOrThrow(id);
            try {
                example(out, id, type, values.get(id));
            } catch (RuntimeException ex) {
                System.err.println("Missing " + id + " " + types.getKey(type) + " " + ex);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779 || args.length != 1) throw new AssertionError();
        Bootstrap.bootStrap();
        var probe = new ComponentCheck();
        try (var out = new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(
                Path.of(args[0]), StandardOpenOption.CREATE_NEW)))) {
            var items = BuiltInRegistries.ITEM;
            if (items.size() != 1686) throw new AssertionError(items.size());
            out.writeInt(779);
            for (var item : items) {
                int id = items.getId(item);
                for (var component : item.components()) probe.typed(out, id, component);
            }
            var first = ResourceKey.create(Registries.RECIPE, Identifier.parse("diamond_axe"));
            var second = ResourceKey.create(Registries.RECIPE, Identifier.parse("diamond_sword"));
            probe.sample(out, -1, DataComponents.RECIPES, List.of(first, second));
            probe.examples(out);
            probe.predicates(out);
            System.out.println("Items " + items.size() + " records " + count + " kinds " + seen.cardinality());
            if (seen.cardinality() != 123) throw new AssertionError("Missing component types");
        } finally {
            probe.buf.release();
        }
    }
}
