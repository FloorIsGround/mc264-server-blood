import java.util.List;
import java.util.StringJoiner;
import net.minecraft.SharedConstants;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.Bootstrap;
import net.minecraft.tags.EnchantmentTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.EnchantmentHelper;
import net.minecraft.world.item.enchantment.EnchantmentInstance;

/** Query the operator's 26.4.1 item and enchantment registries with fixed player seeds. */
public final class EnchantCheck {
    private static final int[] SEEDS = {0, 1, -1, 42, 5041, -1234567, Integer.MAX_VALUE, Integer.MIN_VALUE};
    private static final int[] SHELVES = {0, 1, 5, 10, 14, 15, 24};

    private static String selected(Registry<Enchantment> registry, List<EnchantmentInstance> picks) {
        var result = new StringJoiner(",");
        for (var choice : picks) {
            result.add(registry.getKey(choice.enchantment().value()) + ":" + choice.level());
        }
        return result.setEmptyValue("-").toString();
    }

    private static void table(Registry<Enchantment> registry, ItemStack stack, int shelves, int seed) {
        var options = registry.getOrThrow(EnchantmentTags.IN_ENCHANTING_TABLE);
        var costs = new StringJoiner(",");
        var clues = new StringJoiner(",");
        var lists = new StringJoiner("|");
        var random = RandomSource.create(seed);
        for (int tier = 0; tier < 3; tier++) {
            int required = stack.isEnchantable()
                ? EnchantmentHelper.getEnchantmentCost(random, tier, shelves, stack) : 0;
            if (required <= tier) required = 0;
            costs.add(Integer.toString(required));
            if (required == 0) {
                clues.add("-1:-1");
                lists.add("-");
                continue;
            }
            // The player seed wraps at 32 bits. Each button has a separate
            // selection stream, including book removal and the visible clue.
            var roll = RandomSource.create(seed + tier);
            var selected = EnchantmentHelper.selectEnchantment(roll, stack, required, options.stream());
            if (stack.is(Items.BOOK) && selected.size() > 1) {
                selected.remove(roll.nextInt(selected.size()));
            }
            lists.add(selected(registry, selected));
            if (selected.isEmpty()) {
                clues.add("-1:-1");
            } else {
                var clue = selected.get(roll.nextInt(selected.size()));
                clues.add(registry.getId(clue.enchantment().value()) + ":" + clue.level());
            }
        }
        System.out.println("table " + BuiltInRegistries.ITEM.getKey(stack.getItem()) + " " + seed + " "
                + shelves + " shelves=" + shelves + " costs=" + costs + " clues=" + clues + " lists=" + lists);
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Protocol mismatch");
        Bootstrap.bootStrap();
        var registries = MaterialTable.load();
        var enchantments = registries.lookupOrThrow(Registries.ENCHANTMENT);
        var table = enchantments.getOrThrow(EnchantmentTags.IN_ENCHANTING_TABLE);
        for (var a : enchantments) {
            for (var b : enchantments) {
                var canCombine = Enchantment.areCompatible(enchantments.wrapAsHolder(a), enchantments.wrapAsHolder(b));
                System.out.println("compatible " + enchantments.getKey(a) + " " + enchantments.getKey(b) + " " + canCombine);
            }
        }
        for (var item : BuiltInRegistries.ITEM) {
            var name = BuiltInRegistries.ITEM.getKey(item);
            var stack = new ItemStack(item);
            for (var e : enchantments) {
                System.out.println("applicable " + name + " " + enchantments.getKey(e) + " "
                        + (e.isSupportedItem(stack) ? 1 : 0) + " " + (e.isPrimaryItem(stack) ? 1 : 0));
            }
            if (!stack.isEnchantable()) {
                table(enchantments, stack, 15, 42);
                continue;
            }
            for (int cost = 1; cost <= 50; cost++) {
                var picks = EnchantmentHelper.getAvailableEnchantmentResults(cost, stack, table.stream());
                System.out.println("available " + name + " " + cost + " " + selected(enchantments, picks));
            }
            for (int shelves : SHELVES) {
                for (int seed : SEEDS) table(enchantments, stack, shelves, seed);
            }
        }
    }
}
