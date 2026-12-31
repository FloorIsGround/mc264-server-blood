import net.minecraft.SharedConstants;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.server.Bootstrap;
import net.minecraft.world.effect.MobEffectInstance;

/** Read the private 779 registries without opening a world. */
public final class EffectCheck {
    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Protocol mismatch");
        Bootstrap.bootStrap();
        var effects = BuiltInRegistries.MOB_EFFECT;
        var potions = BuiltInRegistries.POTION;
        for (var effect : effects) {
            System.out.println("effect " + effects.getId(effect) + " " + effects.getKey(effect)
                    + " " + effect.getColor() + " " + effect.isInstantaneous());
        }
        for (var potion : potions) {
            var row = new StringBuilder("potion " + potions.getId(potion) + " " + potions.getKey(potion));
            for (MobEffectInstance value : potion.getEffects()) {
                row.append(" ").append(effects.getKey(value.getEffect().value()))
                   .append(" ").append(value.getDuration()).append(" ").append(value.getAmplifier());
            }
            System.out.println(row);
        }
    }
}
