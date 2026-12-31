"""Authoritative block states after creative actions on the same cleared grass patch."""
from time import monotonic, sleep
import struct

from protocol import block, string, var
from travel import block_state


def compare_fixture(client, teleport, console):
    # All positions have identical coordinates on both servers. Inspect
    # the state in a freshly delivered column, independent of prediction
    # packets and the Java server's batched section update strategy.
    teleport(0, 0, 65)
    client.move(.5, 65, .5)
    seq = 100
    acknowledgements = []

    def act(clicked, face, item=None, *, destroy=False, height=1., sneak=False):
        nonlocal seq
        seq += 1
        if item is not None:
            client.send(57, struct.pack('>h', 36) + var(1) + var(item) + bytes(2))
        if sneak:
            client.send(43, b' ')
        if destroy:
            client.send(41, b'\0' + block(*clicked) + bytes([face]) + var(seq))
        else:
            x = {4: 0., 5: 1.}.get(face, .5)
            z = {2: 0., 3: 1.}.get(face, .5)
            client.send(66, b'\0' + block(*clicked) + bytes([face]) +
                        struct.pack('>fffBB', x, height, z, 0, 0) + var(seq))
        if sneak:
            client.send(43, b'\0')
        client.send(13)
        deadline = monotonic() + 8
        client.record = []
        while monotonic() < deadline:
            if client.observe() == 5:
                assert client.record[-1] == (5, var(seq)), client.record[-1]
                acknowledgements.append(seq)
                break
        else:
            raise AssertionError(('missing block acknowledgement', seq))
        client.record = None

    def reload(label, cells):
        client.phase(label, (0, 0))
        teleport(-113, -97)
        teleport(0, 0, 65)
        return {key: block_state(client.loaded[x // 16, z // 16], x, y, z)
                for key, (x, y, z) in cells.items()}

    # The bed spans z=-1 and z=0, testing persistence across a chunk edge.
    pairs = {'door_lower': (-2, 65, -2), 'door_upper': (-2, 66, -2),
             'bed_foot': (2, 65, -1), 'bed_head': (2, 65, 0),
             'plant_lower': (0, 65, 3), 'plant_upper': (0, 66, 3)}
    act((-2, 64, -2), 1, 912)
    act((2, 64, -1), 1, 1257)
    act((0, 64, 3), 1, 621)
    act((-1, 64, 2), 1, 353)
    act((-2, 64, 2), 1, 1657)
    act((-2, 65, 2), 4, 407, height=.5)
    act((2, 64, 2), 1, 862)
    placed = reload('placed fixture', dict(pairs, slab=(-1, 65, 2), bulb=(-2, 65, 2),
                                           wall_torch=(-3, 65, 2), lever=(2, 65, 2)))
    act((-2, 66, -2), 3, height=.5)
    act((-1, 65, 2), 1, 353, height=.5)
    act((2, 65, 2), 1, height=.5)
    act((2, 65, 2), 1, 1, height=.5, sneak=True)
    toggled = reload('changed fixture', dict(door_lower=pairs['door_lower'], door_upper=pairs['door_upper'],
                                             slab=(-1, 65, 2), lever=(2, 65, 2), above_lever=(2, 66, 2)))
    for key in ('door_upper', 'bed_head', 'plant_lower'):
        act(pairs[key], 1, destroy=True)
    removed = reload('broken fixture', pairs)
    links = {'wall': (-2, 65, -2), 'gate': (-1, 65, -2), 'oak': (0, 65, -2),
             'birch': (1, 65, -2), 'pane': (3, 65, 0), 'bars': (3, 65, 1),
             'stair1': (-2, 65, 0), 'stair2': (-2, 65, 1)}
    for name, item in zip(links, (548, 955, 433, 435, 498, 480, 817, 532), strict=True):
        x, _, z = links[name]
        if name == 'stair2':
            client.send(31, struct.pack('>dddffB', .5, 65., .5, 90., 0., 1))
            client.send(13)
        act((x, 64, z), 1, item)
    joined = reload('neighbor states', links)
    for key in ('wall', 'birch', 'bars', 'stair2'):
        act(links[key], 1, destroy=True)
    disconnected = reload('removed neighbors', links)
    # Put an independent circuit on the north edge of the test area.
    # The two dust cells cross X = 0. Power each output, then release it.
    teleport(0, -2, 65)
    client.move(.5, 65, -1.5)
    circuit = {'input': (-2, 65, -4), 'near': (-1, 65, -4), 'far': (0, 65, -4),
               'lamp': (1, 65, -4), 'bulb': (-2, 65, -5), 'receiver': (-3, 65, -4)}
    for (_, (x, _, z)), item in zip(circuit.items(), (862, 847, 847, 877, 1657, 955), strict=True):
        act((x, 64, z), 1, item)
    act(circuit['input'], 1)
    teleport(0, 0, 65)
    powered = reload('powered circuit', circuit)
    act(circuit['input'], 1)
    unpowered = reload('released circuit', circuit)

    # Use the console only on the isolated Java reference server. Both
    # endpoints get the same absolute source and sand coordinates.
    def setblock(x, y, z, name):
        text = f'setblock {x} {y} {z} {name}'
        if console:
            console(text)
        else:
            client.send(7, string(text))
        sleep(.55)

    teleport(0, 2, 65)
    client.move(.5, 65, 2.5)
    for x, z in [(-2, 4), (2, 4)] + [(x, z) for x in (-1, 0, 1) for z in (3, 5)]:
        act((x, 64, z), 1, 1)
    setblock(4, 71, -2, 'sand')
    setblock(-1, 67, 4, 'water')
    channel = {'source': (-1, 67, 4), 'drop': (-1, 66, 4), 'fall': (-1, 65, 4),
               'next': (0, 65, 4), 'end': (1, 65, 4), 'sand_top': (4, 71, -2),
               'sand_landed': (4, 65, -2)}
    sleep(1.3)
    flowing = reload('water and sand', channel)
    setblock(1, 65, 4, 'lava')
    sleep(.65)
    hardened = reload('fluid contact', channel)
    setblock(-1, 67, 4, 'air')
    # The measured falling channel takes over four seconds to recede.
    # Wait for the last falling stream on both servers before reloading.
    sleep(6.0)
    drained = reload('drained channel', channel)
    return dict(placed=placed, toggled=toggled, removed=removed, joined=joined,
                disconnected=disconnected, powered=powered, unpowered=unpowered,
                flowing=flowing, hardened=hardened, drained=drained, acknowledgements=acknowledgements)


def differences(java, blood):
    shared = [(phase, cell) for phase in java if phase != 'acknowledgements' for cell in java[phase]]
    mismatches = {f'{phase}/{cell}': [java[phase][cell], blood[phase][cell]]
                  for phase, cell in shared if java[phase][cell] != blood[phase][cell]}
    return dict(checks=len(shared), matched=len(shared) - len(mismatches), mismatches=mismatches,
                actions=len(java['acknowledgements']), java=java, blood=blood)
