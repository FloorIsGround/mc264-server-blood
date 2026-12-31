# Harvesting, experience, furnaces and Hardcore in 26.4.1

This comparison uses the locally supplied dedicated server for protocol 779.
Keep the reference captures, private runtime, stock client and worlds out
of version control. The packet tests use isolated saves. An operator prepares
the controlled courses and the test observes the players separately. The separate
stock-client Survival run has no operator.

## What the tool comparison measures

[HarvestCheck](../tests/compat/HarvestCheck.java) asks Java for hardness and
the tool requirement of every state. It reads each item's default components
and selects all 38 default tool stacks, a stick and an empty hand. For each
of those 40 choices it asks Java for mining speed and whether the tool
qualifies for drops at each of 37,840 states.

The [Blood test](../engine/pkg/xb_server/harvest_matrix_tests.blood) loads the
actual runtime and the held item for each comparison. The desktop results
below count different kinds of observations separately.

| Observation | Before the correction | After the correction |
| --- | ---: | ---: |
| States with a wrong tool requirement | 16,166 | 0 |
| Block types affected | 422 | 0 |
| Wrong speed for one tool and state | 0 | 0 |
| Wrong eligibility for one tool and state | 544,924 | 0 |
| Wrong base wear or Creative permission | 1 | 0 |

The denominator for each tool and state comparison is **1,513,600**.
The earlier run is a diagnostic capture before the index fix. An
incorrect requirement could affect many tools at once. One bug can change the
outcome of many combinations.

The extracted tool list already agreed with Java on all 491 required
block names. BAM had used name and shape heuristics to decide eligibility
in the live mining path. The [registry loader](../engine/pkg/xb_data/blocks.blood)
now applies the supplied index while deriving the per-state tables. It
distinguishes a missing compact fixture from an invalid index. A second
fix prevents a generic block with no preferred fallback tool from
mistaking an empty hand or an ordinary stick for the required tool.
Polished granite, gold ore and wool stairs are covered in the live course.

## Actual gameplay

| Probe | Checks | What is compared |
| --- | ---: | --- |
| [Break timing](../tests/bam_break_timing.py) | 60 | Crack stages, direction changes, release before completion, cancellation, target changes, reach, Creative exclusions, tool tiers, equipment, Haste, Conduit Power, Fatigue, air, water and attributes |
| [Ore and sculk](../tests/bam_ore_drops.py) | 20 | Two clients, resulting blocks, pickups, wear and XP for correct and incorrect tools, Silk Touch, Fortune, Mending, a spawner and disabled drops |
| [Hardcore](../tests/bam_hardcore.py) | 20 | Login, difficulty, death screen, inventory, duplicate requests, Spectator permissions, mode history, reconnect, cold join and forced game mode |
| [Furnaces](../tests/bam_furnace_cycle.py) | 190 | 19 appliances at nine clock checkpoints, plus saved contents and recipe counts after a restart |

All 290 observations matched on ARM64 at view 8 on the TV box and on
AMD64 with a local view of 3, for the source at `aadcf9f`. The extra
[mode course](recipes-779.md) added 46 matching guest and observer checks.
The desktop lost its connection during a separate recipe placement
check on the TV box. That probe was repeated with fresh data. Its
interrupted log was kept and only the new result was scored.

The later [confirmation test](idle-mining-779.md) also samples the moment
the miner receives the acknowledgment. This exposed a brief block
reappearance that checking the settled state alone missed.

The [mining controller](../engine/pkg/xb_server/mining.blood) follows the
original target on the player clock. Progress uses the current tool and
effects. A release at 70% or later can finish immediately. An earlier
release runs until full progress. An abort before release clears cracks.
A released action retains its dimension and must still be legal when it
finishes. One commit path applies the plugin decision, world mutation,
drops and durability. Hot restart schema 14 carries the action and frozen
tick counter. Older supported snapshots start without a pending release.

The first desktop candidate lit redstone ore but failed to mine it on
the same hit. BAM now reads back that state change before committing.
An orb could also be collected before the miner saw it. The tracker
now sends spawn information before an immediate pickup. Nearby observers
receive the pickup too. A damaged pickaxe with Mending went from 12 damage
to 11 after one sculk block, with no increase to the player's XP bar.

The [experience rule](../engine/pkg/xb_server/mining_experience.blood) was
compared against the bounds of all 23 regular Java experience providers.
The spawner uses its own two draws. Loot and XP tests check valid ranges
for random awards. Individual samples are logged. These checks cannot
establish the full probability distribution.

The first set of furnace trials had eight differences in 120 observations,
all involving a wet sponge leaving an empty bucket. The
[appliance tick](../engine/pkg/xb_block_entities/store.blood) now checks
for a bucket on the completion tick. The [fuel evaluator](../engine/pkg/xb_menu/cooking_fuel.blood)
handles defaults, literal values, standard named values and removed fuel.
Both the duration and speed are required for a custom component. Fractional
experience is drawn per recipe. The unit test checks the draw sequence and
confirms that exact awards consume no draw.

## Fresh Survival on the desktop

A separate pass used the unmodified 26.4.1 Java client on an isolated
software display. The player started in a new, naturally generated seed-5
Survival world on Normal difficulty. Each visit started the binary again.
The test used the mouse and keyboard, inventory screens, workstation output
and player save files. The route was selected after surveying this seed.

| Visit | Cold save result |
| --- | --- |
| 1 | Three oak logs harvested, two retained and one made into a workbench |
| 2 | Wooden and stone picks, a furnace placed underground and one copper ingot collected |
| 3 | Coal and four raw iron mined, four ingots smelted and one iron pick crafted |
| 4 | The player survived a fall through the cave, mined four diamonds and saved with a diamond pickaxe and one spare diamond |

Visits 3 and 4 ran from copies of the preceding checkpoints during test
development. The world, position and inventory carried forward. The
earlier failed attempts exposed incorrect assumptions about slot order.
They also revealed BAM putting new raw copper into an empty hotbar
slot while a matching stack had room in the backpack. A separate
comparison with Java covers this behavior.

This verifies a selected early route. The controlled test with death,
food, combat and recovery is described in the [survival report](survival-779.md).
Enchanting, reaching the other dimensions unaided, defeating the dragon
and returning in the same playthrough are still open.

## Reproduction

Run the commands from the checkout with the private runtime prepared and
the matching binary staged on the ARM64 host. Choose unused output paths.
The desktop matrix and the two live server comparisons are distinct.

```sh
python3 -B tests/bam_harvest.py build/harvest-samples
python3 -B tests/bam_comparisons.py build/quarry-java --reference --groups mining hardcore furnaces
python3 -B tests/bam_comparisons.py build/quarry-local --exe build/bam-amd64 --against build/quarry-java --groups mining hardcore furnaces
python3 -B tests/bam_comparisons.py build/quarry-tv --host "$BOX" --exe build/bam-arm64 --against build/quarry-java --groups mining hardcore furnaces
```

Further work includes arbitrary data-pack providers, mining with competing
players or changing permissions, chunk unloads during a swing, fractional
XP distributions under load, automation and the remainder of the Survival
progression in the [parity checklist](parity-779.md).
