#!/usr/bin/env python3
"""Independent read-only Java 26.4.1 region checks and a native digest probe."""
from array import array
import ast
from functools import cache
from pathlib import Path
import re
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'server'
TOOLS = ROOT / '.tools'


class _Nbt:
    """Small reference decoder. Preserve NBT arrays as bytes, never as huge lists."""

    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, n):
        end = self.pos + n
        if n < 0 or end > len(self.data):
            raise ValueError("Truncated NBT value")
        start, self.pos = self.pos, end
        return self.data[start:end]

    def number(self, size):
        return int.from_bytes(self.take(size), 'big', signed=True)

    def text(self):
        # Only ASCII names are inspected. Skipped user text can contain
        # modified UTF-8 sequences that are not regular UTF-8.
        n = int.from_bytes(self.take(2), 'big')
        return self.take(n).decode(errors='replace')

    def value(self, kind, depth=0):
        if depth > 32:
            raise ValueError("Too much nesting")
        if 1 <= kind <= 4:
            return self.number(1 << (kind - 1))
        if kind in (5, 6):
            return self.take(4 if kind == 5 else 8)
        if kind == 8:
            return self.text()
        if kind in (7, 11, 12):
            return self.take(self.number(4) * {7: 1, 11: 4, 12: 8}[kind])
        if kind == 9:
            item, n = self.number(1), self.number(4)
            if not 0 <= n <= 65536 or not 0 <= item <= 12:
                raise ValueError("Invalid NBT list")
            return [self.value(item, depth + 1) for _ in range(n)]
        if kind == 10:
            result = {}
            while item := self.number(1):
                key = self.text()
                if key in result:
                    raise ValueError("Duplicate NBT field")
                result[key] = self.value(item, depth + 1)
            return result
        raise ValueError(f"Invalid tag {kind}")

    def root(self):
        if self.number(1) != 10 or self.text():
            raise ValueError("Expected unnamed compound")
        root = self.value(10)
        if self.pos != len(self.data):
            raise ValueError("Trailing NBT")
        return root


def _table(source, name):
    value = re.search(rf'const {name}: [^\n]+? = (\[.*?\n\])', source, re.S)
    return ast.literal_eval(value[1])


@cache
def _registries():
    # Derive raw defaults and property strides directly from the checked-in
    # numeric registry data. This path does not call Blood's state lookup.
    data = (SERVER / 'blocks_data.blood').read_text()
    names, masks, codes, first, defaults, offsets, counts, fields, values = (
        _table(data, key) for key in (
            'BLOCK_NAMES', 'STATE_EXCEPTIONS', 'WIRE_EXCEPTIONS', 'BLOCK_FIRST',
            'BLOCK_DEFAULTS', 'FIELD_OFFSETS', 'FIELD_COUNTS', 'STATE_FIELDS', 'FIELD_VALUES'))
    translated = dict(zip((i * 64 + j for i, mask in enumerate(masks)
                           for j in range(64) if mask & (1 << j)), codes, strict=True))
    blocks = {}
    for i, name in enumerate(names):
        props = {}
        for key, stride, start, n in fields[offsets[i]:offsets[i] + counts[i]]:
            props[key] = stride, values[start:start + n]
        blocks['minecraft:' + name] = first[i], translated.get(defaults[i], defaults[i]), props
    names = _table((SERVER / 'registry.blood').read_text(), 'BIOME_NAMES')
    return blocks, {'minecraft:' + name: i for i, name in enumerate(names)}


def _state(entry):
    values = {}
    if isinstance(entry, str):
        name = entry
    elif '' in entry:
        name = entry['']
    else:
        name, values = entry['id'], entry['properties']
    base, default, fields = _registries()[0][name]
    raw = default
    for key, value in values.items():
        step, choices = fields[key]
        old = (default - base) // step % len(choices)
        raw += step * (choices.index(value) - old)
    return raw


def _unpack(container, biome):
    ids = [_registries()[1][key] if biome else _state(key) for key in container['palette']]
    if len(ids) == 1:
        return ids * 4096
    bits = max(1 if biome else 4, (len(ids) - 1).bit_length())
    mask, per = (1 << bits) - 1, 64 // bits
    data = container['data']
    if len(data) != 8 * ((4096 + per - 1) // per):
        raise ValueError("Wrong palette storage length")
    shifts = range(0, per * bits, bits)
    result = [ids[(word >> shift) & mask] for word, in struct.iter_unpack('>Q', data)
              for shift in shifts]
    return result[:4096]


class _EntityNBT(_Nbt):
    def value(self, kind, depth=0):
        if kind in (5, 6):
            return struct.unpack('>f' if kind == 5 else '>d', self.take(4 if kind == 5 else 8))[0]
        return super().value(kind, depth)


def read_entities(folder, cx, cz):
    """Read an entity region independently of terrain, preserving all velocities."""
    def require(ok, message):
        if not ok:
            raise ValueError(message)

    file = Path(folder) / f'r.{cx//32}.{cz//32}.mca'
    if not file.exists():
        return []
    require(file.is_file() and not file.is_symlink(), 'Invalid entity region')
    with file.open('rb') as source:
        source.seek(4 * (cx % 32 + 32*(cz % 32)))
        location, = struct.unpack('>I', source.read(4))
        if not location:
            return []
        sector, count = divmod(location, 256)
        source.seek(4096*sector)
        length, kind = struct.unpack('>IB', source.read(5))
        require(sector >= 2 and 2 <= length <= count*4096-4 and kind == 2, 'Bad region bounds')
        stream = zlib.decompressobj()
        body = stream.decompress(source.read(length-1), 2097153)
        require(len(body) <= 2097152 and stream.eof and not stream.unused_data, 'Invalid entity data')
    record = _EntityNBT(body).root()
    require(record['DataVersion'] == 5141 and struct.unpack('>ii', record['Position']) == (cx, cz), 'Wrong entity root')
    return record.get('Entities', [])


def read_record(folder, cx, cz):
    """Read a bounded reference record, including partially generated structure starts."""
    folder = Path(folder)
    path = folder / f'r.{cx // 32}.{cz // 32}.mca'
    if not folder.is_dir() or folder.is_symlink() or path.is_symlink():
        raise ValueError("Invalid region path")
    if not path.exists():
        return None
    with path.open('rb') as region:
        region.seek(4 * (cx % 32 + 32 * (cz % 32)))
        loc, = struct.unpack('>I', region.read(4))
        if loc == 0:
            return None
        offset, sectors = divmod(loc, 256)
        region.seek(4096 * offset)
        n, codec = struct.unpack('>IB', region.read(5))
        if offset < 2 or not 2 <= n <= sectors * 4096 - 4 or codec != 2:
            raise ValueError("Invalid region record")
        stream = zlib.decompressobj()
        data = stream.decompress(region.read(n - 1), 2097153)
        if len(data) > 2097152 or not stream.eof or stream.unused_data:
            raise ValueError("Invalid stream")
    root = _Nbt(data).root()
    if root['DataVersion'] != 5141 or (root['xPos'], root['zPos']) != (cx, cz):
        raise ValueError("Unexpected version or coordinates")
    return root


def read_column(folder, cx, cz):
    """Return (array('H') of wire states, bytes of biome IDs), or None for an absent/unfinished column."""
    root = read_record(folder, cx, cz)
    if root is None:
        return None
    if root['yPos'] != -4:
        raise ValueError("Unexpected vertical offset")
    if root['status'] != 'minecraft:full':
        return None
    states, biomes = array('H'), bytearray()
    sections = sorted(root['sections'], key=lambda s: s['Y'])
    if [s['Y'] for s in sections] != list(range(-4, 20)):
        raise ValueError("Invalid overworld sections")
    for section in sections:
        states.extend(_unpack(section['block_states'], False))
        biomes.extend(_unpack(section['biomes'], True))
    return states, bytes(biomes)


def column_crc(column):
    """CRC-32 of big-endian u16 wire states and of u8 biome IDs."""
    states, biomes = column
    if sys.byteorder == 'little':
        states = states[:]
        states.byteswap()
    return zlib.crc32(states), zlib.crc32(biomes)
