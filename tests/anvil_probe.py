#!/usr/bin/env python3
"""Exercise read_anvil in isolation. Optional region arguments are read-only."""
import argparse
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import zlib

from anvil import ROOT, SERVER, TOOLS, column_crc, read_column

PROBE = r'''
pub fn main() fails { std.sys.IoError } {
    provide { std.sys.Host } {
        let args = std.os.args()
        let pos: u64 = 1
        while pos + 1 < args.len() {
            let x = (std.num.parse_i64(args[pos]) ?? 0).to_i32()
            let z = (std.num.parse_i64(args[pos + 1]) ?? 0).to_i32()
            pos += 2
            let result = try read_anvil(args[0], x, z)
            match result {
                .Err(_) => std.sys.Stdio.write_out("$x $z error\n")?
                .Ok(.None) => std.sys.Stdio.write_out("$x $z missing\n")?
                .Ok(.Some(column)) => {
                    let states = std.bytes.Bytes.with_capacity(196608)
                    for id in column.cells { states.push_u16_be(raw_state(id).to_u16()) }
                    std.sys.Stdio.write_out("$x $z ${std.hash.crc32(states)} ${std.hash.crc32(column.biomes)}\n")?
                }
            }
        }
    }
}
'''


def build(work):
    for name in ('package', 'anvil', 'anvil_nbt', 'blocks', 'blocks_data'):
        shutil.copyfile(SERVER / f'{name}.blood', work / f'{name}.blood')
    source = (SERVER / 'registry.blood').read_text()
    names = re.search(r'pub const BIOME_NAMES: .*?\n\]', source, re.S)[0]
    (work / 'main.blood').write_text(names + '\n' + PROBE)
    env = dict(os.environ, BLOOD_CPU='generic', BLOOD_JOBS='1', BLOOD_THREADS='1',
               XDG_CACHE_HOME=str(TOOLS / 'cache'), TMPDIR=str(work),
               BLOOD_CC=str(ROOT / 'scripts/clang'))
    subprocess.run(['nice', '-n', '18', ROOT / 'scripts/blood-toolchain', 'build', '--dev', '-o', 'probe'],
                   cwd=work, env=env, check=True)
    return work / 'probe'


def probe(exe, folder, pairs):
    args = [str(i) for pair in pairs for i in pair]
    output = subprocess.check_output(['nice', '-n', '18', exe, folder, *args], text=True)
    results = {}
    for row in output.splitlines():
        x, z, *values = row.split()
        results[int(x), int(z)] = tuple(map(int, values)) if len(values) == 2 else values[0]
    assert set(results) == set(map(tuple, pairs))
    return results


def string(text):
    raw = text.encode()
    return struct.pack('>H', len(raw)) + raw


def tag(kind, name, value):
    return bytes([kind]) + string(name) + value


def fixture(status='full', version=5141, x=-33, sections=24, bad_index=False):
    # The bottom section alternates stone and a horizontal log, as well as
    # plains and ocean. The remaining sections are uniform. Encode top first.
    def plane(name, palette, words=()):
        value = tag(9, 'palette', palette)
        if words:
            value += tag(12, 'data', struct.pack(f'>I{len(words)}Q', len(words), *words))
        return tag(10, name, value + b'\0')

    def single(name, value):
        return plane(name, b'\x08\x00\x00\x00\x01' + string('minecraft:' + value))

    stone = tag(8, '', string('minecraft:stone')) + b'\0'
    log = tag(8, 'id', string('minecraft:oak_log')) + tag(10, 'properties', tag(8, 'axis', string('x')) + b'\0') + b'\0'
    blocks = plane('block_states', b'\x0a\0\0\0\2' + stone + log,
                   [0x2020202020202020 if bad_index else 0x1010101010101010] * 256)
    biomes = plane('biomes', b'\x08\0\0\0\2' + string('minecraft:plains') + string('minecraft:ocean'),
                   [0xaaaaaaaaaaaaaaaa] * 64)
    body = struct.pack('>BI', 10, sections)
    uniform = single('block_states', 'air') + single('biomes', 'plains')
    for y in range(sections - 5, -5, -1):
        body += tag(1, 'Y', struct.pack('b', y)) + (uniform if y > -4 else blocks + biomes) + b'\0'
    root = tag(9, 'sections', body)
    for field, value in [('xPos', x), ('yPos', -4), ('zPos', 32), ('DataVersion', version)]:
        root += tag(3, field, struct.pack('>i', value))
    root += tag(8, 'status', string('minecraft:' + status))
    return tag(10, '', root + b'\0')


def synthetic(exe, work):
    pos = (-33, 32)
    file = work / 'r.-2.1.mca'

    def check(data, expected='error', *, codec=2, overlap=False):
        body = zlib.compress(data)
        header = bytearray(8192)
        struct.pack_into('>I', header, 31 * 4, 0x201)
        if overlap:
            struct.pack_into('>I', header, 0, 0x201)
        record = struct.pack('>IB', len(body) + 1, codec) + body
        assert len(record) <= 4096
        file.write_bytes(header + record.ljust(4096, b'\0'))
        actual = probe(exe, work, [pos])[pos]
        if expected == 'full':
            expected = column_crc(read_column(work, *pos))
        assert actual == expected, (actual, expected)

    valid = fixture()
    check(valid, 'full')
    check(fixture(status='terrain'), 'missing')
    check(fixture(status='broken'))
    check(fixture(version=5140))
    check(fixture(x=0))
    check(fixture(sections=23))
    check(fixture(bad_index=True))
    check(valid.replace(b'oak_log', b'unknown'))
    check(valid.replace(b'minecraft:ocean', b'minecraft:bogus'))
    check(valid.replace(b'axis', b'fail'))
    check(valid.replace(tag(1, 'Y', b'\x01'), tag(1, 'Y', b'\x02')))
    check(valid[:-1])
    check(valid + b'\0')
    check(valid, codec=130)
    check(valid, overlap=True)
    check(valid + bytes(2097152))
    print("PASS synthetic region, signed coordinates, mixed palettes and invalid records")


def allocated(folder):
    for file in sorted(folder.glob('r.*.*.mca')):
        if file.is_symlink() or not file.is_file():
            raise ValueError(f'Unsupported path {file}')
        _, rx, rz, _ = file.name.split('.')
        with file.open('rb') as region:
            slots = region.read(4096)
        assert len(slots) == 4096
        pairs = [(int(rx) * 32 + i % 32, int(rz) * 32 + i // 32)
                 for i, (loc,) in enumerate(struct.iter_unpack('>I', slots)) if loc]
        if pairs:
            yield pairs


def compare(exe, folder, batches, report):
    full = missing = 0
    for pairs in batches:
        for (cx, cz), actual in probe(exe, folder, pairs).items():
            column = read_column(folder, cx, cz)
            expected = column_crc(column) if column is not None else 'missing'
            assert actual == expected, (cx, cz, actual, expected)
            if column is not None:
                full += 1
            else:
                missing += 1
            if report:
                print(cx, cz, 'missing' if column is None else '%08x %08x' % actual)
    assert full + missing, 'No region records selected'
    print(f'PASS {full} complete and {missing} missing or unfinished chunks')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, nargs='?')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--all', action='store_true', help='compare every allocated region slot')
    mode.add_argument('--chunk', nargs=2, action='append', type=int, metavar=('X', 'Z'))
    args = parser.parse_args()
    if (args.all or args.chunk) and not args.folder:
        parser.error('Select the directory containing the region files.')
    if args.folder and (args.folder.is_symlink() or not args.folder.is_dir()):
        parser.error('Expected a real region directory.')
    with tempfile.TemporaryDirectory(dir=TOOLS, prefix='anvil-check-') as tmp:
        work = Path(tmp)
        exe = build(work)
        synthetic(exe, work)
        if args.folder:
            batches = allocated(args.folder) if args.all else [args.chunk or [(0, 0)]]
            compare(exe, args.folder, batches, not args.all)


if __name__ == '__main__':
    main()
