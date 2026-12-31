#!/usr/bin/env python3
"""Read-only BCW1 or BCW2 to BCW3 comparison. Run before any new player edits."""
from pathlib import Path
import re
import struct
import sys
import zlib

CELLS = 98304
STATES = 37840  # Protocol 779


def bounded(path, limit):
    assert path.is_file() and not path.is_symlink(), path
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    assert len(data) <= limit, path
    return data


def inflate(data, limit):
    stream = zlib.decompressobj()
    decoded = stream.decompress(data, limit + 1)
    assert len(decoded) <= limit and stream.eof and not stream.unused_data
    return decoded


def read_legacy(world, materials):
    raw = bounded(Path(str(world) + '.legacy.bak'), 256 * 1024)
    if raw[:4] == b'BCW1':
        assert len(raw) == 12804
        return [(row >> bit) & 1 for row in raw[4:] for bit in range(8)]
    assert raw[:4] == b'BCW2'
    old = inflate(raw[4:], 102400 + 1026)
    count = int.from_bytes(old[:2], 'big')
    assert 0 < count <= 256
    items = struct.unpack_from(f'>{count}I', old, 2)
    assert len(set(items)) == count
    states = [materials[item] for item in items]
    data = old[2 + 4 * count:]
    assert len(data) == 102400 and max(data) < count
    return [states[index] for index in data]


def read_edits(folder, cx, cz):
    path = folder / f'c.{cx}.{cz}.bce'
    if not path.exists() and not path.is_symlink():
        return {}
    raw = bounded(path, 512 * 1024 + 22 + 128 * 6 + 65536)
    if raw[:4] == b'BCE3':
        assert zlib.crc32(raw[:-4]) == int.from_bytes(raw[-4:], 'big')
        tx, tz, size = struct.unpack_from('>iiI', raw, 4)
        assert (tx, tz) == (cx, cz) and size <= 512 * 1024
        total = 0
        offset = 16 + size
        entries, = struct.unpack_from('>H', raw, offset)
        offset += 2
        indices = set()
        assert 0 < entries <= 128
        for _ in range(entries):
            index, kind, length = struct.unpack_from('>3sBH', raw, offset)
            assert int.from_bytes(index, 'big') < CELLS and index not in indices
            assert kind in (1, 2) and 0 < length <= 8192
            offset += length + 6
            indices.add(index)
            total += length
        assert total <= 65536 and offset + 4 == len(raw)
        raw = raw[16:16 + size]
        if not raw:
            return {}
    assert len(raw) <= 512 * 1024
    assert raw[:4] in (b'BCE1', b'BCE2')
    wide = raw[:4] == b'BCE2'
    payload = inflate(raw[4:], 8 + 5 * CELLS if wide else 1034 + 4 * CELLS)
    assert struct.unpack_from('>ii', payload) == (cx, cz)
    if wide:
        records = ((int.from_bytes(index, 'big'), state)
                   for index, state in struct.iter_unpack('>3sH', payload[8:]))
    else:
        n, = struct.unpack_from('>H', payload, 8)
        assert 0 < n <= 256
        palette = struct.unpack_from(f'>{n}I', payload, 10)
        assert len(set(palette)) == n and max(palette) < STATES
        records = ((word >> 8, palette[word & 255])
                   for word, in struct.iter_unpack('>I', payload[10 + 4 * n:]))
    edits = {}
    for index, state in records:
        assert index < CELLS and index not in edits and state < STATES
        edits[index] = state
    assert edits
    return edits


def verify(world, materials):
    old = read_legacy(world, materials)
    raw = bounded(world, 19)
    assert len(raw) == 19 and raw[:6] == b'BCW3\0\1' and raw[14] == 1
    assert zlib.crc32(raw[:15]) == int.from_bytes(raw[15:], 'big')
    folder = Path(str(world) + '.d')
    assert folder.is_dir() and not folder.is_symlink()
    changes = 0
    for i in range(25):
        cx, cz = i % 5 - 2, i // 5 - 2
        edits = read_edits(folder, cx, cz)
        assert all(32768 <= index < 36864 for index in edits)
        for j in range(4096):
            value = edits.get(32768 + j, int(j < 256))
            assert value == old[i * 4096 + j], (cx, cz, j)
        changes += len(edits)
    print(f'PASS all {len(old)} workshop blocks and {changes} explicit edits preserved')


if __name__ == '__main__':
    if len(sys.argv) > 2:
        table = list(map(int, sys.argv[2].split(',')))
        lookup = dict(zip(table[::2], table[1::2]))
    else:
        source = Path(__file__).resolve().parents[1] / 'server/materials.blood'
        lookup = {int(a): int(b) for a, b in re.findall(r'\((\d+), \d+, (\d+)\)', source.read_text())}
    verify(Path(sys.argv[1]), lookup)
