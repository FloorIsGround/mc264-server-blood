# Environment, block clocks and admission in 26.4.1

Use the supplied Java dedicated server as the reference. The Blood 0.0.26
build at `a2a3eb8` includes the environment and memory passes from
`7697481` and `dda0653`. All comparisons use protocol 779, synthetic
identities and isolated worlds. The test machine runs four worker threads,
view 8 and simulation 3. Clients can request a smaller window.

## Game rules and collision

The [serial comparison runner](../tests/bam_comparisons.py) includes the
following 101 observations under `--groups world_rules`. Its complete set has
897 observations per native build. A single observation may include multiple
players, packets, hits or saved values. These counts measure the scope of each
fixture. They cannot be converted to a percentage of gameplay.

| Probe | Checks | What the player sees |
| --- | ---: | --- |
| [Environment](../tests/bam_environment_rules.py) | 21 | Projectile block damage, four impact strengths, vine growth and Wither spawn events at different distances and across dimensions |
| [Shriekers](../tests/bam_shriekers.py) | 13 | Walking past, stepping on a shrieker, Peaceful, disabled spawning, player placement, shared warnings, cooldown, restart, darkness and a fourth warning that summons one Warden |
| [Raids](../tests/bam_raid_rules.py) | 10 | A lone villager, an occupied site, Peaceful, Bad Omen to Raid Omen, early removal, expiry, raid bar, advancement and cancellation |
| [Neutral mobs](../tests/bam_neutral_rules.py) | 8 | Wolves, iron golems and zombified piglins remembering or forgiving the dead player, plus a second player with universal anger off and on |
| [Projectile paths](../tests/bam_shot_shapes.py) | 23 | Intersections, open space, trapdoors, slabs, pots, fences and chorus flowers, including transfers through the Nether and End |
| [Block connections](../tests/bam_link_states.py) | 26 | Corners, neighboring blocks removed, explicit properties, rows, mixed fences, fence gates, glass panes, iron bars and walls below a roof |

An impact at the center, quarter, eighth and near the edge of a target
returned power 15, 8, 4 and 1. Turning off projectile block damage protects
pots and chorus flowers while still permitting target pulses. With global
events disabled, the nearby Wither sound stays in its dimension. Enabling
them lets the second listener hear it from farther away and in the Nether.
The packet carries a different origin for distant listeners.

The initial shape pass still differed at fence posts. A command had placed
a disconnected state that changed when a nearby target switched power.
The [connection logic](../engine/pkg/xb_blocks/command_links.blood) derives
links from existing neighbors before applying explicit arguments. In the
ARM64 comparison, the preceding build matched one of 26 connection cases.
The new build matched all 26 and all 23 projectile paths on both targets.

The server stores a neutral mob's anger expiry and target UUID independently
of transient entity IDs. Six species use this memory. The paired death tests
cover three. Bees, polar bears, Endermen, group propagation and every
reacquisition edge remain separate checks. Likewise the raid and shrieker
fixtures establish the rule behavior under R08. Complete raid waves, Warden
navigation and all vibration paths remain open.

## Cold block clocks

[The restart probe](../tests/bam_saved_ticks.py) uses a remote column at
negative X and Z. It arms a circuit, two fluids, falling blocks, a projectile
target and a shrieker. It freezes time, steps one tick, reads the visible
states, leaves the area, stops the process and decodes the saved region.
A new instance opens the same world. It freezes before returning, checks
the original states, advances through 21 checkpoints up to tick 92 and
reads the save again after shutdown. Run it once per dimension.

| Pending work after the first stop | Remaining ticks in the Overworld | Priority |
| --- | ---: | ---: |
| Sand followed by gravel | 1 each | 0 |
| Water | 4 | 0 |
| Repeater | 7 | -1 |
| Target | 8 | 0 |
| Stone and wood buttons | 19, 29 | 0 |
| Lava | 29 | 0 |
| Shrieker | 89 | 0 |

The comparisons sort records that have different deadlines or priorities,
but preserve the insertion order of equal deadline and priority pairs in
each queue. The circuit and fluid probes compare **25 groups per dimension**
including 355 named fields. Each native build matched **1,065 of 1,065**
across the three dimensions. Those fields include lists and overlap the
75 groups. Do not add them to the 897 observations above.

The separate [native timer test](../engine/pkg/xb_server/control_timer_tests.blood)
simulates 1,000 ticks without a column, wakes the same column twice, and
checks a composter, target and shrieker, preservation of extra block entity
data, stale callback removal and isolation of identical positions in
different dimensions. This test covers the composter without a live Java
counterpart. Other scheduled devices, arbitrary tie populations and storage
failure paths still need coverage. The snapshot schema for this build is 12.

## Admission

[The two-slot probe](../tests/bam_admission.py) compares guests and four
operator levels, permission changes, kick, whitelist, reload, ban, pardon,
expiry, name changes, capacity, explicit limit bypass and a restart.
BAM matches **35 of 36** classifications on each architecture. On the first
connection for an already-expired entry, the reference closed the socket
before finishing login. A retry succeeded. BAM admits the first attempt as
a guest. A focused repeat captured a Java `NullPointerException` in
`PlayerList.canPlayerLogin` at the ban reason lookup. The reference
checks membership before it prunes expired entries on retrieval. BAM
prunes first and deliberately retains the immediate admission. This case
remains a measured difference. Access decisions use UUIDs for
records that have a valid UUID. An old name alone cannot confer the role.

These are offline synthetic identities. Whitelist and operator rules cannot
authenticate the person using a name. Keep the test profile on a trusted LAN.

## Reproduction

Use fresh output paths. Run the Java and BAM programs separately. For a
local test change the executable to `build/bam-amd64` and omit the host.
The comparison runner expects reference files for only its selected groups.

```sh
python3 -B tests/bam_comparisons.py build/environment-java --reference --groups world_rules
python3 -B tests/bam_comparisons.py build/environment-arm --exe build/bam-arm64 --host "$TV" --against build/environment-java --groups world_rules
for realm in overworld the_nether the_end
do
    python3 -B tests/bam_saved_ticks.py "build/$realm-java.json" --reference --dimension "$realm"
    python3 -B tests/bam_saved_ticks.py "build/$realm-arm.json" --exe build/bam-arm64 --host "$TV" --distance 8 --dimension "$realm" --against "build/$realm-java.json"
done
python3 -B tests/bam_admission.py build/list-java.json --reference
python3 -B tests/bam_admission.py build/list-arm.json --exe build/bam-arm64 --host "$TV" --distance 8 --against build/list-java.json
```

The last command reports the expired-entry difference. Both captures stay
available. Use the private runtime already prepared for the other comparisons.
