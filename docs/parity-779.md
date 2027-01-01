# mc264-server-blood parity checklist for Java Edition 26.4.1

**Original handoff baseline** • BAM `09ecc8f` • protocol 779 • world data 5141 • core data pack 129.0 • Blood 0.0.26

### Current status (`mc264-server-blood`)

All **18 explicit `Gap` rows** from the baseline audit below have been implemented, adversarially audited against MC Java `26.4.1` bytecode, and test-covered, alongside major structural `Partial` closures, Windows x86-64 cross-builds, and native Marrow runtime support:

- **Closed `Gap` rows (18/18 implemented):** `N03` (Mojang RSA signed chat & commands, last-seen/deletion/enforcement), `R17` (69-method JSON-RPC 2.0 WebSocket management server with CSPRNG auth, `rpc.discover`, and OpenSSL memory-BIO `wss://` TLS 1.2/1.3 for PKCS#12 & PEM keystores), `W01–W03` (leaf-litter `sturdy_faces`, `PlaceOnGround` parity, live Overworld `99.811%` / `0` biome diffs, Nether `basalt_deltas` `1.4882%` inside Java's `0.795%–1.746%` repeat band, End `329/329` exact), `W23` (all 5 world presets + strict `generator-settings`), `M19` / `M25` / `M35` / `M36` (real-world turtle, breeze, creaking, bee, armadillo, sniffer, frog AI inputs), `L01` / `L05` (tri-state loot condition & advancement predicate reconciliation), `A01` (`/compute`), `A02` (`/fetchprofile` & `/posteffect`), `A03` (`/debug`, `/perf`, `/jfr`), `A05` (full `/locate structure|biome|poi`), `A15` (command-minecart, structure, jigsaw, test block/instance edit packets), `X01` (ZIP & folder datapack reconciliation).
- **Major `Partial` rows closed or upgraded:** `N04` (`36/36` exact live Java match including first expired-ban close-during-login), `N07`/`N09`/`N17`/`N18` (client info `chat_mode` filtering across `send_system_chat` & `send_system_chat_translatable`, skin/main-hand metadata sync, live `allow_server_listing`, stacked & `pop`-able resource packs tracked per UUID with vanilla `DECLINED` kick semantics, server links & dialog/custom-click bounds, `Either<UUID, String>` waypoints), `R04` (all 59 `GameRules`), `R12`/`R14` (all 75 `DedicatedServerProperties` keys + `MAX_VIEW_DISTANCE = 32`), `B06` (all 49 `BlockEntityType` `getUpdateTag`/`getUpdatePacket` parity), `B08`–`B12`/`B20`–`B22` (blast exposure AABB sampling grid with partial-block collision clipping & bounded `VoxelRay` DDA, fluid `5`/`30`/`10` delays/source conversion/wet sponge `ultrawarm` drying/bubble columns, falling blocks concrete powder waterlogged hardening/anvil damage + helmet-only pre-reduction wear + `1029`/`1031` events/stalactite `max(len,6)*ceil(dist-1)` capped at 40/`do_entity_drops`, fire spread + per-position precipitation rain, sculk 6-ray wool occlusion/calibrated sensor frequencies/catalyst XP, copper oxidation/wax-safe lightning cleanup/note blocks/jukebox playback + `GE_JUKEBOX_STOP_PLAY` + comparator sync), `B13`/`B14`/`B15`/`B19` (redstone one-way transparent-step dust, strong/weak power, QC, 160-tick torch burnout retry, repeater locking, comparator side `Observer`/rear `has_analog_output`/`lit` gating, copper bulb rising-edge + comparator, daylight detector clamping, `PistonStructureResolver` & `MovingPiston`, 8-block powered/activator/detector rails + command-cart comparator precedence), `B16`/`B17`/`B18` (hopper 8/7-tick chained cooldowns, furnace/brewing sided slots including `water_bucket` extraction, shulker anti-nesting, double-chest automation, dropper full-container no-drop, dispenser behaviors & no-fallback guards, crafter 4-tick trigger / 6-tick animation / remainders / level events), `I05`–`I16`/`L02`–`L09` (bundles exact fractional weight + nested overhead + shulker ban + clamped `max_stack_size` + open-container selection validation + safe partial-extract rollback, cartography grid-aligned zoom/lock/clone/safe map IDs/banner markers `> 256`, writable/signed books UTF-16 validation + `resolved: true`, lectern dedicated pulse map + comparator + Adventure take-book refusal, 6-layer loom/duplicate-trim smithing/tier-validated beacon, armor-stand disabled-slot bitmasks + fixed Creative item frame removal, loot visited-set cycle detection up to depth 128 + living-attacker looting + saturating `i64` counts + 9 stat categories), `P07`/`P08`/`P09`/`P11`–`P13` (Nether & custom-dimension `Stage7` respawn-point persistence + hot-restart + cross-dim immediate respawn + `end_home` gating, respawn-anchor charging/spawn/water-protected blasts + death-time charge consumption & stand-up search, bed `bed_works` explosions + sleep percentage + safe stand-up + phantom rest reset, portal border clamping/frame invalidation/same-dim gateway dismount `SetPassengers`/persisted End gateway `exit_portal`/`ExactTeleport`, all 22 MC `26.4.1` boat/raft/chest-boat variants including poplar, TNT/furnace/hopper minecarts, Nautilus mount armor & `isTame()`), `K02`–`K05`/`E01`/`E11` (all 75 MC `26.4.1` weapons/armor including copper/mace/7 spears, shield blocking/disable/wear, PvP+PvE mace smash & fall-distance reset, crossbow multishot/unbounded Piercing V+ with zero-alloc I–IV fast path/3-durability fireworks, arrow deflection off closed Shulkers & perched Dragons, Trident 1-durability throw refusal/Adventure wear/Loyalty offline safety/Channeling accepted-hit gating, enchanting 15-shelf LOS + Creative free enchanting, brewing stand 20-use fuel/400t speed/remainders), `A06` (multi-`nbt=`, `advancements={...}`, `predicate=`, empty `team=`/`tag=`, cross-dim player scoping), `A11`/`A12`/`A17` (parser/AST + Brigadier fallback for `/data modify ... string`, scaled `/execute store result`, mixed `/item replace ... from` + modifiers/bounds/container BEs, `/place feature|jigsaw|structure|template` with loaded-chunk pre-checks, `/loot` counts/empty-slot handling, `play_extra` custom-click NBT accounting & op-gated debug subscriptions), `X03`/`X06` (atomic `/reload` rollback, live tag/recipe/loot/predicate/advancement overrides, per-registry tag-DAG unique-visit + 4M copy guards), `M11`–`M14`/`M16`/`M17`/`M20`/`M22`–`M24`/`M27`–`M29`/`M32`–`M38` & `F01`–`F06` (classic hostiles including Parched/Bogged/SulfurCube `4*size` HP & clamped split + forced split/duplication ceiling separated from natural mobcap, Guardians `80`/`60`t beam & Elder Guardian staggered 1200t Survival-only Mining Fatigue III, Pufferfish puff state sync, Ghast/Blaze/Vex real inputs, bounded village POI/gossip/golem simulation, Raids 3/5/7 waves + `Set<i64>` centroid + chunk-loaded guard + UUID hero attribution + celebration hold, Trial Chambers/Vaults UUID participant scaling + 36,000-tick cooldown + 30-tick reward cadence + 128-UUID vault dedup, Enderman gaze/mounted-dodge/`.Drown` precipitation/carry, Shulker `+20` closed armor/`.MobProjectile` bullet/duplication, Ender Dragon phases/perching/breath/hot-restart cloud+phase preservation/late-viewer bossbar tracking/non-destructive 604-tick 4-crystal resummon/persisted fight state/crystal-link attribution including `/kill` & Marrow despawn, Wither both-T construction + 220-tick charge + `.WindCharge` armor immunity + boss bar + Nether Star drops, Wolf armor hydration/NBT sync/crack thresholds/scute repair, Horse eat validation, Nautilus taming, Parrot cookie lethality, Allay dim-aware dancing & amethyst duplication, Goat 200t ramming, pet owner-follow hazard checks, Fishing open-water `-1..=+2` layers/held-rod discard/retrieve durability/pull finiteness, farming/breeding/sheep wool parity), `W24` (custom pack-defined dimensions with per-dimension Anvil persistence, streaming & respawn points), `D01–D09` (deep save exchange, leashes, recursive passengers, nested vehicle/container inventories, `SessionLock`, `DataVersion` guard).
- **Hot-path perf & zero-arbitrary-caps pass (Wave 21):** Single-swap fire/tick stepping with O(1) idle clock, cached jukebox song duration/comparator (zero per-tick NBT decode), precomputed `copper_stage` / `occludes_vibrations` / `does_not_block_hoppers` + cached `u32` block IDs, hoisted daylight detector sun-angle bisection & hopper slot snapshots, dedicated `lectern_pulses` map, zero-idle End fight scans, O(V) `Set<i64>` raid centroid, unbounded Piercing V+ overflow, depth-128 + 16,384-node feature DAG budget, and visited-set loot cycle detection.
- **Cross-platform & Marrow verified:** Linux x86-64 (`mc264-server-amd64`), Linux ARM64 (`mc264-server-arm64`), and Windows x86-64 (`mc264-server-win64.exe`, static OpenSSL 3.5.10, native Windows 11 `wss://` TLS 1.3 + MC `779` verified) plus native Marrow ABI v1 (`0.3.26`–`0.3.30`) runtime bridge, `CmdRing`, `CFG_HOST_SYNC_CALL` (`42` server `SyncOp` codecs), and zero-copy `data_only` `.clot` streaming.
- **Still open / unverified:** `N01`/`N02` live paid Mojang account login over the internet (tested against local mock auth/RSA harnesses), Marrow `v0.3.31` 8 new server SyncOps (`region_*`/`tick_hold`/`world_save`) + instance `datapacks/*.zip`, remaining `C01`–`C13` chunk/lighting/weather/border & `A07`/`A10`/`A13`/`A14`/`A18`/`A19` command/scoreboard/worldborder audits, all 52 structures, and full uninterrupted survival/multiplayer soak.

---

### Historical handoff overview (baseline `09ecc8f`)

The [first implementation pass](rules-779.md) covers rule storage, permissions, crafting and explosion drops. The [survival comparison](survival-779.md) adds health, travel, weather, command drops and inspector queries. More recent comparisons cover [commands and light updates](commands-779.md) and [two-way saves](exchange-779.md). The [environment and timer report](environment-779.md) covers game rules, shapes, scheduled ticks and offline admission. The [join comparison](join-779.md) covers server discovery and login policy. The original TV box hosted a trusted-LAN Creative playtest and has since been retired. Use disposable worlds for comparisons. [Storage tests](storage-779.md) cover inventory predictions, shared barrels and interrupted saves. The [recipe and permissions comparison](recipes-779.md) covers the complete catalog, component encodings, recipe placement and Adventure and Spectator interactions. The [mining comparison](mining-779.md) adds harvesting, smelting, Hardcore and a stock Survival route. The [recovery comparison](recovery-779.md) tracks item collection, starvation, Peaceful recovery and mob removal. The [settlement report](settlement-779.md) covers the live clock, persistent actors and player progression. Direct session verification is experimental. The real-account check remains open under **N01**.

The target is the behavior of the **official dedicated server** with a stock client, including the world and player data another server would read after shutdown. The checklist separates measured discrepancies, source limitations, verification work, optional modes and hardware goals. A task can cover many mechanics. Its size says nothing about the percentage of gameplay implemented.

The [second gameplay comparison](swarm2-779.md) adds rotation and NBT filtering, workstation disconnects, mob conversion and respiration, beacon flags and ladder statistics.

The [targeted gameplay comparison](swarm-779.md) covers selectors, food, landings, beacons, effects, animal behavior and crafting-table disconnects.

### Handoff status

The current rows contain 18 specific gaps, 154 partial implementations,
81 verification tasks, six conditional cases, six performance targets and
nine scoped verifications. They include 19 open P0 gates. These categories
have different sizes and overlap in the code. See the [handoff](handoff.md)
for priorities and the [new performance comparison](performance-779.md)
for fresh measurements. Older revision identifiers describe pre-handoff
builds and are not Git references in this snapshot.

### What the baseline audit found

| Surface | Current evidence | Outstanding work |
| --- | --- | --- |
| Access | The [application](../engine/apps/bam/main.blood#L1549) required modern proxy forwarding for online mode at the baseline. [Player chat](../engine/pkg/xb_server/wire_sync.blood#L2369) is unsigned. | Direct authenticated joins, secure profiles and chat, admission and trust boundaries |
| Settings | [Property merge](../engine/pkg/xb_config/config.blood#L567) has branches for 19 of 73 observed Java keys, plus legacy `pvp`. | 54 keys lack a branch there. Check alternate paths and implement missing effects. |
| Rules | [Typed accessors](../engine/pkg/xb_rules/gamerules.blood#L104) recognize 36 of 59 registry names. [World load and save](../engine/pkg/xb_server/persistence_bridge.blood#L416) explicitly cover 30. | 23 names lack paired accessors, six more lack explicit round trips. Check enabled features before counting availability. |
| Packets | [Play dispatch](../engine/pkg/xb_server/play_extra.blood#L235) has 17 explicit no-op cases plus a dropped resource-pack response. | Test authorized, denied, optional and out-of-state cases. Some Java responses depend on server context. |
| Commands | 94 report roots, 1,424 executable tree nodes. 85 roots have an ordinary parser or separate advancement route. | Seven roots need dispatch review. Two are integrated-server controls. Each subcommand still needs an execution test. |
| Content | Static name order matched for 123 components, 40 attributes, 41 effects, 48 potions, 163 entity types, 49 block entity types and seven villager types in [component_wire](../engine/pkg/xb_proto/component_wire.blood#L142). | Behavior, serialization and event timing still need independent checks. |
| Terrain | The [earlier survey](decoration-order.md) recorded 99.7038% occupied-state agreement and 6,863 exact chunks of 13,132. [Seed A](seed-a-779.md) still has excess mismatch. | Holdouts, unanimous cells, generation histories, structures, dynamic fluids and lighting |
| Mobs | [26/26 encounter decisions](mob-encounters-779.md), [28/28 route trials](navigation-779.md), [28/30 specialist decisions](specialists-779.md). Additional Java ghasts exhibited both outcomes. | Compare timing distributions, actual damage, ecology, schedules and untested species. |
| Last release | [10/10 packet checks](entity-events-779.md) for deaths, TNT and head tracking. ARM64 and AMD64 built. 47 selected 779 tests passed, with the optional saved-surface census input absent. | Preserve these checks. Rendered behavior, multiplayer, long sessions and broader cases remain open. |

### Work by area

The original audit classified **274 actions**. Of those, 38 identified gaps, 98 extended partially covered behavior, 126 needed verification, six were conditional and six were performance targets. The table preserves that baseline. The numbered tasks and the offline checklist track current evidence.

| Area | IDs | Actions | Gaps | Partial | Verify | Conditional | Target |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Survival and end-to-end gates](#survival-and-end-to-end-gates) | S01–S08 | 8 | 0 | 1 | 7 | 0 | 0 |
| [Login, networking and player identity](#login-networking-and-player-identity) | N01–N18 | 18 | 5 | 5 | 8 | 0 | 0 |
| [Game rules, configuration and operations](#game-rules-configuration-and-operations) | R01–R20 | 20 | 11 | 3 | 4 | 2 | 0 |
| [Saves, migration and durability](#saves-migration-and-durability) | D01–D15 | 15 | 0 | 2 | 13 | 0 | 0 |
| [Terrain, structures and dimensions](#terrain-structures-and-dimensions) | W01–W24 | 24 | 4 | 20 | 0 | 0 | 0 |
| [Chunks, lighting, time and environment](#chunks-lighting-time-and-environment) | C01–C13 | 13 | 0 | 5 | 8 | 0 | 0 |
| [Blocks, fluids, redstone and automation](#blocks-fluids-redstone-and-automation) | B01–B26 | 26 | 0 | 8 | 17 | 1 | 0 |
| [Farming and renewable resources](#farming-and-renewable-resources) | F01–F06 | 6 | 0 | 1 | 5 | 0 | 0 |
| [Inventory, items, recipes and trading](#inventory-items-recipes-and-trading) | I01–I17 | 17 | 2 | 2 | 12 | 1 | 0 |
| [Player movement, travel and vehicles](#player-movement-travel-and-vehicles) | P01–P14 | 14 | 0 | 5 | 9 | 0 | 0 |
| [Combat, health and death](#combat-health-and-death) | K01–K11 | 11 | 0 | 4 | 7 | 0 | 0 |
| [Enchantments, effects and brewing](#enchantments-effects-and-brewing) | E01–E12 | 12 | 0 | 6 | 6 | 0 | 0 |
| [Entity simulation, spawning and AI](#entity-simulation-spawning-and-ai) | M01–M40 | 40 | 6 | 21 | 13 | 0 | 0 |
| [Loot, advancement, statistics and feedback](#loot-advancement-statistics-and-feedback) | L01–L10 | 10 | 2 | 5 | 3 | 0 | 0 |
| [Commands, permissions and mapmaking](#commands-permissions-and-mapmaking) | A01–A19 | 19 | 7 | 5 | 6 | 1 | 0 |
| [Data packs and extensibility](#data-packs-and-extensibility) | X01–X09 | 9 | 1 | 3 | 4 | 1 | 0 |
| [Evidence, multiplayer and performance](#evidence-multiplayer-and-performance) | Q01–Q12 | 12 | 0 | 2 | 4 | 0 | 6 |

### Reading the list

* **Verified** means the named dedicated-server comparison passed on both architectures. See the linked reports for its scope. Browser check marks are personal and do not change the evidence.
* **Gap** marks a specific source limitation or observed mismatch. Some are scoped to one handler. Confirm the Java case before changing it.
* **Partial** marks a functioning path with narrower evidence or an approximation. **Verify** marks unresolved coverage. Neither label assumes a broken feature.
* **Conditional** marks a gated feature, context-dependent command or runtime-specific decision. **Target** marks a separate TV-box objective.
* **P0** gates a trusted save, complete playthrough or direct online deployment. **P1** covers common player, map and operator behavior. **P2** covers full breadth and edge cases. **P3** covers optional profiles and runtime choices. Priority is a recommended sequence, independent of status.

### Scope and completion

The [inventory builder](../tests/bam_parity_inventory.py) indexes **58,929 reference rows** across overlapping views of the same game. These include 37,840 states, 7,205 registry entries including the 59 rules, 10,282 server data files, 1,518 command roots and paths, 264 packets, 601 synced entries, 807 synced tags, 231 entity metadata declarations, 44 serializers, 64 entity events and 73 property names. Counts are for the supplied bundle and prepared reports. Generated rows are checks to perform, never a count of defects.

With the existing private reference environment, run `python3 -B tests/bam_parity_inventory.py` from the project root. Open `build/parity-779/parity.html` offline or filter `actions.csv` and `inventory.csv`. Keep generated files private. The builder checks the official bundle and inner server version. Its static scans find candidate routes by name. They do not execute every case. Re-audit classifications as code changes.

To include measured results, add `--components PATH` and `--harvest PATH`, pointing to successful runs of [the component probe](../tests/bam_components.py) and [the tool probe](../tests/bam_harvest.py). The builder verifies input hashes, ID coverage, comparison totals and native test results. It labels **39,649** reference rows **Partial** for these specific desktop checks. The empty hand counts as one of 40 choices. The item totals count 25,152 default values. Component totals additionally include 77 targeted cases. These sets overlap. No raw component data goes into the viewer. Without those options, the builder leaves those rows at **Verify**.

For each task, use disposable copies, identical seeds, enabled features, rules and inputs on both servers. Keep Java defaults and the matched playtest profile as separate runs. Record BAM commit, executable hash, Java version, normalized inputs, outputs, and a minimal failing case. Compare packets, underlying server state and saved state independently. Normalize only incidental IDs, wall-clock times and other demonstrably unrelated values. For randomness, collect independent Java and BAM samples, fix scoring before examining the candidate and reserve unseen holdouts. An overlapping range alone is weak evidence.

Mark an item complete with a reproducible passing comparison or a documented, justified scope decision. Include error cases, permissions, a second observer, unloaded chunks and save/restart when relevant. Keep regression tests and record any accepted deviation. No finite test set proves every possible seed, timing or custom pack.

## Survival and end-to-end gates

- [ ] S01 | P0 | Partial | The unmodified desktop client reached a working furnace from a fresh spawn and continued through diamond. Food, combat, death and recovery passed the controlled protocol course. Repeat those in the same unprepared world. See docs/settlement-779.md.
- [ ] S02 | P0 | Partial | The seed 5 player earned a diamond pick on the stock client, then reached the Nether, fortress, stronghold and Dragon with a Survival protocol client on ARM64. Credits and a stock return passed across cold saves. Repeat without seed assistance or checkpoint retries. Include enchanting, brewing, thrown Eyes and postgame. See docs/expedition-779.md.
- [ ] S03 | P0 | Partial | The two-viewer barrel course matched through simultaneous shifts, cursor recovery, disconnect, rejoin and restart. Repeat with ordinary players trading, fighting, sleeping and splitting dimensions. Reconcile XP, entities and respawn. See docs/storage-779.md.
- [ ] S04 | P0 | Partial | Both writer orders passed for selected player and world data plus distinct blocks and containers in all three dimensions on AMD64 and ARM64. Extend to shared files, late-game worlds and unloaded entities. See docs/exchange-779.md.
- [ ] S05 | P1 | Partial | All 46 guest and observer mode cases and 20 Hardcore observations matched, including death, Spectator respawn, rejoining, cold load and forced mode. Test teams, permissions and multiplayer transitions during death. See docs/mining-779.md.
- [ ] S06 | P1 | Partial | The four difficulty tests matched the sampled recovery and starvation thresholds, Hard death and 32 Hard-to-Peaceful mob outcomes. Compare regional difficulty, reinforcements, conversions and natural spawn rates. See docs/recovery-779.md.
- [ ] S07 | P1 | Partial | Run a fresh stock client plus a second observer for death, TNT, gaze, movement, sounds, lighting, UI and dimension changes. Capture what is rendered and heard alongside the packets.
- [ ] S08 | P1 | Partial | BAM completed two days, ten trips, an empty interval and a cold restart. All 17 comparable Java inventory samples matched. Actor visibility differed at 11. Test busy settlements with active AI and repeat uninterrupted. See docs/settlement-779.md.

## Login, networking and player identity

- [ ] N01 | P0 | Partial | Direct online login now checks a service profile before accepting an identity. The isolated handshake, test service outcomes and rejection paths pass. A real paid account, duplicate/reconnect and profile continuity still need verification. See docs/join-779.md.
- [ ] N02 | P0 | Partial | Java and native peers agreed on 12 handshakes and 120 bidirectional stream observations per architecture. Complete a real online client login, verify compression and profile continuity over the live service. See docs/join-779.md.
- [ ] N03 | P0 | Gap | Complete signed player chat and signed command handling, profile enforcement, session changes, acknowledgements, last-seen state, expiry, deletion and client trust indicators.
- [ ] N04 | P0 | Partial | Offline levels, capacity bypass, identity changes, whitelist reload, bans, kicks, revocation and restart matched 35 of 36 cases. The first expired-ban attempt differs. Test online identities and trusted forwarding separately. See docs/environment-779.md.
- [ ] N05 | P1 | Partial | Verified modern status counts, anonymous listings, contact, hide-online-players, enable-status, foreign-version pings and repeat requests. BAM keeps its own icon and MOTD. Test legacy ping, large samples and heartbeat reporting. See docs/join-779.md.
- [ ] N06 | P1 | Partial | Compared transfer handling, three incompatible versions, capacity, the 30 second login deadline and disconnection during configuration. Broaden cleanup checks for duplicate login and retried connections. See docs/join-779.md.
- [ ] N07 | P1 | Partial | Verified locale selection and listing changes during play. Compare chat visibility, skin flags, main hand, particle preferences, view changes and custom payload registration before and after login.
- [ ] N08 | P1 | Partial | Verified localized conduct text and acceptance, transfer intent, server session IDs, unsolicited cookie responses and reconnect. Test destination rules, requested cookies and re-entry. See docs/join-779.md.
- [ ] N09 | P1 | Partial | Compared one configured pack, explicit and derived IDs, hash, formatted prompt, all eight action codes, required declines in Configuration and Play, failed downloads and deferral. Cover stacked and removed packs and validate real client reloads. See docs/join-779.md.
- [ ] N10 | P1 | Partial | Compare all 34 synchronized registry groups, 807 tags, known-pack negotiation, omitted payloads, feature flags and references on first join and reload.
- [ ] N11 | P1 | Verify | Round-trip all 264 phase/direction packet entries with matching stock codecs. Verify real state transitions, bundles, ordering, optional fields and recipient sets for each.
- [ ] N12 | P1 | Partial | Measured heartbeat intervals and wrong or unanswered replies during Play and Configuration. Extend to latency reporting, tick boundaries, coalescing, teleports, reconnect races and keepalive behavior during heavy load.
- [ ] N13 | P1 | Verify | Exercise slow receivers, packet bursts, rate limits, bandwidth, chunk batch acknowledgements and backpressure. Ensure one stalled connection cannot delay another or reorder world edits.
- [ ] N14 | P1 | Verify | Validate malformed and truncated input rejection, length limits, compressed frame bounds, invalid registry references and cleanup with isolated defensive fixtures.
- [ ] N15 | P1 | Verify | Test player info and removal, listed and unlisted users, display names, latency changes, skins, titles, join/leave events, teams and spectator visibility.
- [ ] N16 | P2 | Verify | Compare system and disguised chat, whisper and team routing, filters, moderation integration, translations, selectors, rich text, hover and click actions, death and advancement broadcasts.
- [ ] N17 | P2 | Partial | The configured bug report link reached clients before known-pack negotiation. Exercise remaining links, reports, dialogs, custom click actions, pack-driven controls, pause menus and expired callbacks.
- [ ] N18 | P2 | Partial | Verify waypoint IDs and payload variants, teams, locator visibility, range, death, portal transitions and relog. Check the string-ID rejection in xb_proto/parity_packets.

## Game rules, configuration and operations

All 58 active rules now have typed read, write and persistence paths. The experimental cart slot keeps its position. [Rule comparisons](rules-779.md) cover default values, operator and guest packets, observed effects, stored settings and restart on AMD64 and ARM64. The three permission checks were also inspected in the supplied server. The difficulty and lock handlers accept a local single-player owner as an alternative to gamemaster permission. A dedicated server has no such owner. The rule editor uses gamemaster permission.

- [x] R01 | P1 | Verified | Checked player and command kills, XP, independent mob and entity switches, TNT hand and redstone ignition, disabled behavior, running fuse cancellation and chains. See docs/rules-779.md and docs/survival-779.md.
- [x] R02 | P1 | Verified | Independent block, mob and TNT explosion drop-decay settings were saved, reloaded and exercised with end crystals, creepers and primed TNT. See docs/rules-779.md.
- [x] R03 | P1 | Verified | Tested limited crafting in both player grids, edit limits for fill, clone and biome changes, and snow accumulation at four caps after a restart. See docs/rules-779.md and docs/survival-779.md.
- [ ] R04 | P1 | Partial | Compare every rule's name, default, type, bounds, list, autocomplete, read, write, feedback, enforcement and restart. Reconcile GameRules.all_names with the typed getters and enabled registry.
- [x] R05 | P1 | Verified | Checked disabled Nether entry, return travel, both configurable portal delays and zero delay. Tested pearl survival and removal on death for the respawning owner and a second client. See docs/survival-779.md.
- [x] R06 | P1 | Verified | Reduced debug login and live events passed. Verified movement and Elytra corrections plus the spectator generation rule with two clients. Pending chunk withdrawals differ. See docs/movement-779.md.
- [x] R07 | P1 | Verified | Command-block output and execution switches, conditional and automatic chains, nested forks, exact limit boundaries and translated setblock feedback passed. See docs/commands-779.md.
- [x] R08 | P1 | Verified | Compared death forgiveness on three species, universal anger against a bystander, village occupancy, raid omen expiry and cancellation, and Warden spawning, shared warnings and cooldown after restart. See docs/environment-779.md.
- [x] R09 | P1 | Verified | Verified water and lava conversion with both settings. Compared vine growth, projectile damage, four target strengths and Wither event recipients and positions in two dimensions. See docs/environment-779.md.
- [x] R10 | P1 | Verified | Compared set_game_rule, change_difficulty and lock_difficulty across guest, operator, second observer, repeated values, invalid values and saved lock. See docs/rules-779.md.
- [ ] R11 | P3 | Conditional | Gate max_minecart_speed and the improved cart rules with the appropriate feature set. Test both profiles before enabling any defaults.
- [ ] R12 | P1 | Partial | The configuration merge recognizes 33 of 73 reference names, including forced mode and Hardcore. Trace the other 40 through indirect handling or add them. Check validation, defaults, overrides, reload and behavior. See docs/join-779.md.
- [ ] R13 | P1 | Partial | Match first-run dedicated defaults, level name, hashed text seeds, generator settings, structure generation and world presets. The config parser currently accepts only flat and normal families.
- [ ] R14 | P1 | Partial | Forced mode and Hardcore passed in the test profile. Compare the accepted view and simulation ranges, tracking percentage, maximum world size, spawn protection, difficulty and idle changes. BAM caps configured view at 16.
- [ ] R15 | P1 | Partial | A configurable empty timeout now pauses, saves and resumes. The 67-second absence advanced 1,201 ticks on Java and 1,199 on the TV box including connection time. Cover manual save controls during pause, synchronous writes, compression and the watchdog. See docs/idle-mining-779.md.
- [ ] R16 | P1 | Verify | Exercise console input, OP notifications, RCON permissions, responses and broadcast settings, query availability, legacy ping, logs, IP privacy, idle timeout and rate limits.
- [ ] R17 | P2 | Gap | Match management service configuration, authentication, TLS, allowed origins and lifecycle. Check each of the 69 incoming and 21 outgoing method names for availability, schema and result.
- [ ] R18 | P2 | Verify | Verify operator and function permission levels, permission predicates, per-world access stores and offline account migration decisions across every command source.
- [ ] R19 | P2 | Verify | Compare first launch, supported command-line switches, help, EULA handling, version, console exits, world upgrades, safe mode, pack failures, diagnostic output and crash-report content.
- [ ] R20 | P3 | Conditional | Document how JVM-only profiling, JFR, JMX, native transport selection and Java launch flags map to BAM observability or remain intentional platform differences. Keep those separate from gameplay.

## Saves, migration and durability

Current paths include [Anvil](../engine/pkg/xb_anvil/), the [persistence bridge](../engine/pkg/xb_server/persistence_bridge.blood) and [region writer](../engine/pkg/xb_server/save_workers.blood). A successful BAM restart covers only one direction.

- [ ] D01 | P0 | Partial | Seed, version, spawn, packs, dimension definitions and difficulty changes survived both writer orders. Compare remaining metadata, world identity, time, weather, borders and preset overrides. See docs/exchange-779.md.
- [ ] D02 | P0 | Partial | The startup reader now classifies partial Java chunks before parallel generation and carries structure records through loading. Check negative heights, palette boundaries, all biome and light data, heightmaps, inhabited time, blending, carving and postprocessing.
- [ ] D03 | P0 | Partial | A chest and copied barrels persisted through edits and reload. Exercise every block entity, nested items, loot seeds, names, removed components and unknown fields through Java as well. See docs/commands-779.md and docs/exchange-779.md.
- [ ] D04 | P0 | Partial | Full equipped and hotbar slots, selected item, Ender chest, health, food, XP, Speed, position, rotation, spawn and Creative flight passed the exchange. Expand to attribute modifiers, effects, death location and vehicles. See docs/exchange-779.md.
- [ ] D05 | P0 | Partial | Retained the identity and selected saved fields of one tagged cow in both writer orders. Check passengers, leashes, owners, targets, memories, trades, equipment, drop chances, age, timers and sleep.
- [ ] D06 | P0 | Partial | Distinct destination markers and barrel edits survived three dimensions and both writer orders. Check cross-region actors, independently saved entities, POI data, portal transfers and unload/reload. Assert zero duplicate or lost IDs. See docs/exchange-779.md.
- [ ] D07 | P0 | Partial | Both targets matched the cold restart schedule for seven blocks, two fluids, equal-time order and warnings in all dimensions. The composter has a native double-wake check. Extend to other devices and priority combinations. See docs/environment-779.md.
- [ ] D08 | P0 | Partial | Four-region edits matched 13 observations through unloads, saves and two restarts. Desktop settlement inventories remained stable across 22 samples. Exercise longer multi-viewer churn and deterministic interruption of live storage writes. See docs/storage-779.md and docs/settlement-779.md.
- [ ] D09 | P0 | Partial | The disk simulator now covers stale work, low space, substitutions and crash recovery. Keep testing real process interruption, locks, damaged worlds, overflow files, reporting and mixed-store recovery. See docs/storage-779.md.
- [ ] D10 | P1 | Verify | Check gzip, zlib, raw and LZ4 interoperability, oversized external chunks, sector reuse, holes, negative region addresses and compression settings.
- [ ] D11 | P1 | Verify | Preserve per-player statistics, recipe book, advancement criteria and timestamps, scoreboards, teams, boss bars, command storage, maps and counters.
- [ ] D12 | P1 | Partial | Java reopened the ARM64 active and completed Dragon fight records. Named loot draws persisted. Broaden coverage to raids, forced chunks, clocks, spawn timers, events, additional gateways, structures and other dimension data. See docs/expedition-779.md.
- [ ] D13 | P1 | Verify | Check missing, additional and unknown NBT tags, future-version rejection, downgrade protection, old layout migration, and explicit handling of data versions requiring conversion.
- [ ] D14 | P1 | Partial | Test generators and saves made before the tree and floating-plant repairs. Avoid rewriting player-built geometry, protected edits or partially generated neighbors.
- [ ] D15 | P2 | Verify | Repeat supported older Java world upgrades, chunk retrogen and mixed-version seam cases against official upgrades. Publish the tested import and rollback boundaries.

## Terrain, structures and dimensions

Use [the broad audit](worldgen-parity.md), [five Java repeats](holdout-779.md), [B and C](scheduler-779.md) and [seed A](seed-a-779.md) separately. They use different releases, samples and histories. Fixed-order replay diagnoses algorithms. Independent delivery measures what a player receives.

- [ ] W01 | P1 | Gap | Recheck A fixed and jagged peaks. In the last paired report the means were 0.03320% and 0.37140% against Java maxima of 0.03302% and 0.34553%. Trace the first divergence in the 1,066 and 16,577 unanimous-Java cells.
- [ ] W02 | P1 | Gap | Retest B bamboo and pine taiga, C ocean and peaks together on the latest build. The previous scheduler put only 1, 1, 2 and 1 of five pairings inside the bands. Preserve control windows and track regressions.
- [ ] W03 | P1 | Gap | Isolate Nether basalt delta differences, lava edges, blackstone, exposed surfaces and overlapping features. Compare by height slice and feature owner, including the older 60,950 versus 32,261 differing-state example.
- [ ] W04 | P1 | Partial | Compare unseen signed seeds and extremes in all dimensions. Repeat Java and BAM independently at view 8 with at least five fresh worlds each. Report paired distributions by site, stable mismatches, exact chunks, heights and biome volumes.
- [ ] W05 | P1 | Partial | Vary spawn, teleport, walking, flight, reverse traversal, chunk borders, partial reloads, two viewers and one through four workers. Record decoration admission, random draws and writes to neighboring chunks.
- [ ] W06 | P1 | Partial | Verify seed mixing, random source splits, density graphs, interpolation, surface noise and floating-point decisions on both CPUs. Locate the first differing stage before comparing decorated output.
- [ ] W07 | P1 | Partial | Test biome sampling across vertical quart boundaries, climate ties, underground transitions, large coordinates, Void and the End islands. Verify network and saved palette remapping.
- [ ] W08 | P1 | Partial | Compare base stone, bedrock floor and roof patterns, deepslate, caves, canyons, aquifers, ore veins, lava levels and dry pockets before fluids tick.
- [ ] W09 | P1 | Partial | Test individual ore placements, height and rarity, exposure discard, veins crossing chunk edges, replacement tags, gravel, clay, geodes, fossils and springs.
- [ ] W10 | P1 | Partial | Check surfaces and erosion in mountains, ice, deep snow, beaches, wetlands, badlands, rivers, caves and every biome transition including frozen oceans and icebergs.
- [ ] W11 | P1 | Partial | Regress large jungle and spruce crowns, bamboo, sapling growth and all tree types. Compare root, trunk, branching, vines, leaf distance, decay and canopy continuity after a neighbor unload and restart.
- [ ] W12 | P1 | Partial | Compare plants, litter, wildflowers, bushes, mushrooms, ground cover, aquatic plants, flowers, cactus and hanging vegetation. Check survival after terrain changes and overlaps with trees, water and structure writes.
- [ ] W13 | P1 | Partial | Audit all 299 placed features and 261 feature resources, conditions, modifiers, ordering, biome filters and palette writes. Include cave vegetation, sculk, dripstone, underwater and sulfur features.
- [ ] W14 | P1 | Partial | Verify structure spacing, separation, exclusion zones, rings, salts, biome checks, height projection, bounding boxes and references for each of 52 structure definitions and 21 structure sets.
- [ ] W15 | P1 | Partial | Validate village layout by biome, roads, foundations, farms, processors, villagers, POIs, cats, golems and loot. Recheck the reported ocean house fragment near block 857,450 on seed 34 with fresh and partially saved neighbors.
- [ ] W16 | P1 | Partial | Compare stronghold placement, paths, orientation, portal rooms, eyes, stair links and overlapping mineshafts. Include the two saved-reference histories at seed 34 chunk 88,-104.
- [ ] W17 | P1 | Partial | Compare outposts, mansions, ancient cities, trial chambers and trail ruins. Include jigsaw priorities, pool fallback, processors, liquid settings, protected blocks, spawners and archaeology.
- [ ] W18 | P1 | Partial | Compare ocean monuments, shipwreck variants, ocean ruins, buried treasure, desert and jungle temples, swamp huts, igloos, dungeons, wells and ruined portals. Check functional traps and block-entity contents.
- [ ] W19 | P1 | Partial | Compare Nether fortresses, bastions, fossils and portals across biomes. Check bridge joins, connectors, chests, lava, mobs, spawning bounds and spawners.
- [ ] W20 | P1 | Partial | Verify End islands, pillars, crystals, cages, arrival platform, cities, ships, shulkers, elytra frames, chorus, gateways and central return fountain.
- [ ] W21 | P2 | Partial | Round-trip 1,511 structure templates, rotations, mirrors, entity transforms, jigsaws, integrity, processors, template overrides and placement commands. Diff contents separately from geometry.
- [ ] W22 | P1 | Partial | Check spawn search, spawn radius, bonus chest options, safe standing positions and dimension-specific spawn placement for hazardous, ocean, high and flat worlds.
- [ ] W23 | P2 | Gap | Add or reconcile configurable flat layers, large biomes, amplified, single-biome, structure toggles and other version-enabled presets. Reject invalid settings without silently selecting normal terrain.
- [ ] W24 | P2 | Partial | Generalize the three-world context in xb_server/dim_context to pack-defined dimensions where the reference supports them. Test custom heights, coordinate scale, clocks, weather, generator and registry round trips.

## Chunks, lighting, time and environment

- [ ] C01 | P1 | Partial | Compare ticket sources, simulation versus view boundaries, entity-ticking thresholds, spawn, forced, portal, pearl, spectator and temporary tickets, and unload grace periods with multiple viewers.
- [ ] C02 | P1 | Partial | Verify chunk availability order, server load status, batch size, priority changes, cancellation, stale completions, center and radius updates, reconnect and forget packets across teleports.
- [ ] C03 | P1 | Verify | Move two players between dimensions at the same coordinates. Check independent entities, blocks, weather, sounds, redstone and active work. Test identical chunk keys and queued replies.
- [ ] C04 | P1 | Partial | The multi-chunk bulk edit test compares both light channels at 6,200 positions per step through restart. Extend it to fast flight, neighbor arrival, weather and night. Keep the [river skylight fix](preview.md#world-and-client-checks) near -1431,119,781.
- [ ] C05 | P1 | Partial | Verify shafts, cave mouths, roofs, height changes, transparent and directional blocks, attenuation in water, tinted glass, bottom and top sections and opaque-to-air transitions.
- [ ] C06 | P1 | Partial | Test overlapping light sources, moving pistons, large edits, TNT chains, fire and lava at chunk seams. Verify removal and relighting reach every viewer and persist correctly.
- [ ] C07 | P1 | Verify | Check non-skylit dimensions, empty light masks, cached light reuse, old-world repair, dynamic updates and ordering relative to chunks and block-entity packets.
- [ ] C08 | P1 | Verify | Trace tick ordering for blocks, fluids, entities, block entities, raids, weather, packets, scheduled functions, tasks and saves. Compare priority ties and work deferred by budgets.
- [ ] C09 | P1 | Verify | Test random tick selection and speed including zero, section activation, light levels, crop growth, fire, weather, copper, ice, leaves and nether spread.
- [ ] C10 | P1 | Verify | Compare time of day, day count, moon, rain, thunder, snow layers, freezing, lightning rods, strikes and transformations. Check time and weather commands and sleep transitions.
- [ ] C11 | P1 | Verify | Match world clocks, timelines and environment attributes, dimension-specific sky and fog values sent to clients, biome temperature, weather overrides and local difficulty.
- [ ] C12 | P1 | Verify | Check dynamic border interpolation, warning packets, damage buffer, coordinate clamping, portal effects, entity collision and persistence.
- [ ] C13 | P2 | Partial | Empty-server timing, disabled delays, status pings and reconnects are covered. Blood tests include manual freeze, step and sprint. Compare rate changes and watchdog interaction across deaths, effects, menus and redstone. See docs/idle-mining-779.md.

## Blocks, fluids, redstone and automation

Use [the registry and interaction harness](../tests/compat/README.md#complete-registry-and-interaction-tests) as a starting point. Earlier 2,979 placement cases sampled interactions. Full state coverage needs transitions and observable results as well as IDs.

- [ ] B01 | P1 | Partial | For all 1,311 blocks and 37,840 states verify canonical IDs, default properties, rotations, mirrors, tags and state transformations across commands, saves and packets.
- [ ] B02 | P1 | Partial | Compare placement by hand, face, hit position, yaw, sneak, replacement, waterlogging, player collision, support, height restriction, reach, game mode and prediction acknowledgement.
- [ ] B03 | P1 | Partial | Compare outline, collision, occlusion, support faces, pathfinding, ray selection, friction, speed, bounce, fall damage, climbing and contextual shapes for entities, players and held items.
- [ ] B04 | P1 | Partial | All 1,513,600 speed and eligibility pairs matched on the desktop. Both builds passed 60 break and 20 ore checks. The new packet-order checks cover stone, dirt, single and rapid torch breaks, cancellation and bedrock. Test competing miners, unloads, permission changes and stale cracks. See docs/idle-mining-779.md.
- [ ] B05 | P1 | Partial | Setblock and fill now connect fences, walls, glass panes and bars. Verified 26 cases including explicit states and changes to adjacent blocks. Extend placement, survival, recursion, drops and tick order to doors, beds, tall plants, stairs, scaffolding and hanging blocks.
- [ ] B06 | P1 | Partial | Test 49 block-entity types through placement, NBT, chunk initial data, live updates, interaction, comparator output, break, move where legal and save. Expand the update-tag subset in blocks_state_sync as necessary.
- [ ] B07 | P1 | Partial | Regress TNT and creeper crater visibility in all dimensions with two viewers. Test simultaneous unrelated edits, redstone and projectile ignition, fire, water, fuse reload, large chains, TNT carts and disabled griefing.
- [ ] B08 | P1 | Verify | Compare blast exposure through partial shields, resistance, drops and decay, fire, velocity, health, attribution and particles for explosives, beds, anchors, crystals, fireballs, wind and other sources.
- [ ] B09 | P1 | Partial | Diff water and lava source formation, flow levels, delays, slopes, source removal, waterlogging, Nether speed, contact products and fluid pushes tick by tick, including unloaded borders.
- [ ] B10 | P1 | Verify | Check bubble columns, kelp, aquatic plants, buckets and dispensers, renewable sources, cauldrons, powder snow, wet sponges, ultrawarm evaporation, ice and dripstone transfer.
- [ ] B11 | P1 | Verify | Trace falling sand, gravel, concrete, anvils, dragon eggs, scaffolding and pointed dripstone. Check damage, landing order, portals, item fallback, block-entity data and interruption.
- [ ] B12 | P1 | Verify | Compare flammability, spread, extinguishing, campfires, soul fire, lava ignition, burning times and dimension effects. Include rain, random ticks and spread rules.
- [ ] B13 | P1 | Verify | Run mirrored dust circuits in every orientation. Trace strong and weak power, connections, update order, quasi-connectivity, suppression, pulses and chunk seams.
- [ ] B14 | P1 | Verify | Compare torches and burnout, repeaters, locks, comparators, subtraction, observers, bulbs, lamps, buttons, levers, daylight detectors, targets, trapped chests, plates and tripwires.
- [ ] B15 | P1 | Partial | Verify piston push limits, adhesion, immovable states, short pulses, sticky release, simultaneous block events, moving collisions and entity displacement. Inspect the support approximation in xb_redstone/piston.
- [ ] B16 | P1 | Verify | Test hopper pull/push order, cooldowns, lock, side slots, stacked containers, item entities, carts, chunks at simulation boundary, overflow and throughput across reload.
- [ ] B17 | P1 | Verify | Run all 27 dispense behavior resources, dropper versus dispenser selection, direction, failure, remainder items, equipment, placement, ignition, fluids and projectile origins.
- [ ] B18 | P1 | Verify | Compare crafter slot selection, disabled slots, recipe matching, redstone delay, output insertion, byproducts, pulse chains and full receivers.
- [ ] B19 | P1 | Verify | Compare rail placement, slopes, junctions, redstone propagation, detector comparators, activator interactions, minecart ejection and TNT ignition.
- [ ] B20 | P1 | Partial | Direct shrieks, shared cooldown, repeated warnings, disabled summoning, darkness, Warden count and warning persistence passed. Compare all 61 game events, occlusion, vibration timing, calibrated sensors, sculk spread, catalysts and XP diversion.
- [ ] B21 | P2 | Verify | Exercise note blocks, instruments, heads, jukebox contents and menu, record playback state, sound range, comparator behavior and game events.
- [ ] B22 | P2 | Verify | Verify oxidation, waxing, scraping, lightning cleaning, copper grates, lamps, doors, chests, golem statues, shelves, chiseled bookshelves and decorative pots.
- [ ] B23 | P2 | Verify | Check potent sulfur, sulfur and cinnabar families, poplar variants, new plants, colored cushions and every newly registered state with specialized collision or use.
- [ ] B24 | P2 | Partial | Beacon pulse range now uses the whole block, strict overlap and the active dimension height. Exercise beacons, conduits, respawn anchors, turtle eggs, frogspawn, sniffer eggs, creaking hearts, beehives, nests, bells, brushable blocks, vaults and trial spawners through full lifecycles.
- [ ] B25 | P2 | Verify | Recreate farms and technical contraptions with repeatable input traces. Measure exact event order, accepted quirks, outputs per game tick and restart stability.
- [ ] B26 | P3 | Conditional | Compare the built-in redstone experiment when explicitly enabled. Leave the ordinary redstone baseline independent.

## Farming and renewable resources

- [ ] F01 | P1 | Partial | One irrigated wheat plant reached maturity on both servers. Compare growth distributions, hydration, trampling, light, pollination, crowding, Fortune yields, nether wart, torchflower and pitcher crops. See docs/settlement-779.md.
- [ ] F02 | P1 | Verify | Check saplings, multi-sapling trees, mushrooms, fungi, azaleas, bamboo, cactus, sugar cane, stems, fruit, kelp, vines, flowers, berries and moss under growth and fertilizer.
- [ ] F03 | P1 | Verify | Compare fertilizer consumption, failed growth, grass spread and decay, nylium, mycelium, coral survival, composter probabilities, bees, honey harvest and campfire smoke.
- [ ] F04 | P1 | Partial | Compare feeding, item temptation, breeding, age, growth locks, genetics, cooldowns, parent tracking, dyes, shearing, milking, eggs, tame inheritance and offspring persistence.
- [ ] F05 | P2 | Verify | Compare villager farms, crop sharing, mob griefing, iron farms, raid farms, portal farms, spawn platforms, spawner rooms and AFK distances. Separate behavioral errors from throughput effects.
- [ ] F06 | P2 | Verify | Verify fishing cast, hook, open-water test, weather, lure timing, treasure and junk, bite, reel, entity pull, durability, XP and disconnected owners.

## Inventory, items, recipes and trading

- [ ] I01 | P0 | Partial | All 39 click checks and 28 pickup and grant observations matched. Covered selected and offhand priority, storage and restart. The inventory drop course also checks Creative throws through another player’s pickup, stack counts and tool damage. Extend to damaged stacks in every workstation, open-container pickups and simultaneous death. See docs/storage-779.md and docs/recovery-779.md.
- [ ] I02 | P0 | Partial | All 22 prediction and revision observations plus 22 shared-storage observations matched. Test long latency, workstation corrections, interrupted drags and death during concurrent edits. See docs/storage-779.md.
- [ ] I03 | P1 | Partial | Sampled pickups and overflows pass, with native checks at stack limits 16, 64 and 99. All 1,686 items contributed 25,152 default Java component values. Check cooldowns, use time, damage, repairs, equipment, remainders, loot and persistence. See docs/recovery-779.md.
- [ ] I04 | P1 | Partial | Food container returns use the full item template with count and component patches. Native round trips matched 25,229 values across all 123 component IDs. Sampled custom tools and fuels now pass in play. Test imported and malformed items, arbitrary predicates and component changes. See docs/recipes-779.md and docs/mining-779.md.
- [ ] I05 | P1 | Partial | Exercise every one of 26 menu types plus player inventory. Compare slot indices, property data, opening titles, reach, permissions, recipe inputs, results and close behavior.
- [ ] I06 | P1 | Verify | Compare all 2,107 recipe resources across serializers, special recipes, shaped and mirrored layouts, tags, invalid grids, remainders, copying components and output counts.
- [ ] I07 | P1 | Partial | The full Java catalog matched byte for byte. Knowledge books, repeat clicks, maximum batches, ghost previews, highlights and saved settings matched in the tested menus. Verify every recipe, missing room, remainders, data-pack reloads and custom displays. See docs/recipes-779.md.
- [ ] I08 | P1 | Partial | The furnace, smoker and blast furnace courses matched all 190 checks including wet sponges, fuel speed, invalid inputs and cold restart. Cover campfires, automated transfers, fractional XP distributions and long interrupted cooks. See docs/mining-779.md.
- [ ] I09 | P1 | Partial | A two-viewer barrel matched through forced removal, disconnect and restart. Cover double chests, obstruction, trapped chests, shulkers, nesting restrictions, ender chests, vehicle inventories and shelves. See docs/storage-779.md.
- [ ] I10 | P1 | Partial | Connection loss now drops inputs and the cursor from crafting tables, personal grids, stonecutters, anvils, grindstones and enchanting tables. Result previews stay excluded. Compare crafting table, stonecutter, smithing transformations and trims, anvil costs and prior work, custom names, grindstone XP, curse preservation and recipe output preview.
- [ ] I11 | P1 | Partial | Two-player merchant selection, prices after a hit, payment order, shift purchases, full inventory, stock limits, disconnect drops and restart checked in docs/market-779.md. Extend to cure discounts, demand over repeated restocks, item predicates, variants and all randomized trade outcomes.
- [ ] I12 | P1 | Verify | Check enchanted books, bundles, selected bundle slots, nested storage weight, component-sensitive stacking, decorated shields, banners, dyed gear, fireworks and tipped arrows.
- [ ] I13 | P1 | Verify | Compare writable and signed books, lecterns, page limits, text filtering, sign editing on both sides, waxing, dye, glowing text, command permissions and concurrent editors.
- [ ] I14 | P2 | Verify | Check cartography scaling, locking, copying, map IDs, pixels, exploration targets, banners, frames, markers, tracking players and dimension-specific display.
- [ ] I15 | P2 | Verify | Verify loom, banner layers, shield patterns, dye recipes, trims, pottery sherds, decorated pots, armor stands, paintings, item frames, glow frames and persistence of displayed items.
- [ ] I16 | P2 | Verify | Check bucketed entities, spawn eggs with components, leads, name tags, horns, compasses, recovery and lodestone tracking, clocks, brush progress, spyglass and special right-click interactions.
- [ ] I17 | P3 | Conditional | Exercise villager trade rebalance with its pack enabled, then restore vanilla offers and confirm both worlds keep their intended feature state.

## Player movement, travel and vehicles

- [ ] P01 | P1 | Partial | Compare server-accepted positions and corrections at 20 Hz for walking, acceleration, step height, slopes, sprint, crouch, jump, crawling, transitions and rapid input toggles under latency.
- [ ] P02 | P1 | Partial | Measure eye height, bounding boxes, block and entity reach, pose changes, suffocation, climbing, swimming, fluid currents, bubbles, powder snow, cobwebs, honey, slime and scaffolding.
- [ ] P03 | P1 | Partial | Eight-block obsidian and slime landings include the final descent. Shift suppresses the slime statistic. Compare fall distance accumulation and resets on teleport, land, bounce, water, vines, hay, beds, mount, dismount, glide and dimension changes.
- [ ] P04 | P1 | Partial | Compared Elytra start, pose, wear, landing, unequip, broken gear and speed corrections. Check fireworks, riptide, wind launches, knockback, collision damage and flight permissions. See docs/movement-779.md.
- [ ] P05 | P1 | Partial | Regress sprint and speed sticking across use, hit, food threshold, equipment swaps, overlapping modifiers, death, teleport, reconnect and rule changes. Diff client FOV and server attributes.
- [ ] P06 | P1 | Partial | Consumption adds full saturation before applying the updated hunger cap. Food depletion, fractional healing, starvation and Peaceful recovery matched Java, including 21 decoded health packets. Extend to swimming, drowning, freezing, fire immunity, interrupted eating and cake. See docs/recovery-779.md.
- [ ] P07 | P1 | Verify | Exercise beds, obstructed respawn, anchor charges, explosions in wrong dimensions, safe exit, sleep restrictions, percentage calculations, phantoms and multiplayer night skip.
- [ ] P08 | P1 | Partial | Test Nether portal shapes, ignition, orientation, search and creation, coordinate scaling, cooldowns, border clamping, destroyed frames, linked return and stale indexes.
- [ ] P09 | P1 | Partial | Nine placed Eyes, End arrival and first credits matched the Java replay. Verify portal recreation, gateway travel, beds and anchors, pearl and chorus travel, passengers and item transfers. See docs/expedition-779.md.
- [ ] P10 | P1 | Verify | Simultaneously transfer players and vehicles with active effects, mounts, leashes and open containers. Test logout mid-transfer, missing destinations and recovery from failed loads.
- [ ] P11 | P1 | Verify | Compare all boat, raft and chest variants, paddles, water and ice speeds, bubble columns, collision, drops, inventory, two riders, dismount safety and authority changes.
- [ ] P12 | P1 | Verify | Compare carts on powered and normal rails, push, coupling interactions, collisions, slopes, braking, fluids, furnace fuel, storage, hopper, TNT, spawner and command variants.
- [ ] P13 | P1 | Verify | Compare horse family, pigs, striders, camels, nautiluses and happy ghasts for equipment, steering, speed, jump or dash, passengers, boost, breathing and dismount.
- [ ] P14 | P2 | Partial | Guest checks matched for Adventure break and place predicates, Spectator inspection and protected inventory. Test camera target selection, Spectator travel, Creative flight and mode changes while mounted or gliding. See docs/recipes-779.md.

## Combat, health and death

- [ ] K01 | P1 | Partial | Compare PvE and PvP melee reach, sight, cooldown, attack speed, critical hits, sweeping, sprint knockback, exhaustion, friendly fire, invulnerability frames and simultaneous attacks.
- [ ] K02 | P1 | Partial | All 51 basic typed hits, selected damage switches, contact hazards, iron chestplate wear and mitigation matched. Continue with shield arc, disable and cooldown, toughness, caps, absorption, resistance and ordered protection modifiers. See docs/survival-779.md.
- [ ] K03 | P1 | Verify | Check axes, mace smash, spears and mounted attacks, kinetic damage, lunge, distance and velocity gates, weapon-specific animation, enchants, exhaustion and miss behavior.
- [ ] K04 | P1 | Partial | Compare bow and crossbow draw, charge storage, multishot, piercing, arrows and fireworks. Measure spread distributions, flight drag, hitboxes, pickup, deflection, flame and source attribution.
- [ ] K05 | P1 | Verify | Compare trident handling, loyalty, channeling, riptide, impaling, water, void, owner death, portal crossing and unload. Check pickup restrictions and item identity.
- [ ] K06 | P1 | Verify | Exercise snowballs, eggs, ice balls, fireballs, spit, pearls, wind charges, shulker bullets, wither skulls, potions and experience bottles. Verify launches from players, mobs and dispensers.
- [ ] K07 | P1 | Partial | Verify damage indicators, hurt event order, hit direction, animation, knockback and health updates to the victim, attacker and third-party observers. Include nonlethal TNT and chained hits.
- [ ] K08 | P1 | Partial | Extend the cow and pig 20-tick death checks to melee, natural deaths, projectiles, void, summons, transformations, slimes, magma cubes and bosses. Check species-specific timing and immediate nonliving removal.
- [ ] K09 | P1 | Partial | Death-screen reconnects now exercise Survival and Hardcore. A separate course checks cursor and grid drops, a vanishing sword, recovered XP and a second restart. Extend to totems, death protection, attribution, messages, drop order, kill credit and cross-world deaths. See docs/recovery-779.md.
- [ ] K10 | P1 | Partial | Ground item routing matched 13 layouts and two-player probes observed immediate ore XP. Verify drop scatter, merging, delays, ownership, despawn, fire and blast resistance, XP merging, Mending order and rounding. See docs/mining-779.md and docs/recovery-779.md.
- [ ] K11 | P2 | Verify | Compare team collision, crowding, knockback resistance, pushing, cramming damage, passenger ejection and deaths in multiple dimensions.

## Enchantments, effects and brewing

The [paired checks](preview.md#enchanting-and-brewing-checks) passed 84,118 selection and compatibility cases plus 4,854 brewing cases per CPU. Selection, mixing and runtime effects need separate sign-off.

- [ ] E01 | P1 | Partial | Preserve all 43 enchantment pair and applicability checks. Compare real table UI, seed progression, bookshelf line of sight, lapis, XP use, rerolls and persistence after taking the result.
- [ ] E02 | P1 | Verify | Exercise every enchantment effect component and provider in the server loop. Compare conditions, level scaling, equipment slots, stacking, random draws and cleanup on item removal or death.
- [ ] E03 | P1 | Partial | Break tests covered speed, Silk Touch, Fortune and a damaged pick with Mending. Check random distributions, Looting, Luck, Lure, Unbreaking, competing repairs, reeling, kills and armor wear. See docs/mining-779.md.
- [ ] E04 | P1 | Verify | Test offensive, projectile, spear, mace and trident enchantments at all legal levels. Compare damage, acceleration, secondary effects, ammo, cooldown, durability and mutually exclusive combinations.
- [ ] E05 | P1 | Verify | Compare protection variants, thorns, feather falling, respiration, aqua affinity, depth strider, frost walker, soul speed, swift sneak and curses in live movement and combat.
- [ ] E06 | P1 | Partial | Poison, Regeneration and Wither now use the low five amplifier bits for interval shifts. Verify all 41 effect definitions and 48 potions on players and mobs for amplifiers, hidden weaker effects, replacement, ambient flags, particles, icon state, expiry and attributes.
- [ ] E07 | P1 | Partial | Beacon speed and command speed differ by the ambient flag as in Java. Test delivery by drinking, splashing, clouds, arrows, food, beacon, conduit, commands and mob attacks. Measure distance scaling, cooldowns, duration rounding and cloud ownership.
- [ ] E08 | P1 | Partial | Regress finite and infinite effects through periodic refresh, milk, honey, death, totem, sleep, dimension change, logout and restart. Include effects expiring while a secondary effect is hidden.
- [ ] E09 | P1 | Partial | Compare poison, regeneration, wither, hunger, instant effects, undead inversion, immunity windows, resistance, health boost, absorption, fire resistance and water breathing with precise tick traces.
- [ ] E10 | P2 | Partial | Compared Raid Omen conversion, removal, expiry and advancement, plus darkness from a shrieker. Check trial omens, hero discounts, glowing, invisibility, dolphins, levitation, wind charged, weaving, oozing, infestation and other triggers.
- [ ] E11 | P1 | Partial | Verify brewing stand fuel, timing, multi-bottle changes, interrupted brewing, invalid recipes, hoppers, bottle remainders, screen sync, advancements and restart mid-brew.
- [ ] E12 | P2 | Verify | Test data-driven enchantment overrides, custom level providers, unsupported combinations from commands, stored books, loot-enchanted gear, merchant output and component serialization.

## Entity simulation, spawning and AI

Audit the live call paths in [mob_smp](../engine/pkg/xb_server/mob_smp.blood#L3839), [ambient](../engine/pkg/xb_mobs/ambient_store.blood#L169), [passive](../engine/pkg/xb_mobs/passive_store.blood#L197) and [hostile](../engine/pkg/xb_mobs/hostile_store.blood#L239) alongside [core behavior](../engine/pkg/xb_mobs/behaviors.blood) and server-side overrides. Several helper calls receive constant values. The [air-supply path](../engine/pkg/xb_server/mob_smp.blood#L709) also samples actual water and rain. A separate controller can compensate or double-apply an outcome. Instrument real ticks before replacing any path.

- [ ] M01 | P1 | Partial | For each of 163 entity types, classify spawnable, command-only, player, projectile, display or special. Compare spawn reasons, defaults, dimensions, hitboxes, attributes, sounds, metadata, interaction, removal and disk identity.
- [ ] M02 | P1 | Partial | Recheck every entity field, event and serializer with a stock client. Include delayed viewers, tracked range, late metadata, equipment and passengers, teleports and dimension exit during death.
- [ ] M03 | P1 | Partial | Compare movement threshold, quantization, rotation wrap, look limits, idle glances, last-seen target loss, baby eye heights, NoAI, sitting, climbing and mounted orientation. Verify walking paths remain independent.
- [ ] M04 | P1 | Partial | Compare natural and generation-time populations, pack sizes, group variants, spawn placement, heightmaps, block/fluid rules, light and biome tables. Repeat the 47/54 fresh and 53/54 saved-surface animal census with its fixtures.
- [ ] M05 | P1 | Verify | Measure category caps, eligible spawn chunks, distance exclusions, local caps, two-player overlap, persistent tags, despawn ranges and inactivity under all difficulties.
- [ ] M06 | P1 | Verify | Check patrols, traders, phantoms, village cats, golems, reinforcements, structure-specific spawns, spawners and trial spawners across restarts and rule changes.
- [ ] M07 | P1 | Partial | Test melee target choice, follow range, collision, stealth, disguise, armor, invisibility, line of sight, team relations, damage memory, retaliation, ally help, neutral anger and target switching.
- [ ] M08 | P1 | Partial | Measure first detection, first move, first swing and first damage separately. Revisit the switchback and new-wall course. Mean spawn-to-swing error reached 0.756 s despite all 28 route passes.
- [ ] M09 | P1 | Partial | Compare closed doors, gates, fences, trapdoors, long-range planning, swimming transitions, multiple widths, jumps, path hazards, moving obstacles, chunk boundaries, blocked and unreachable targets.
- [ ] M10 | P1 | Verify | Compare distant AI activation and throttling, stale path invalidation, goal priority and interruption, brain memories, sensors, cooldowns, riding, leashing and path resumption after unload.
- [ ] M11 | P1 | Partial | Zombies, husks, frostbites, drowned and zombie villagers. Test sun, baby jockeys, equipment, doors, conversion, reinforcements, aquatic weapon use, freezing and curing.
- [ ] M12 | P1 | Partial | Skeletons, strays, bogged, parched, wither skeletons and ranged pillagers. Compare cover, strafing, aim, draw and reload cycles, ammunition effects, melee switches and equipment loss.
- [ ] M13 | P1 | Partial | Creepers, spiders and cave spiders. Check fuse cancellation and manual ignition, charged drops, fear, climbing, leaps, daytime light thresholds, poison and wall-blocked attempts.
- [ ] M14 | P1 | Partial | Slimes, magma cubes and sulfur cubes. Test spawn constraints, size, jumping, contact, splitting, fire response and the 13 registered sulfur archetypes, including block interactions.
- [ ] M15 | P1 | Partial | Conversion now uses per-mob dimensions and timers for piglins, brutes and hoglins. Check equipment transfer, retreat, gold, anger, bartering, hunting and behavior after conversion.
- [ ] M16 | P1 | Partial | Ghasts, blazes and vexes. Separate the constant-input helper from the active flight controller. Repeatedly compare altitude, acquisition, projectile cadence, visibility, owner, water damage and charge interruption.
- [ ] M17 | P1 | Partial | Guardians and elder guardians. Compare swimming and flopping, beam obstruction, damage timing, thorns, mining fatigue, warning, target reset and home range.
- [ ] M18 | P1 | Partial | Dolphin moisture now uses water contact, exposed rain and the live Moistness tag. Compared dry and wet axolotls, NoAI recovery, submerged turtles and low-air dolphins. Check play-dead, hunting, dolphin flopping, treasure, oxygen modifiers and assistance.
- [ ] M19 | P1 | Gap | Correct turtle sand and home-beach inputs. Verify homing, mating, digging interruption, egg placement, trampling, hatching and scute drops on sand versus non-sand.
- [ ] M20 | P2 | Partial | Cover cod, salmon, tropical and puffer fish, schooling, panic, puff and poison, bucket variants, squid, glow squid and water navigation around currents and obstacles.
- [ ] M21 | P1 | Partial | A villager fled a hit and another took the farmer job at a composter. See docs/market-779.md. Compare all professions for bed and workstation conflicts, relocation, work, restock, sleep, bells, gathering, panic timing and persisted schedules.
- [ ] M22 | P1 | Partial | Replace village proximity approximations where they change outcomes. Diff village boundaries, POI tickets, food, farming, breeding, baby play, gossip, reputation, healing, defense and iron golem spawn attempts.
- [ ] M23 | P1 | Verify | Raids. Compare omen entry, center selection, waves, captains, patrol leaders, reinforcements, evokers, fangs, ravagers, witches, vindicators, victory, defeat, bars, rewards and restart.
- [ ] M24 | P1 | Verify | Trial chambers. Compare concurrent participants, spawn scaling, ominous transitions, potions, rewards, vault eligibility, key consumption, ejection, cooldown and saved player histories.
- [ ] M25 | P1 | Gap | Trace breeze and creaking helpers receiving fixed coordinates or visibility. Check movement and wind interactions, gaze, heart binding, activation, damage feedback, resin and daytime removal.
- [ ] M26 | P1 | Partial | Verified the escalation and summoning sequence including a restart. Test Warden vibration, sniffing, anger, digging, sonic boom, melee, cooldowns, catalysts and despawn. See docs/environment-779.md.
- [ ] M27 | P1 | Verify | Endermen, endermites and shulkers. Compare gaze, pumpkin and anger, block carry, teleport, shell opening, attachment, duplication, homing bullets, levitation and water response.
- [ ] M28 | P1 | Partial | The ARM64 player defeated one Dragon with neck strikes against crystal healing. Confirm flight graph, turning part boxes, perching, breath timing, death sequence, XP delivery, repeated kills and resummon on Java. See docs/expedition-779.md.
- [ ] M29 | P1 | Verify | Wither. Test construction, obstruction, invulnerability charge, initial blast, head targets, skulls, projectiles, armor phase, terrain damage, boss bar, persistence and star drops.
- [ ] M30 | P2 | Verify | Phantoms, silverfish, bats, witches, illusioners, giants and other conditional actors. Compare enabled spawn sources, target logic, effects, wandering, stealing cover, attacks and cleanup.
- [ ] M31 | P1 | Partial | A falling cow no longer runs from a bystander just because the hurt animation is active. Measured escape from Survival and Creative hits in docs/market-779.md. Extend to more species, hazards, varied terrain and repeated trials. Verify variants, flocking, milking, eggs, feathers, wool regrowth, grazing, saddles, breeding and mooshroom transformations.
- [ ] M32 | P2 | Partial | Wolves, cats, ocelots, parrots, foxes and rabbits. Verify taming, trust, owner defense, commands, sitting, teleport, gifts, mimicry, sleeping, hunting, carried items and food.
- [ ] M33 | P2 | Partial | Horses, donkeys, mules, skeleton and zombie horses, llamas and trader llamas. Compare stats, breeding, inventories, traps, caravan and spit behavior.
- [ ] M34 | P2 | Verify | Camels, camel husks, striders, nautiluses, zombie nautiluses and happy ghasts. Test natural spawns, rider groups, mount permissions, armor, harness, taming, air, temperature and pathfinding.
- [ ] M35 | P2 | Gap | Trace hard-coded bee and armadillo inputs. Compare flower search, pollination, hive occupancy, anger and stings, plus threat response, curling, brushing and scute timing.
- [ ] M36 | P2 | Gap | Trace sniffer digging against actual terrain and memory instead of empty target inputs. Verify seeds, explored sites, cooldown and egg growth. Compare frog predation, lights, eggs and tadpole conversion.
- [ ] M37 | P2 | Partial | Verify allay item matching, pickup, return, note-block association, duplication and dancing. Test iron and snow golem creation and targeting, copper golem sorting, oxidation, waxing and statue restoration.
- [ ] M38 | P2 | Verify | Compare goats, pandas and polar bears for biome, genetics, family defense, attack warmup, ramming, horns, fear and drops. Check wandering traders, invisibility, expiration and llama ownership.
- [ ] M39 | P2 | Verify | Validate armor stands, area clouds, markers, interactions, displays, mannequins, cushions and hanging entities. Check transforms, interpolation, flags, visibility, interaction events, hitboxes and persistence.
- [ ] M40 | P2 | Partial | Check all actor sounds including steps on each material, babies, ambient intervals, hurt and death, silent tags and range. Preserve the two-client stone walk in the seed A report.

## Loot, advancement, statistics and feedback

- [ ] L01 | P1 | Gap | Reconcile the [loot loader](../engine/pkg/xb_loot/loader.blood#L400), [evaluator](../engine/pkg/xb_loot/eval.blood#L247) and [alternate table parser](../engine/pkg/xb_loot/loot_eval_tables.blood#L627). Compare unsupported conditions that become false or true, especially under inversion, and test special-case overrides.
- [ ] L02 | P1 | Partial | Exercise every enabled loot table in the correct context. Compare pools, entry weights, dynamic drops, tags, nested references, alternatives, conditions, functions, number providers and deterministic sequences.
- [ ] L03 | P1 | Verify | Check context values for tool, killer, direct damage source, luck, looting, fire, player credit, block properties, explosion survival, position, weather and entity predicates.
- [ ] L04 | P1 | Partial | Test unopened containers, spectator access, deferred generation, hopper access, simultaneous opening, break-before-open, double chests and persistence. Include fishing, gifts, archaeology, barter and equipment.
- [ ] L05 | P1 | Gap | Complete unmatched condition cases in [advancement predicates](../engine/pkg/xb_advancements/predicates.blood#L2271). Verify their live use in predicates, requirements, source matching and item, biome, damage and location checks.
- [ ] L06 | P1 | Partial | Exercise the 1,919 advancement resources and 58 registered trigger types with positive and near-miss cases. Verify criteria, parent visibility, AND/OR groups, announcements, recipes, rewards and revocation.
- [ ] L07 | P1 | Partial | Regress Eye Spy at actual stronghold pieces versus nearby spaces, vertical offsets, teleport and spectator entry. Test dimension travel, boss kills, indirect hits, breeding and collection milestones.
- [ ] L08 | P2 | Verify | Check incremental advancement packets, selected tab, first join, reconnect, offline progress, reload and duplicate rewards when the same event reaches multiple listeners.
- [ ] L09 | P2 | Partial | The ladder course counts ascent and excludes descent. Native checks separate minecart and boat distance. Compare statistic categories, custom counters, distance units, mined, used, crafted, picked up, killed and killed-by events. Verify scoreboard updates, resets and persistence.
- [ ] L10 | P2 | Partial | Cover all 2,049 sound events and 128 particle types as applicable. Compare event routing versus explicit packets, distance, category, particle data, reduced effects, stop, subtitles and duplicate suppression.

## Commands, permissions and mapmaking

The inventory enumerates roots and executable tree paths. Compare redirects and dynamically repeated arguments separately. [Core parsing](../engine/pkg/xb_commands/parser.blood), [extra roots](../engine/pkg/xb_commands/parser_extra.blood#L644), [advancements](../engine/pkg/xb_server/advancement_triggers.blood#L1780) and [dedicated exclusions](../engine/pkg/xb_commands/tab.blood#L922) are separate. The seven roots below lack an ordinary route in this scan. Check the official dedicated tree at each permission and feature level first.

- [ ] A01 | P1 | Gap | Check /compute default, entity and block contexts, supported providers, scaling, errors, results and command chaining. Implement enabled forms missing from dispatch.
- [ ] A02 | P1 | Gap | Check /fetchprofile and /posteffect availability, profile results, targets, effects, client state, permissions and failure responses against the official server.
- [ ] A03 | P2 | Gap | Audit /debug, /perf and /jfr. Match visible command availability, start, stop, feedback and functional diagnostics where supported. Record unavoidable JVM differences.
- [ ] A04 | P2 | Conditional | Check /test under the proper server test flags and pack set. Compare test discovery, placement, run, retry and report output. Exclude integrated-only /publish and /unpublish from dedicated sign-off.
- [ ] A05 | P1 | Gap | Expand /locate beyond the current [structure list](../engine/pkg/xb_server/commands_extra.blood#L3738). Handle biome, POI, structure tags, individual variants, dimensions, distances, placement eligibility and not-found results.
- [ ] A06 | P1 | Partial | Experience level ranges filter players before sorting and explicit limits. The [selector parser](../engine/pkg/xb_commands/selector.blood) supports wrapped pitch and yaw ranges and single negated NBT predicates. Compare multiple NBT clauses, advancements, predicate filters, random selection, teams, dimension and score combinations.
- [ ] A07 | P1 | Partial | Diff the client command tree, redirects, aliases, permissions, parser types, suggestions, replacement offsets and invalid-input cursors against Java. Keep optional BAM commands off for this comparison.
- [ ] A08 | P1 | Verify | Check local, relative and absolute coordinates, rotations, anchors, offsets, selector origins, typed SNBT, text components, block predicates, ranges, resources and holder tags.
- [ ] A09 | P1 | Partial | Branch products, filtered and nested forks, success counts and atomic limit failures have paired tests. Extend to every condition, store result and success, ordering, function recursion, /return and failures. See docs/commands-779.md.
- [ ] A10 | P1 | Partial | Volume limits, selective moves, overlap, block-entity copies and light propagation passed dedicated fixtures. Test /fill, /clone, /setblock, /fillbiome and /forceload across dimensions, loaded boundaries and scheduled updates.
- [ ] A11 | P1 | Partial | Test /place feature, jigsaw, structure and template forms, rotations, entities, processors, transforms and failure states. Compare fallback construction against actual generated pieces.
- [ ] A12 | P1 | Partial | Exercise /data, storage, paths, merge, append, insert, filters, string extraction and component changes. Check /item, /loot, /give and /clear nested data and result counts.
- [ ] A13 | P1 | Verify | Compare /summon with nested passengers, /ride, /rotate, /teleport, /spreadplayers, /spectate, /damage, /kill, /swing, /effect, /attribute and /enchant results and target restrictions.
- [ ] A14 | P1 | Verify | Compare scoreboard criteria, objectives, formatting, teams, membership, triggers, operations, number formats, boss bars and cross-world visibility with simultaneous viewers.
- [ ] A15 | P1 | Gap | Implement or verify command-minecart editing, structure and jigsaw editing and generation, test block and test-instance actions. Enforce reference modes, permissions, distances and feedback.
- [ ] A16 | P1 | Partial | Impulse, repeating, conditional, automatic, redstone, sequence limits and directional chains have paired fixtures. Compare minecarts, exact output formatting, comparator reads, short pulses and queued work after unload. See docs/commands-779.md.
- [ ] A17 | P2 | Partial | Operator entity and block NBT queries, guest refusal, request IDs and missing data have paired checks. Expand field coverage and implement debug subscriptions and custom dialog clicks with redaction and cleanup. See docs/survival-779.md.
- [ ] A18 | P2 | Verify | Test /random sequence state, /schedule, /stopwatch, /time, /tick, /weather, /worldborder, spawn commands, administrative controls and save commands across restart.
- [ ] A19 | P2 | Verify | Check /dialog, /title, /particle, /playsound, /stopsound, /waypoint, /tellraw, messages, /help, /version, /list, profile bans and /transfer from every eligible source.

## Data packs and extensibility

- [ ] X01 | P1 | Gap | Reconcile the directory-only [world pack scan](../engine/pkg/xb_server/commands_extra.blood#L1192) with the [work-directory overlay](../engine/pkg/xb_server/ops_bridge.blood#L192). Install the same valid pack as ZIP and folder. Compare list, enable, actual effects and restart.
- [ ] X02 | P1 | Partial | Compare pack versions, feature flags, filters, overlays, precedence, initial enabled and disabled lists, built-in packs, pack metadata, namespaces and unknown or cyclic references.
- [ ] X03 | P1 | Verify | Test /datapack and /reload under load with valid and broken packs. Verify rollback, client reconfiguration, open screens, command trees, caches, removed content and old saved entities.
- [ ] X04 | P1 | Partial | Verify custom tags, nested and optional references, replacement and ordering across all tag families. Confirm active recipes, loot, advancements, trades and AI read the resolved values.
- [ ] X05 | P1 | Partial | Exercise functions, tags, load/tick hooks, macros, continuations, parameter storage, permission levels, execution budget, recursion, deferred actions, scheduling and errors.
- [ ] X06 | P1 | Verify | Override one real recipe, predicate, loot table, advancement, item modifier, enchantment, trade and tag. Compare actual outputs before and after reload. A changed pack count is insufficient.
- [ ] X07 | P2 | Verify | Override biome, noise graph, structure, pool, template, configured and placed features and preset. Verify fresh versus existing terrain, restart requirements, seeded behavior and valid dimension registration.
- [ ] X08 | P2 | Verify | Compare synchronized overrides for damage, sound sets, variants, paintings, trims, banners, effects, timeline, instruments, dialogs, trial spawners, dispenser behavior, maps and other data registries.
- [ ] X09 | P3 | Conditional | Reproduce each built-in optional pack alone and in legal combinations, covering trade rebalance, minecart improvements and redstone experiments. Preserve flags through upgrades and fail clearly for incompatible worlds.

## Evidence, multiplayer and performance

- [ ] Q01 | P1 | Partial | The checklist can attach actual Java comparison evidence to 37,840 states, 1,686 items and 123 component types. Keep named, decoded, exercised, compared and confirmed counts separate across the other registries. Track disabled cases with their profile and reason.
- [ ] Q02 | P1 | Partial | The release checks include the optional terrain and population inputs, the Java component catalog, harvest matrix and stock client save evidence. Recheck older world generation and navigation results on new releases and retain failed and interrupted logs. See docs/handoff.md.
- [ ] Q03 | P1 | Verify | Add repeatable actor trajectories, inventory journals and event timelines for multiple synchronized clients. Compare server ticks rather than inferring behavior from network arrival alone.
- [ ] Q04 | P1 | Verify | Use unseen seeds, negative coordinates, long-lived worlds and mixed-timing load order. Keep calibration cases separate from holdouts. Minimize and archive every reproducible disagreement.
- [ ] Q05 | P1 | Verify | Run mixed LAN scenarios at one, two, four and eight clients, including joining during combat, separate dimensions, simultaneous chunk edits, chat, inventory and logout storms.
- [ ] Q06 | P1 | Target | The latest full mob run had a 334.55 ms maximum interval before arena readiness. Timed tick work accounted for 8.02 ms of that interval. Separate generation, disk, light and command processing. See docs/arm64-779.md.
- [ ] Q07 | P1 | Target | The 16, 32 and 64 actor tests record TPS, median, p95, p99, peak work, tick intervals and movement to ping reply time. Extend this to packet queues and sustained real multiplayer. See docs/arm64-779.md.
- [ ] Q08 | P1 | Target | At view 8, 22 and 36 blocks/s delivered 94.62% and 78.91% mean coverage. No nearest-nine misses occurred in these short legs. Find the sustained speed with full-view coverage. See docs/arm64-779.md.
- [ ] Q09 | P1 | Target | Combine cold terrain, raids, trading, farms, hopper lines, redstone, TNT chains, lighting, dimension changes and background saves. Track zero missing near chunks, rejected writes, stale updates or lost edits.
- [ ] Q10 | P2 | Target | Compare one through four workers for equivalent results and useful parallelism. Measure tick, generation, lighting, compression and writer queues. Preserve event order rather than maximizing utilization alone.
- [ ] Q11 | P2 | Target | Soak for multiple hours on the 1.89 GiB box. Track memory high water, persistent growth, CPU frequency, temperature, power stability, available storage, write volume and reconnect recovery.
- [ ] Q12 | P2 | Partial | Compare ARM64 and AMD64 builds using identical manifests and fixtures. Check floating-point boundaries, serialized bytes, deterministic outcomes, repeated restarts and clean migration at every release.

### Boundaries

This tracks dedicated-server behavior. Client rendering implementation, launcher behavior, Realms, Bedrock, third-party extension APIs and the retired workshop are outside the reference. Client-visible consequences of server behavior remain in scope. Retiring inherited implementations is a separate engineering goal. Preserve applicable notices as components are replaced and gate each replacement on the same comparisons.
