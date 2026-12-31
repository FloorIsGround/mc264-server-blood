# Food, difficulty and item collection in Java Edition 26.4.1

These tests follow a bug found while using the unmodified Java client to
progress through [Survival](mining-779.md). After mining more copper, the
player had a new stack in the hotbar and a matching partial stack in storage.
A later cave fall made it possible to watch health recovery in the same save.

## Results

The baseline server uses the engine from `aadcf9f`. The revised
engine is `146541d`. The Java reference is the locally supplied dedicated
server for protocol 779. Java and AMD64 used fresh worlds at view 3.
ARM64 used independent copies of the same empty spawn at view 8.
All three used simulation distance 3. Each score counts named
observations in one repeatable scenario.

| Scenario | Baseline on AMD64 | Revised AMD64 | Revised ARM64 |
| --- | ---: | ---: | ---: |
| [Item collection](../tests/bam_pickup_order.py) | 6 / 28 | 28 / 28 | 28 / 28 |
| [Food and difficulty](../tests/bam_food_cycle.py) | 34 / 44 | 44 / 44 | 44 / 44 |

The first probe uses a second, non-operator player. It prepares 13 inventory
layouts and checks each after a direct grant and a ground pickup. Two more
observations compare the final layout before shutdown and after a cold start.
Counts, slot numbers, names and damage enter the comparison.

The [inventory routine](../engine/pkg/xb_menu/inventory.blood) first visits
a compatible selected stack, then a compatible offhand stack, then the
remaining hotbar and backpack stacks. Only then can a new stack occupy the
first free storage slot. An empty offhand stays empty. The world pickup
path now updates a changed offhand for the player and equipment viewers.
A separate native test checks every selected slot, 37 destinations and
three capacities. It also checks incompatible components and returned
overflow when storage is full. Pickup while another container is open
and a second observer's equipment packets need separate tests.

## Recovery trace

A test that starts in Peaceful can gain saturation while an operator
prepares the arena. The first attempt started Java at 7 saturation and
the baseline server at 5. The scored comparison switches to Normal,
sets both to 20 food and 20 saturation, and checks the actual initial
values through a tag query. Both players then take 18 damage.

| Observation | Previous BAM | Java | Revised BAM |
| --- | ---: | ---: | ---: |
| Health when saturation runs out | 14 | 15.5 | 15.5 |
| Food left | 19 | 20 | 20 |
| Exhaustion left | 0 | 1 | 1 |
| Health packets including the injury and depletion | 29 | 21 | 21 |
| First starvation hit on Easy from 10.5 HP | 10 | 9.5 | 9.5 |
| First starvation hit on Normal from 1.5 HP | 1 | 0.5 | 0.5 |
| Food after Peaceful recovery | 0 | 20 | 20 |

The [food tick](../engine/pkg/xb_player/food.blood) pays one exhaustion
step at a time and leaves exactly four points alone until the next addition.
Fast healing spends the saturation used for the fractional heal. Difficulty
controls whether starvation deals a full point. The threshold does not round
fractional health up. Hard still kills a starving player at one health.
A health packet now reports saturation-only changes when it enters or
leaves zero. The 21 decoded packets were compared separately from the
44 scored checks. Both native builds matched all 21 decoded values in order.

[Peaceful recovery](../engine/pkg/xb_player/vitals.blood) advances with
the player. With natural recovery enabled it restores food every ten ticks
and health and saturation every twenty ticks. The test checks disabled
recovery and the entire sequence from 1 to 20 food. The phase resets on
respawn. Hot snapshot schema 15 preserves the phase across a worker
handoff and still reads older supported snapshots.

The other 32 observations record which test entities remained visible
after the same player changed Hard to Peaceful. All 32 were present on
Hard. Both Java and the baseline retained 11 in Peaceful and removed 21.
The survivors were the camel husk, cow, iron golem, piglin, shulker,
snow golem, sulfur cube, villager, wolf, zombie horse and zombie nautilus.
The test summons stationary entities. It does not measure natural spawning,
reinforcements, movement, combat or conversion rates.

## Quitting on the death screen

The [reconnect comparison](../tests/bam_death_rejoin.py) gives a guest
three apples, enables keep inventory and sets a forced spawn five blocks
from the death site. The guest disconnects before pressing Respawn.
It checks reconnects with the same server process and after a clean
restart. A dead Java player can enter Play without receiving a chunk
window. The probe waits for the position, health and inventory packets
instead of using a full view as its login criterion.

With identical inputs, ARM64 `9e379be` differed from Java on seven of
12 observations. A Survival player could heal in place and the server
ignored the respawn request. A Hardcore player stayed at zero health
instead of entering Spectator. The [save reader](../engine/pkg/xb_server/persistence_bridge.blood)
had restored health but left the session marked as alive. Build
`fa04727` restores both together from the saved health in memory and on
disk. It does not rerun the death event. Both native repeats matched all 12
observations, including the single transition after duplicate requests.

## Restart before collection

The [recovery comparison](../tests/bam_death_restart.py) disables keep
inventory. A guest dies at level seven with a damaged pickaxe, helmet,
offhand torches, a sword with the vanishing curse, coal in the crafting
grid and dirt on the cursor. The first restart follows respawn, with the
items and XP still on the ground. The second follows collection. A small
glass enclosure bounds scatter. The operator prepares the course, causes
death and returns the guest to the drops. This is a controlled protocol
test, separate from the [unaided stock-client route](settlement-779.md).

The Java run produced five ground stacks and 49 XP. The sword vanished.
The player recovered the other five stacks with the correct quantities
and 27 damage on the pickaxe. The last restart retained that inventory
and XP with no visible item or orb left in the chamber. Both initial
native runs matched the 10 observations. This covers clean restarts,
not abrupt power loss, partially completed saves or cross-world death.

On `fa04727`, each native build matched all 114 selected observations.
The 22 new death checks used fresh 26.4.1 Java runs. The other 92 used
the existing 20 Hardcore, 28 pickup and 44 food observations for the same
bundle. The TV box used view 8, the desktop used view 3 and both used
simulation distance 3. Both new tests use protocol clients. The fix
does not reconstruct a lost death state in a save that already records
positive health.

## Broader regression checks

At `146541d`, all 45 probes in [the comparison runner](../tests/bam_comparisons.py)
passed on both targets. This totals 3,401 named observations per
executable, including these 72. Recipe catalog rows account for 1,800
of them. These checks cover very different amounts of gameplay.

The TV run used 30 isolated copies of a verified empty spawn. Two other
probes had their own world setup. The desktop test runner stopped
during the next case, so the last 13 probes were run from fresh fixtures.
The interrupted log was kept. All 45 completed captures were checked
again against the original Java data and the same ARM64 executable.
Both releases used the same source manifest. The 77 targeted gameplay
tests on the desktop included the optional effect, recipe, component,
population and harvest inputs.

The separate [admission checks](environment-779.md) matched 35 of 36
outcomes on both machines. Java closed the first login for one expired
ban and admitted the retry. BAM admitted it on the first attempt.
Real online accounts and signed chat remain outside this LAN test.

## Reproduce

Use the private protocol 779 runtime and a previously accepted EULA.
Use new output folders and a staged, digest-checked ARM64 executable.
The `death_recovery` group covers the two scenarios above. Use `hardcore`
and `recovery` for the accompanying mode, food and pickup regressions.

```sh
python3 -B tests/bam_comparisons.py build/recovery-java --reference --groups death_recovery hardcore recovery
python3 -B tests/bam_comparisons.py build/recovery-local --exe build/bam-amd64 --against build/recovery-java --groups death_recovery hardcore recovery
python3 -B tests/bam_comparisons.py build/recovery-tv --host "$BOX" --exe build/bam-arm64 --against build/recovery-java --groups death_recovery hardcore recovery
```

For a full pass, omit `--groups death_recovery hardcore recovery` on all three invocations. The
optional ARM64 flag `--reuse-spawn` starts an empty seed-34 server once,
shuts it down and verifies a separate copy of the resulting save for
each eligible case. Each case starts its own server. No player save or
test edit carries into the next scenario. The summary reports which
probes used this path. Benchmarks, Hardcore, persistence and login
policy tests retain their independent setups. Remove the flag to start
every ordinary world from scratch.
