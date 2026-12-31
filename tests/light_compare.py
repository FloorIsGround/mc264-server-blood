"""Compare actual edit acknowledgements and 779 light samples across a four-chunk corner."""
from io import BytesIO
import struct

from protocol import block, read_var, signed, unvar, var

LAMP = (-1, 65, -1)
CORNERS = {(-1, -1), (-1, 0), (0, -1), (0, 0)}
LAYER = 1 + (65 + 64) // 16


def read_layer(data):
    """Read both light channels for the section containing the test fixture."""
    x, rest = signed(data)
    z, rest = signed(rest)
    return (x, z), read_channels(BytesIO(rest))


def read_channels(src):
    masks = [int.from_bytes(src.read(read_var(src.read)), 'little') for _ in range(4)]
    channels = {}
    for n, name in enumerate(('sky', 'block')):
        mask = masks[n]
        empty = masks[n + 2]
        assert not mask & empty and mask.bit_count() == read_var(src.read)
        if (empty >> LAYER) & 1:
            channels[name] = bytes(2048)
        for layer in range(mask.bit_length()):
            if (mask >> layer) & 1:
                assert read_var(src.read) == 2048
                payload = src.read(2048)
                assert len(payload) == 2048
                if layer == LAYER:
                    channels[name] = payload
    assert not src.read()
    return channels


def skip_tag(src, tag, depth=0):
    assert depth < 64
    sizes = (0, 1, 2, 4, 8, 4, 8)
    if tag < len(sizes):
        src.read(sizes[tag])
    elif tag in (7, 11, 12):
        n, = struct.unpack('>I', src.read(4))
        src.read(n * {7: 1, 11: 4, 12: 8}[tag])
    elif tag == 8:
        src.read(struct.unpack('>H', src.read(2))[0])
    elif tag == 9:
        kind, count = struct.unpack('>BI', src.read(5))
        assert count <= 2097152
        for _ in range(count):
            skip_tag(src, kind, depth + 1)
    elif tag == 10:
        while True:
            kind, = src.read(1)
            if not kind:
                break
            skip_tag(src, 8, depth + 1)
            skip_tag(src, kind, depth + 1)
    else:
        raise ValueError(tag)


def chunk_light(body):
    src = BytesIO(body[8:])
    for _ in range(read_var(src.read)):
        read_var(src.read)
        src.read(8 * read_var(src.read))
    src.read(read_var(src.read))
    for _ in range(read_var(src.read)):
        src.read(3)
        read_var(src.read)
        skip_tag(src, src.read(1)[0])
    return read_channels(src)


def sample(light, x, y, z):
    data = light[x // 16, z // 16]
    i = (y & 15) * 256 + (z & 15) * 16 + (x & 15)
    return (data[i // 2] >> (4 * (i % 2))) & 15


def edit_light(c, teleport, console):
    # Blood's original, flat spawn clearing is 11 by 11. Prepare the same
    # bounded, empty test space in the disposable reference after sampling.
    if console:
        console('fill -5 65 -5 5 96 5 air')
        console('fill -5 64 -5 5 64 5 grass_block')
    teleport(1, -1, 65)
    c.send(57, struct.pack('>h', 36) + var(1) + var(457) + bytes(2))  # glowstone
    c.send(54, struct.pack('>h', 0))
    c.send(13)
    c.phase('prepare edit', (0, -1))
    outcome = []
    for action, seq in [('place', 61), ('remove', 62)]:
        c.record = []
        if action == 'place':
            c.send(66, b'\0' + block(-1, 64, -1) + b'\1' +
                   struct.pack('>fffBB', .5, 1., .5, 0, 0) + var(seq))
        else:
            c.send(41, b'\0' + block(*LAMP) + b'\1' + var(seq))
        c.send(13)
        c.phase(action + ' lamp', (0, -1))
        # The client also computes local light on block updates. Force
        # fresh full chunk packets so both servers supply authoritative
        # section light, then merge any later boundary corrections.
        actions = c.record
        c.record = None
        teleport(-113, -97)
        c.record = []
        teleport(1, -1, 65)
        current = {pos: chunk_light(c.loaded[pos]) for pos in CORNERS}
        block_light = {p: ch.get('block', bytes(2048)) for p, ch in current.items()}
        sky_light = {p: ch['sky'] for p, ch in current.items() if 'sky' in ch}
        explicit = sum('block' in ch for ch in current.values())
        states, acknowledgements = [], []
        for kind, data in c.record:
            if kind == 50:
                pos, channels = read_layer(data)
                if pos not in CORNERS:
                    continue
                if 'block' in channels:
                    block_light[pos] = channels['block']
                if 'sky' in channels:
                    sky_light[pos] = channels['sky']
        for kind, data in actions:
            if kind == 9 and data[:8] == block(*LAMP):
                states.append(unvar(data[8:])[0])
            if kind == 5:
                acknowledgements.append(unvar(data)[0])
        c.record = None
        points = [(x, y, z) for y in range(65, 70) for x in range(-5, 6) for z in range(-5, 6)]
        samples = [sample(block_light, *pos) for pos in points] if block_light.keys() == CORNERS else []
        sky = [sample(sky_light, *pos) for pos in points] if sky_light.keys() == CORNERS else []
        expected = [max(0, 15 - abs(x+1) - abs(y-65) - abs(z+1)) if action == 'place' else 0
                    for x, y, z in points]
        outcome.append(dict(action=action, states=states, acknowledgements=acknowledgements,
                            explicit_block_sections=explicit, sky_sections=len(sky_light),
                            samples=samples, sky=sky,
                            analytic_matches=sum(a == b for a, b in zip(samples, expected))))
    return outcome


def compare_edits(a, b):
    result = []
    for left, right in zip(a, b, strict=True):
        a_samples = left.pop('samples')
        b_samples = right.pop('samples')
        sky_matches = sum(a == b for a, b in zip(left.pop('sky'), right.pop('sky')))
        assert left['action'] == right['action']
        result.append(dict(java=left, blood=right, positions=605, sky_matched=sky_matches,
                           matched=sum(a == b for a, b in zip(a_samples, b_samples))))
    return result
