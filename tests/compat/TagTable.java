import java.util.Comparator;
import java.util.HashSet;
import java.util.TreeMap;

import net.minecraft.SharedConstants;
import net.minecraft.core.Registry;
import net.minecraft.core.RegistrySynchronization;
import net.minecraft.resources.Identifier;
import net.minecraft.server.Bootstrap;
import net.minecraft.server.RegistryLayer;

/** Export key names and ordered registry IDs only. No packet serialization. */
public final class TagTable {
    private static String key(Identifier id) {
        if (!id.getNamespace().equals("minecraft")) throw new IllegalArgumentException(id.toString());
        return id.getPath();
    }

    private static <T> String rows(Registry<T> registry, boolean dynamic) {
        if (dynamic) {
            // Blood & Metal sends dynamic keys alphabetically. Refuse a release
            // whose native IDs disagree instead of emitting invalid references.
            var sorted = registry.keySet().stream().sorted(Comparator.comparing(Identifier::getPath)).toList();
            for (int i = 0; i < sorted.size(); i++) {
                if (registry.getIdOrThrow(registry.getValue(sorted.get(i))) != i) {
                    throw new IllegalStateException("Unexpected dynamic ID order in " + registry.key());
                }
            }
        }
        var tags = new TreeMap<String, String>();
        registry.getTags().forEach(tag -> {
            var name = key(tag.key().location());
            var row = new StringBuilder(name);
            var seen = new HashSet<Integer>();
            // Iterate in registry API order. Compact adjacent ascending IDs
            // into inclusive ranges without sorting individual memberships.
            for (int i = 0; i < tag.size(); i++) {
                int start = registry.getIdOrThrow(tag.get(i).value());
                int end = start;
                while (i + 1 < tag.size() && registry.getIdOrThrow(tag.get(i + 1).value()) == end + 1) {
                    end++;
                    i++;
                }
                for (int id = start; id <= end; id++) {
                    if (!seen.add(id)) throw new IllegalStateException("Duplicate member in " + name);
                }
                row.append(" ").append(start);
                if (end != start) row.append("-").append(end);
            }
            if (tags.put(name, row.toString()) != null) throw new IllegalStateException(name);
        });
        return String.join("\n        ", tags.values());
    }

    public static void main(String[] args) {
        SharedConstants.tryDetectVersion();
        if (SharedConstants.getProtocolVersion() != 779) throw new IllegalStateException("Expected protocol 779");
        Bootstrap.bootStrap();
        var all = MaterialTable.load();
        var base = RegistryLayer.createRegistryAccess().getLayer(RegistryLayer.STATIC);
        var groups = new TreeMap<String, String>();
        all.registries().forEach(entry -> {
            boolean dynamic = RegistrySynchronization.isNetworkable(entry.key());
            if (!dynamic && base.lookup(entry.key()).isEmpty()) return;
            String body = rows(entry.value(), dynamic);
            if (!body.isEmpty()) groups.put(key(entry.key().identifier()), body);
        });
        if (groups.size() != 16) throw new IllegalStateException("Unexpected tag registry count");
        var out = new StringBuilder("""
            // Protocol 779 tag IDs. Refresh with tests/compat/check.sh --tags.
            // Rows list a tag key followed by member IDs or inclusive ranges.
            priv fn registry_tags(mut b: std.bytes.Bytes) {
                b.push_byte(14)
            """);
        out.append("    put_var(mut b, ").append(groups.size()).append(")\n");
        groups.forEach((name, body) -> out.append("    tag_group(mut b, \"").append(name)
            .append("\", \"\"\"\n        ").append(body).append("\n        \"\"\")\n"));
        Bootstrap.realStdoutPrintln(out.append("}").toString());
    }
}
