#!/usr/bin/env python3
"""Compare the native offline block API against the original 26.4.1 registry."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / '.tools'
SERVER = ROOT / 'server'

# This probe is compiled with the same registry implementation as the server.
# Record numeric fields in big-endian order. Property names and values are ASCII.
PROBE = r'''
priv fn label(mut out: std.bytes.Bytes, s: str) {
    out.push_u16_be(s.len().to_u16())
    out.push_str(s)
}

pub fn main() fails { std.sys.IoError } {
    provide { std.sys.Host } {
        let out = std.bytes.Bytes.new()
        for i in 0..STATE_COUNT {
            let id = local_state(i.to_u32()) ?? 65535
            out.push_u16_be(id)
            out.push_u16_be(raw_state(id).to_u16())
            out.push_u16_be(state_block(id).to_u16())
            out.push_u16_be(state_item(id).to_u16())
            out.push_u16_be(state_traits(id))
            out.push_byte(state_fluid(id))
        }
        for i in 0..BLOCK_NAMES.len() {
            let id = default_state(i.to_u32()) ?? 65535
            out.push_u16_be(raw_state(id).to_u16())
            let name = state_name(id)
            label(mut out, name)
            out.push_u16_be(raw_state(named_state(name) ?? 65535).to_u16())
            let start = FIELD_OFFSETS[i].to_u64()
            out.push_byte(FIELD_COUNTS[i].to_u8())
            for j in start..start + FIELD_COUNTS[i].to_u64() {
                let (key, _, first, count) = STATE_FIELDS[j]
                label(mut out, key)
                label(mut out, state_property(id, key) ?? "")
                out.push_u16_be(count)
                for k in 0..count.to_u64() {
                    let value = FIELD_VALUES[first.to_u64() + k]
                    label(mut out, value)
                    let changed = with_property(id, key, value) ?? 65535
                    out.push_u16_be(raw_state(changed).to_u16())
                }
            }
        }
        for i in 0..ITEM_STATES.len() {
            let .Some(id) = item_state(i.to_u32()) else {
                out.push_u16_be(65535)
                continue
            }
            out.push_u16_be(raw_state(id).to_u16())
            if id == 0 { continue }
            for face in 0..6 {
                let placed = placement_state(id, face.to_u32(), 0.0, 0.0, 0.25, false)
                out.push_u16_be(raw_state(placed).to_u16())
            }
        }
        std.sys.Fs.write("records.bin", std.bytes.Bytes.into_vec(move out))?
    }
}
'''


def main():
    work = TOOLS / 'blocktest'
    work.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        path = Path(tmp)
        for name in ('package.blood', 'blocks.blood', 'blocks_data.blood', 'blocks_placement.blood'):
            shutil.copyfile(SERVER / name, path / name)
        (path / 'main.blood').write_text(PROBE)
        env = dict(os.environ, BLOOD_CPU='generic', BLOOD_JOBS='1',
                   XDG_CACHE_HOME=str(work / 'cache'), TMPDIR=tmp,
                   BLOOD_CC=str(ROOT / 'scripts' / 'clang'))
        subprocess.run(['nice', '-n', '19', ROOT / 'scripts/blood-toolchain', 'run', '--dev'],
                       cwd=path, env=env, check=True)
        generated = subprocess.check_output([ROOT / 'tests/compat/check.sh', '--blocks',
                                             path / 'records.bin'], cwd=ROOT)
        if generated != (SERVER / 'blocks_data.blood').read_bytes():
            raise SystemExit('Block metadata differs from the pinned registry. Regenerate with --blocks.')
        print('PASS generated registry metadata matches byte for byte')


if __name__ == '__main__':
    main()
