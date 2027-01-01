#!/usr/bin/env python3
"""Exercise a disposable Blood & Metal server over TCP. Never point this at a live world."""
from argparse import ArgumentParser
from contextlib import closing
from io import BytesIO
from pathlib import Path
import json
import socket
import struct
import time
import uuid
import zlib


def var(n):
    assert 0 <= n <= 0xffffffff
    data = bytearray()
    while n >= 128:
        data.append(128 | (n & 127))
        n >>= 7
    data.append(n)
    return bytes(data)


def string(s):
    raw = s.encode()
    return var(len(raw)) + raw


def packet(kind, fields=b''):
    data = var(kind) + fields
    return var(len(data)) + data


def read_var(read):
    n = 0
    for i in range(5):
        b = read(1)
        assert len(b) == 1, 'unexpected EOF'
        n |= (b[0] & 127) << (7 * i)
        if b[0] < 128:
            return n
    raise ValueError('bad VarInt')


def unvar(data):
    import io
    f = io.BytesIO(data)
    return read_var(f.read), f.read()


def signed(data):
    value, rest = unvar(data)
    return value if value < 2**31 else value - 2**32, rest


def join_info(data):
    """Read the player-independent fields of the protocol 779 login."""
    src = BytesIO(data)
    src.read(5)  # entity ID and hardcore flag
    levels = [src.read(read_var(src.read)).decode() for _ in range(read_var(src.read))]
    return dict(levels=sorted(levels), players=read_var(src.read),
                limit=read_var(src.read), simulation=read_var(src.read))


# Row widths by absolute Z offset. Check membership independently of
# the native predicate using the reference server's observed footprints.
WIDTHS = {
    2: [7, 7, 7, 7],
    3: [9, 9, 9, 9, 9],
    4: [11, 11, 11, 11, 11, 9],
    5: [13, 13, 13, 13, 13, 11, 9],
    6: [15, 15, 15, 15, 15, 15, 13, 11],
    7: [17, 17, 17, 17, 17, 17, 15, 13, 11],
    8: [19, 19, 19, 19, 19, 19, 17, 17, 15, 11],
    9: [21, 21, 21, 21, 21, 21, 21, 19, 17, 15, 13],
    10: [23, 23, 23, 23, 23, 23, 23, 21, 19, 19, 15, 13],
    11: [25, 25, 25, 25, 25, 25, 25, 23, 23, 21, 19, 17, 13],
    12: [27, 27, 27, 27, 27, 27, 27, 25, 25, 23, 21, 19, 17, 13],
    13: [29, 29, 29, 29, 29, 29, 29, 27, 27, 25, 25, 23, 21, 17, 13],
    14: [31, 31, 31, 31, 31, 31, 31, 31, 29, 29, 27, 25, 23, 21, 19, 15],
    15: [33, 33, 33, 33, 33, 33, 33, 33, 31, 31, 29, 27, 27, 25, 21, 19, 15],
    16: [35, 35, 35, 35, 35, 35, 35, 35, 33, 33, 31, 31, 29, 27, 25, 23, 19, 15],
}


def window(center, radius):
    x, z = center
    return {(x + dx, z + dz) for dz in range(-radius - 1, radius + 2)
            for half in [WIDTHS[radius][abs(dz)] // 2]
            for dx in range(-half, half + 1)}


def block(x, y, z):
    return struct.pack('>Q', (x & 0x3ffffff) << 38 | (z & 0x3ffffff) << 12 | (y & 4095))


class Client:
    def __init__(self, address, trace=None):
        self.sock = socket.create_connection(address, 5)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.file = self.sock.makefile('rb')
        self.address = address
        self.trace = trace
        self.state = 'status'
        self.compressed = False
        self.wire = self.plain = 0
        self.loaded = {}
        self.forgotten = []
        self.received = []
        self.center = None
        self.limit = None
        self.distance = 2
        self.pos = None
        self.batches = []
        self.chat = []
        self.teleports = []
        self.packets = []

    def close(self):
        self.file.close()
        self.sock.close()

    def send(self, kind, payload=b''):
        if self.compressed:
            body = var(kind) + payload
            data = var(len(body)) + zlib.compress(body) if len(body) >= 512 else b'\0' + body
            self.sock.sendall(var(len(data)) + data)
        else:
            self.sock.sendall(packet(kind, payload))

    def recv(self):
        size = read_var(self.file.read)
        assert 0 < size < 2097152
        body = self.file.read(size)
        assert len(body) == size
        if self.compressed:
            self.wire += len(var(size)) + size
            n, body = unvar(body)
            if n:
                assert 512 <= n < 2097152
                body = zlib.decompress(body)
                assert len(body) == n
            else:
                assert len(body) < 512
            self.plain += len(var(len(body))) + len(body)
        if self.trace:
            print(self.state, body.hex(), file=self.trace)
        return unvar(body)

    def until(self, wanted, matches=None):
        for _ in range(4096):
            kind, data = self.recv()
            if kind == wanted and (matches is None or matches(data)):
                return data
            if kind == 46 and self.state == 'play':
                self.send(28, data)
        raise AssertionError(f'missing {wanted} in {self.state}')

    def handshake(self, intent, version=779):
        return packet(0, var(version) + string(self.address[0]) +
                      struct.pack('>H', self.address[1]) + var(intent))

    def status(self):
        # Deliberately split the greeting, then pipeline the request and ping.
        hello = self.handshake(1)
        self.sock.sendall(hello[:2])
        time.sleep(.01)
        ping = bytes.fromhex('fe01020304050607')
        self.sock.sendall(hello[2:] + packet(0) + packet(1, ping))
        n, raw = unvar(self.until(0))
        info = json.loads(raw)
        self.description = info['description']
        self.favicon = info.get('favicon')
        assert len(raw) == n and info['version'] == {'name': '26.4.1', 'protocol': 779}
        assert self.recv() == (1, ping)
        return info['players']['online']

    def hello(self, name):
        self.state = 'login'
        ident = uuid.uuid5(uuid.NAMESPACE_DNS, f'{name}.invalid').bytes
        self.sock.sendall(self.handshake(2) + packet(0, string(name) + ident))
        return self.recv()

    def settings(self, distance):
        self.distance = distance
        self.send(0 if self.state == 'configuration' else 14,
                  string('en_us') + bytes([distance, 0, 1, 127, 1, 0, 1, 0]))

    @property
    def radius(self):
        return min(self.limit, max(2, self.distance))

    def move(self, x, y, z):
        self.send(31, struct.pack('>dddffB', x, y, z, 0, 0, 0))
        self.send(13)  # client tick end
        self.pos = x, y, z

    def pump(self, feedback=20.):
        kind, data = self.recv()
        self.packets.append(kind)
        if kind == 74:
            token, pos = unvar(data)
            assert len(pos) == 60
            self.pos = struct.unpack('>ddd', pos[:24])
            self.teleports.append(self.pos)
            self.send(0, var(token) + pos[:24] + pos[48:56])
        elif kind == 97:
            x, remaining = signed(data)
            z, tail = signed(remaining)
            assert not tail
            self.center = x, z
        elif kind == 98:
            self.limit, tail = unvar(data)
            assert not tail
        elif kind == 39:
            z, x = struct.unpack('>ii', data)
            assert (x, z) in self.loaded, ('unknown unload', x, z)
            assert (x, z) in window(self.center, self.limit), 'unload after updating center'
            self.forgotten.append((x, z))
            del self.loaded[(x, z)]
        elif kind == 13:
            assert not data
            targets = window(self.center, self.radius)
            count = 0
            while True:
                packet_id, payload = self.recv()
                if packet_id == 12:
                    assert payload == var(count) and 1 <= count <= 32
                    self.batches.append(count)
                    if feedback is not None:
                        self.send(11, struct.pack('>f', feedback))
                    break
                assert packet_id == 47, packet_id
                key = struct.unpack('>ii', payload[:8])
                assert key in targets, ('stale or out of view', key, self.center)
                assert key not in self.loaded, ('duplicate', key)
                self.loaded[key] = payload
                self.received.append(key)
                count += 1
        elif kind == 125:
            self.chat.append(data[3:-1].decode('utf-8', 'replace'))
        elif kind == 46:
            self.send(28, data)
        elif kind == 33:
            raise AssertionError(('disconnect', data))
        else:
            assert kind not in (12, 47), ('outside batch', kind)
        return kind, data

    def await_window(self, center, radius, feedback=20.):
        expected = window(center, radius)
        end = time.monotonic() + 25
        while self.center != center or self.radius != radius or self.loaded.keys() != expected:
            assert time.monotonic() < end, (self.center, center, len(self.loaded), len(expected))
            self.pump(feedback)
        return dict(self.loaded)

    def join(self, name, radius=2, feedback=20., *, center=(0, 0)):
        kind, reply = self.hello(name)
        assert kind == 3 and reply == var(512)
        kind, reply = self.recv()
        assert kind == 2 and reply.endswith(b'\x02')
        self.send(3)
        self.compressed = True
        self.state = 'configuration'
        self.settings(radius)
        self.send(2, string('test:opaque') + bytes(550))
        assert self.until(1) == string('minecraft:brand') + string('mc264-server-blood')
        known = self.until(15)
        assert known == b'\1' + string('minecraft') + string('core') + string('26.4.1')
        self.send(7, known)
        assert self.until(3) == b''
        self.send(3)
        self.state = 'play'
        kind, data = self.recv()
        assert kind == 51
        self.limit = join_info(data)['limit']
        assert self.limit >= radius, (self.limit, radius)
        chunks = self.await_window(center, radius, feedback)
        assert self.teleports and self.received[0] == center
        self.send(44)
        assert any('mc264-server-blood' in text for text in self.chat)
        return chunks


def check_stats(address):
    """Exercise one heartbeat and read the server's real five-second tick window."""
    with closing(Client(address)) as a, closing(Client(address)) as b:
        a.join('TimingOne')
        b.join('TimingTwo')
        for client in (a, b):
            client.sock.settimeout(16)
            client.send(28, client.until(46))
        time.sleep(.5)
        a.send(7, string('stats'))
        for _ in range(8):
            response = a.until(125)
            if b'TPS' in response:
                assert b'ping' in response and b'chunk threads' in response
                print(response[3:-1].decode())
                return
        raise AssertionError('Missing stats response')


def exercise(address, trace, extended):
    with closing(Client(address, trace)) as client:
        baseline = client.status()
        assert client.description == 'mc264-server-blood | Overworld'
    with closing(Client(address)) as invalid:
        invalid.sock.sendall(b'\x80\x80\x80')
        assert invalid.sock.recv(1) == b''
    with closing(Client(address)) as old:
        old.sock.sendall(old.handshake(2, 778))
        assert b'26.4.1' in old.until(0)
    with closing(Client(address, trace)) as a, closing(Client(address)) as b:
        before = a.join('TestAlpha')
        print(f'Configuration through initial view: {a.wire} bytes on wire, {a.plain} bytes without compression')
        assert a.wire < a.plain
        with closing(Client(address)) as duplicate:
            assert duplicate.hello('testalpha')[0] == 0
        b.join('TestBravo')
        player, _ = unvar(a.until(1, lambda d: unvar(unvar(d)[1][16:])[0] == 161))
        assert player > 0
        with closing(Client(address)) as check:
            assert check.status() == baseline + 2
        b.send(31, struct.pack('>dddffB', 2.5, 65, 0.5, 90, 10, 1))
        b.send(13)
        _, delta = unvar(a.until(56, lambda d: unvar(d)[0] == player))
        assert struct.unpack('>BhhhBB', delta) == (1, 8192, 0, 0, 64, 7)
        b.send(9, string('Shared workshop') + bytes(22))
        assert b'Shared workshop' in a.until(125)
        clicked, target = block(-1, 64, 2), block(-1, 65, 2)
        fields = b'\0' + clicked + b'\1' + struct.pack('>fffBB', .5, 1, .5, 0, 0)
        if extended:
            a.send(57, struct.pack('>h', 37) + var(64) + var(725) + bytes(2))
            a.send(54, struct.pack('>h', 1))
        a.send(66, fields + var(88))
        update = a.until(9)
        assert update[:8] == target and unvar(update[8:])[0] == (17854 if extended else 1)
        assert b.until(9) == update
        assert a.until(5) == var(88)
        # An edit beyond reach must be corrected without a broadcast.
        remote = block(24, 64, 19)
        a.send(41, b'\0' + remote + b'\1' + var(89))
        assert a.until(9).startswith(remote) and a.until(5) == var(89)
        b.close()
        assert a.until(79, lambda d: d == b'\1' + var(player))
        assert a.until(71)
        with closing(Client(address)) as c:
            after = c.join('TestCharlie')
            assert [key for key in before if before[key] != after[key]] == [(-1, 0)]
            c.send(41, b'\0' + target + b'\1' + var(90))
            assert c.until(9) == target + var(0)
            assert c.until(5) == var(90) and a.until(9) == target + var(0)
        a.send(7, string('spawn'))
        assert unvar(a.until(74))[0] == 2
    print('PASS status, framing, version, login, duplicate, configuration, 49 chunks, '
          'two players, movement, chat, place, range, reconnect, break, spawn')


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('host')
    parser.add_argument('port', type=int)
    parser.add_argument('--trace', type=Path)
    parser.add_argument('--extended', action='store_true')
    parser.add_argument('--stats', action='store_true')
    args = parser.parse_args()
    if args.port == 25565:
        parser.error('Select a disposable test port.')
    if args.trace:
        with args.trace.open('w') as dest:
            exercise((args.host, args.port), dest, args.extended)
    else:
        exercise((args.host, args.port), None, args.extended)
    if args.stats:
        check_stats((args.host, args.port))
