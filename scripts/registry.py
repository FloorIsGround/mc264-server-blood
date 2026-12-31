#!/usr/bin/env python3
"""Print Blood & Metal's protocol 779 identifier table from 26.4.1 JAR entry names."""

import argparse
import hashlib
import textwrap
import zipfile
from pathlib import Path

BUNDLE = "ca9ff6a1b27e603d4abb3660eb00884019675471f8cfe99a4f4659d2c79ffa96"
CORE = "806f583879ef42ce53b9f2bc27d4af5334168e1d1a6ce39112cfa5c9421aca5f"
# RegistryDataLoader.SYNCHRONIZED_REGISTRIES in protocol 779.
REGISTRIES = """
worldgen/biome chat_type trim_pattern trim_material wolf_variant wolf_sound_variant
pig_variant pig_sound_variant frog_variant cat_variant cat_sound_variant cow_variant
cow_sound_variant chicken_variant chicken_sound_variant zombie_nautilus_variant
painting_variant sulfur_cube_archetype dimension_type damage_type banner_pattern
enchantment jukebox_song instrument test_environment test_instance dialog world_clock
timeline decorated_pot_pattern block_transformer worldgen/block_state_provider
block_sound_set dispense_behavior
""".split()


def paths_in(jar):
    with jar.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        if digest not in (BUNDLE, CORE):
            raise SystemExit("Expected the 26.4.1 server bundle or its embedded server JAR")
        with zipfile.ZipFile(source) as archive:
            if digest == CORE:
                return archive.namelist()
            with archive.open("META-INF/versions/26.4.1/server-26.4.1.jar") as inner:
                with zipfile.ZipFile(inner) as core:
                    return core.namelist()


def render(jar):
    paths = paths_in(jar)
    lines = [
        "// Protocol 779 wire identifiers. Rebuild with scripts/registry.py.",
        "// Each entry's index in its own list is the ID used on the wire.",
        "priv fn registries(mut out: std.bytes.Bytes) {",
    ]
    for name in REGISTRIES:
        prefix = f"data/minecraft/{name}/"
        keys = sorted(p[len(prefix):-5] for p in paths if p.startswith(prefix) and p.endswith(".json"))
        if not keys or len(keys) != len(set(keys)):
            raise SystemExit(f"Invalid registry {name}")
        entries = " ".join(f'"{key}",' for key in keys)
        rows = textwrap.wrap(entries, width=92, break_on_hyphens=False, break_long_words=False)
        if name == 'worldgen/biome':
            lines[2:2] = [f'pub const BIOME_NAMES: [str; {len(keys)}] = [',
                          *('    ' + row for row in rows), ']', '']
            lines.append(f'    registry(mut out, "{name}", BIOME_NAMES)')
            continue
        lines.append(f'    registry(mut out, "{name}", [')
        for group in rows:
            lines.append("        " + group)
        lines.append("    ])")
    lines.append("}")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path)
    print(render(parser.parse_args().jar))
