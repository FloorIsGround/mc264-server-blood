import com.google.gson.JsonParser;
import com.mojang.serialization.JsonOps;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import net.minecraft.SharedConstants;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.repository.ServerPacksSource;
import net.minecraft.server.packs.resources.FallbackResourceManager;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.alchemy.PotionContents;
import net.minecraft.world.item.crafting.BrewingInput;
import net.minecraft.world.item.crafting.BrewingRecipe;
import net.minecraft.world.level.block.entity.BrewingStandBlockEntity;

/** Decode the bundled data with the Java recipe codec and query its match and assembly methods. */
public final class BrewCheck {
    private static String name(ItemStack s) {
        return BuiltInRegistries.ITEM.getKey(s.getItem()).toString();
    }

    private static String contents(ItemStack s) {
        var potion = s.get(DataComponents.POTION_CONTENTS).potion().orElseThrow();
        return BuiltInRegistries.POTION.getKey(potion.value()).toString();
    }

    public static void main(String[] args) throws Exception {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Protocol mismatch");
        Bootstrap.bootStrap();
        var lookup = MaterialTable.load().createSerializationContext(JsonOps.INSTANCE);
        var resources = new FallbackResourceManager(PackType.SERVER_DATA, "minecraft");
        resources.push(ServerPacksSource.createVanillaPackSource().fullResources());
        var recipes = new ArrayList<BrewingRecipe>();
        for (var res : resources.listResources("recipe/brewing", key -> key.getPath().endsWith(".json")).values()) {
            try (var input = res.openAsReader()) {
                var raw = JsonParser.parseReader(input);
                recipes.add(BrewingRecipe.MAP_CODEC.codec().parse(lookup, raw).getOrThrow());
            }
        }
        if (recipes.size() != 292) throw new AssertionError("Unexpected recipe count " + recipes.size());
        var used = new HashSet<BrewingRecipe>();
        int duration = 20 * BrewingStandBlockEntity.BREWING_TIME_SECONDS;
        for (var item : BuiltInRegistries.ITEM) {
            var reagent = new ItemStack(item);
            boolean accepted = recipes.stream().anyMatch(r -> r.getReagent().test(reagent));
            System.out.println("ingredient " + name(reagent) + " " + (accepted ? 1 : 0));
            if (!accepted) continue;
            var remainder = item.getCraftingRemainder();
            for (var vessel : List.of(Items.POTION, Items.SPLASH_POTION, Items.LINGERING_POTION)) {
                for (var effect : BuiltInRegistries.POTION) {
                    var bottle = PotionContents.createItemStack(vessel, BuiltInRegistries.POTION.wrapAsHolder(effect));
                    var input = new BrewingInput(bottle, reagent);
                    var matches = recipes.stream().filter(rule -> rule.matches(input)).toList();
                    if (matches.size() > 1) throw new AssertionError("Overlapping recipes");
                    used.addAll(matches);
                    var result = matches.isEmpty() ? bottle : matches.getFirst().assemble(input);
                    String leftover = matches.isEmpty() ? name(reagent)
                            : remainder == null ? "-" : name(remainder.create());
                    System.out.println("mix " + name(bottle) + " " + contents(bottle) + " " + name(reagent)
                            + " " + name(result) + " " + contents(result) + " " + leftover
                            + " " + (matches.isEmpty() ? 0 : duration));
                }
            }
        }
        if (used.size() != recipes.size()) throw new AssertionError("Uncovered recipes " + (recipes.size()-used.size()));
    }
}
