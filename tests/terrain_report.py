"""Read protocol 779 sections to compare aggregate terrain output without saving maps."""
from collections import Counter
from io import BytesIO
from operator import eq
import struct

from protocol import read_var


def unpack(buf, count, bits):
    per = 64 // bits
    mask = (1 << bits) - 1
    data = buf.read(8 * ((count + per - 1) // per))
    assert len(data) == 8 * ((count + per - 1) // per)
    return [(word >> shift) & mask for word, in struct.iter_unpack('>Q', data)
            for shift in range(0, per * bits, bits)][:count]


def palette(buf, biome):
    bits, = buf.read(1)
    if bits == 0:
        return [read_var(buf.read)] * 4096
    # Direct (global registry) encoding omits the local ID table.
    if bits > 8:
        return unpack(buf, 4096, bits)
    entries = [read_var(buf.read) for _ in range(read_var(buf.read))]
    assert 1 <= len(entries) <= 1 << bits
    return [entries[i] for i in unpack(buf, 4096, bits)]


def column(data, names):
    buf = BytesIO(data[8:])
    heights = {}
    for _ in range(read_var(buf.read)):
        kind = read_var(buf.read)
        assert read_var(buf.read) == 37
        heights[kind] = unpack(buf, 256, 9)
    assert {1, 4, 5}.issubset(heights)
    sections = BytesIO(buf.read(read_var(buf.read)))
    states, biomes = [], []
    occupied = fluid = 0
    for _ in range(24):
        blocks, liquid = struct.unpack('>HH', sections.read(4))
        assert 0 <= liquid <= blocks <= 4096
        occupied += blocks
        fluid += liquid
        states.extend(palette(sections, False))
        biomes.extend(names[b] for b in palette(sections, True))
    assert not sections.read()
    surface = [h - 65 for h in heights[1]]
    assert all(-64 <= y <= 319 for y in surface)
    top = [(y + 64) * 256 + i for i, y in enumerate(surface)]
    return dict(surface=surface, heightmaps=sorted(heights),
                top=[states[i] for i in top], habitat=[biomes[i] for i in top],
                occupied=occupied, fluid=fluid, states=states, biomes=biomes)


def compare_terrain(official, native):
    keys = official['samples'].keys() & native['samples'].keys()
    assert keys
    counts = Counter()
    habitats = [set(), set()]
    heights = [[], []]
    maps = [set(), set()]
    for key in sorted(keys):
        a, b = [column(s['samples'][key], s['registries']['minecraft:worldgen/biome'])
                for s in (official, native)]
        for i, (name, col) in enumerate((('java', a), ('blood', b))):
            habitats[i].update(col['habitat'])
            heights[i].extend(col['surface'])
            maps[i].add(tuple(col['heightmaps']))
            counts[name + '_non_air'] += col['occupied']
            counts[name + '_fluid_cells'] += col['fluid']
        for prop in ('surface', 'top', 'habitat', 'states', 'biomes'):
            counts[prop + '_matches'] += sum(map(eq, a[prop], b[prop]))
        counts['absolute_height_difference'] += sum(abs(x - y) for x, y in zip(a['surface'], b['surface']))
        counts['exact_block_chunks'] += int(a['states'] == b['states'])
        counts['exact_biome_chunks'] += int(a['biomes'] == b['biomes'])
        counts['exact_payload_chunks'] += int(official['samples'][key] == native['samples'][key])
    columns = len(keys) * 256
    return dict(chunks=len(keys), columns=columns, cells=columns * 384,
                mean_absolute_height_difference=round(counts.pop('absolute_height_difference') / columns, 3),
                **counts, java_height_range=[min(heights[0]), max(heights[0])],
                blood_height_range=[min(heights[1]), max(heights[1])],
                java_surface_biomes=sorted(habitats[0]), blood_surface_biomes=sorted(habitats[1]),
                java_heightmap_types=sorted(maps[0]), blood_heightmap_types=sorted(maps[1]))
