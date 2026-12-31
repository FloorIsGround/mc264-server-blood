"""Insert stage timestamps in a disposable copy of the native probe."""
from pathlib import Path
import sys

folder = Path(__file__).resolve().parents[1] / '.tools/probe'
if len(sys.argv) != 2 or Path(sys.argv[1]).resolve() != folder:
    raise SystemExit('Run scripts/build-probe --stages')
source = (folder / 'terrain.blood').read_text()
assert source.count('pub fn generate(') == 1
tail = source[source.index('pub fn generate('):]
assert tail.count('    Landscape { cells:') == 1
body = tail[:tail.index('    Landscape { cells:')].replace(
    'pub fn generate(', 'priv fn staged_generate(').replace(
    ') -> Landscape {', ''') -> (Landscape, u64, u64, u64, u64) {
    let start = std.perf.now_ns()''')
for number, fn in enumerate(('carve', 'deposits', 'decorate'), 1):
    call = f'    {fn}('
    assert body.count(call) == 1
    body = body.replace(call, f'    let s{number} = std.perf.now_ns()\n{call}')
body += '''    let end = std.perf.now_ns()
    let generated = Landscape { cells: move cells, biomes: move biomes }
    (move generated, s1 - start, s2 - s1, s3 - s2, end - s3)
}
'''
path = folder / 'main.blood'
text = path.read_text()
text = text.replace('    priv tid:', '''    priv stages: [u64; 4]
    priv tid:''')
text = text.replace('let g = generate(', 'let (g, a, b, c, d) = staged_generate(')
text = text.replace('Sample { tid:', 'Sample { stages: [a, b, c, d], tid:')
text = text.replace('        for s in samples {', '''        let times: [u64; 4] = [0; 4]
        for s in samples {
            for i in 0..4 { times[i] += s.stages[i] }''')
text = text.replace('${std.hash.crc32(ordered)}"', '${std.hash.crc32(ordered)},' + ','.join(
    '${times[' + str(k) + '] / n / 1000}' for k in range(4)) + '"')
path.write_text(text + '\n' + body)

# Route each section's elapsed time through the diagnostic copy of the
# light volume. The production structs and network payload are untouched.
lighting = folder / 'light.blood'
lighting.write_text(lighting.read_text().replace('priv struct LightVolume {', '''priv struct LightVolume {
    priv elapsed: [u64; 5] = [0; 5]'''))
chunk = folder / 'chunks.blood'
source = chunk.read_text()
marks = ['    let wide = widen(', '    let .Some(emit) = chunk_sections(',
         '    fields = light_fields(', '    let data = local_light(', '    write_light(mut out,',
         '    .Some(move data)']
for number, line in enumerate(marks):
    assert source.count(line) == 1, line
    source = source.replace(line, f'    let e{number} = std.perf.now_ns()\n{line}')
source = source.replace('    .Some(move data)', '''    data.elapsed = [e1-e0, e2-e1, e3-e2, e4-e3, e5-e4]
    .Some(move data)''')
chunk.write_text(source)
edges = folder / 'light_edges.blood'
source = edges.read_text().replace('pub struct LightFaces {', '''pub struct LightFaces {
    priv elapsed: [u64; 5] = [0; 5]''').replace('    faces = outgoing_light(data, fields)',
    '    faces = outgoing_light(data, fields)\n    faces.elapsed = data.elapsed')
edges.write_text(source)
text = path.read_text().replace('priv stages: [u64; 4]', 'priv stages: [u64; 9]').replace(
    'stages: [a, b, c, d]', 'stages: [a, b, c, d, ' + ', '.join(f'faces.elapsed[{i}]' for i in range(5)) + ']')
text = text.replace('let times: [u64; 4] = [0; 4]', 'let times: [u64; 9] = [0; 9]').replace(
    'in 0..4 { times[i]', 'in 0..9 { times[i]').replace(
    '${times[3] / n / 1000}"', ','.join('${times[' + str(k) + '] / n / 1000}' for k in range(3, 9)) + '"')
path.write_text(text)
