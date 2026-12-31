# Joining a Blood & Metal server

Build `92af00e` matched 43 network observations per architecture against the
supplied 26.4.1 dedicated server. These probes ran with synthetic offline
names in fresh local worlds. An operator who enables the options below
changes what a joining client sees. None are required on the private
playtest.

## Server properties

| Key | Default in BAM | Effect |
| --- | --- | --- |
| `enable-status` | true | Turning it off closes list queries and still permits login. |
| `hide-online-players` | false | Suppresses the player sample. The online and capacity counts remain visible. |
| `status-contact-details` | empty | Optional server list contact string. |
| `accepts-transfers` | false | Refuses transfer intent unless explicitly enabled. Ordinary joins remain available. |
| `enable-code-of-conduct` | false | Reads localized UTF-8 text from `codeofconduct/*.txt` below the work directory. |
| `bug-report-link` | empty | Adds an HTTP or HTTPS bug report link to the server links packet. |
| `resource-pack` | empty | URL sent to the client. |
| `resource-pack-id` | empty | Explicit UUID, otherwise derived from the URL bytes. |
| `resource-pack-sha1` | empty | Optional pack digest. A legacy `resource-pack-hash` is a fallback. |
| `resource-pack-prompt` | empty | JSON text component. Plain strings, color, bold, italic, translations and children have support. |
| `require-resource-pack` | false | A decline disconnects the client, even after it has reached Play. |
| `bam-accept-protocol-778` | false | BAM compatibility option for the older offline client protocol. Standard discovery and admission target 779. |

Use one file per locale, for example `en_us.txt` and `de_de.txt`. The
server looks up the supplied language without using it as a path. It falls
back to US English, then to an available entry. It normalizes line endings
and strips legacy formatting codes. When enabled, a missing directory,
duplicate locale, symlink entry or invalid UTF-8 fails startup. Use a real
directory and ordinary files. BAM bounds the total input at 8 MiB, at
most 512 files, 128 KiB each and 32,767 UTF-16 units of output per entry.

Only use a valid pack UUID and a verified URL. An invalid explicit UUID,
an oversized hash or an oversized URL yields no offer on this build.
A configured requirement applies to the delivered offer. The probe URLs
use reserved test names and the clients never download a pack.

## Evidence and limits

| Test | Observations | What it checks |
| --- | ---: | --- |
| [Join policy](../tests/bam_join_policy.py) | 12 | Links, configuration order, 34 registry packets, conduct acceptance, German and fallback text, explicit and derived UUIDs, formatted prompts, optional and required pack responses |
| [Server list](../tests/bam_status_policy.py) | 20 | Compatibility responses, repeated queries, contact, two profile listing flags swapped during play, counts with hidden names, disabled status, instance UUID and a cookie response |
| [Connection clocks](../tests/bam_join_clock.py) | 11 | Five independent connections held at different stages, correct acknowledgement, wrong replies, expiry, an unsolicited login cookie and reconnect |

The reference accepted terminal download failures without treating them
as an explicit decline. Neither an accepted offer nor a downloaded pack
was enough to finish configuration. A matching terminal response advanced
the task. Attempts to enter Play without completing configuration fail.

The instance UUID is random on each launch and shared across successful
logins. A sample uses the zero UUID and Anonymous Player for a client that
opts out. The probe sorts player samples and checks UUID properties rather
than random values. BAM rotates up to 12 entries without consuming game
randomness. Java's sample order, cache timing and choice on large servers
are separate questions. The project icon, branding and MOTD are checked
separately in [the primary probe](../tests/primary.py).

Two repeated Java runs agreed on all 11 timing outcomes. Heartbeats arrived
near 15 seconds. Waiting for the login acknowledgement expired around 30
seconds with a closed socket. Ignoring a configuration heartbeat led to a
timeout at about 30 seconds even when the client sent unrelated settings.
The timing probe accepts one second early to three seconds late and checks
packet type and disconnection reason separately.

The 50-client deterministic test now explicitly checks movement rejection
before the 49 observers receive a legal movement update. It reproduced the
old failure on the prior sources. This is simulation coverage. It does
not measure 50 concurrent clients on the TV box.

Run the following from the repository root, with the private reference
runtime and fresh output paths. Substitute the local AMD64 binary and
omit `--host` for the desktop.

```sh
python3 -B tests/bam_comparisons.py build/join-java --reference --groups network
python3 -B tests/bam_comparisons.py build/join-arm --exe build/bam-arm64 --host "$TV" --against build/join-java --groups network
```

Other outstanding cases include multiple simultaneous packs, removal,
real downloads and reloads, broader prompt components, requested cookies,
configuration re-entry and signed chat. A server-list UUID and a player
UUID serve different purposes. Neither proves account ownership.

## Direct identity verification

The native server now supports starting with `online-mode=true` and
`--forwarding none` for direct sessions. This is an experimental path.
It has **no end-to-end result with a real account**. The private TV profile
remains offline. Keep its listener on a trusted network. An operator grant
or a whitelist does not authenticate an offline name.

* Direct mode initiates a protocol 779 challenge, validates the reply,
  and waits for a confirmed profile before enabling the stream and
  completing login. The returned UUID and profile replace the proposed
  identity. A missing service, invalid profile, timeout or full queue can
  refuse a login. There is no offline fallback. The optional
  `prevent-proxy-connections` property includes the observed IPv4 address.
* [BAM's session handler](../engine/pkg/xb_server/online_login.blood)
  keeps the tick thread free during verification. The native bridge
  uses two lookup workers with a 32-entry queue and a bounded profile
  response. The session endpoint is fixed in the
  [TLS client](../engine/pkg/xb_http_tls/c_shim/xb_http_tls.c).
  The reference for the service host is
  [Minecraft's service directory](https://discovery.minecraftservices.com/minecraft/client).
* The [native session layer](../engine/pkg/xb_http_tls/c_shim/bam_session.c)
  delegates key agreement and stream processing to OpenSSL. See the
  [X25519 interface](https://docs.openssl.org/3.0/man7/EVP_KEYEXCH-X25519/)
  and [AES ciphers](https://docs.openssl.org/3.0/man7/EVP_CIPHER-AES/).
  Encrypted connections cannot migrate by handing a socket alone to a new process.
* Signed player chat, signed commands and strict profile enforcement are
  still open. Combining `enforce-secure-profile=true` with online mode
  fails startup. Older protocol compatibility only applies to offline
  login. Modern forwarding still requires the proxy configuration.

### What the tests establish

| Check | Result and scope |
| --- | --- |
| [Opening challenge](../tests/bam_online_gate.py) | Seven Java comparisons per architecture. Five connections got the expected challenge shape, independent salts and zero admissions after closing before verification. |
| [Java peer](../tests/bam_session_peer.py) | 12 negotiations and 120 bidirectional stream checks on each CPU architecture using classes from the supplied server. A private test process substitutes the service call. It neither sends a session request nor logs a user in. |
| [Server state](../engine/pkg/xb_server/online_tests.blood) | Synthetic service responses exercise waiting, verified identity, malformed and mismatched profiles, refusal and disconnection. |
| [Network buffering](../engine/pkg/xb_net/session_wire_tests.blood) | Split reads, partial writes and failed transforms use a test provider. Additional socket tests exercise plaintext compression and frame caching. |

Run each separately from the checkout. The peer needs the local 26.4.1
runtime. For the ARM64 peer the Java process stays on the desktop.

```sh
python3 -B tests/bam_session_peer.py
python3 -B tests/bam_session_peer.py --host "$TV"
python3 -B tests/bam_comparisons.py build/identity-java --reference --groups identity
python3 -B tests/bam_comparisons.py build/identity-arm --exe build/bam-arm64 --host "$TV" --against build/identity-java --groups identity
```

The next check needs an authorized stock account and an isolated online
listener. Verify a successful join through compression, signed properties,
reconnect, identity persistence and duplicate login. Keep those results
separate from the offline admission course and the local peer.
