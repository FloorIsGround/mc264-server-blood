# Recipes, item components and interaction permissions in Java Edition 26.4.1

BAM `d2487f2` matched **1,921 observations per architecture** in these four
probes. Each probe used the supplied official Java server to establish
the expected results, then ran against native AMD64 and TV-box ARM64.
The TV server used view distance 8. The tests used disposable worlds.
Each recipe display is a separate observation, so these counts give a
large weight to the catalog. They say little about the time needed to
finish a full Survival game.

| Probe | Matched on each build | Evidence |
| --- | ---: | --- |
| [Catalog](../tests/bam_recipe_catalog.py) | 1,800 | 1,798 ordered records, initial settings and the IDs removed on withdrawal. The complete 100,394-byte add payload also matched byte for byte. |
| [Knowledge books](../tests/bam_knowledge.py) | 26 | Missing, empty, unknown, mixed, duplicate and valid entries, shortened IDs, Creative retention, use statistics and restart |
| [Recipe placement](../tests/bam_book_grid.py) | 49 | Repeated clicks, maximum batches, missing ingredients, alternative woods, 2×2 and 3×3 layouts, furnace input, ghost previews, flags and highlights after a restart |
| [Interaction permissions](../tests/bam_adventure.py) | 46 | Ordinary guest plus observer in Survival, Creative, Adventure and Spectator. Block names, tags, lists, alternative predicates, exact properties and ranges, either hand, levers and five workstation or storage screens |

The earlier AMD64 sample `eef73a8a2993` matched 34 of 49 placement
observations and 28 of 46 interaction observations. The guest could break
or place blocks without the required Adventure permission. A Spectator
could not inspect several menus. [Adventure checks](../engine/pkg/xb_server/adventure_access.blood)
now evaluate the relevant stack against the target block. The paired
barrel test also attempts a Spectator click and inspects the seven items
in the block entity afterwards.

## Ingredient allocation and protocol data

A second placement request should add one batch when the grid and
supplies allow it. A maximum request should use the largest feasible
count. A menu may already contain part of that supply. BAM
[assigns ingredients](../engine/pkg/xb_menu/recipe_assignment.blood)
before withdrawing any stack. Incompatible component patches remain
separate. A failed assignment leaves the original bag intact.
[Allocation tests](../engine/pkg/xb_menu/recipe_assignment_tests.blood)
compare 1,323 three-cell cases against exhaustive search and check
failure during withdrawal.

The [recipe display codec](../engine/pkg/xb_proto/recipe_display.blood)
preserves nested choices, tags, item patches and requirements. The
[native catalog test](../engine/pkg/xb_server/recipe_catalog_tests.blood)
checks for unread bytes and re-encodes the full Java packet. Separate
[format tests](../engine/pkg/xb_proto/recipe_display_tests.blood)
exercise combinations outside the standard menu.

The [component comparison](../tests/bam_components.py) uses the local
server's own encoders via [ComponentCheck](../tests/compat/ComponentCheck.java).
It supplies **25,152 default values across 1,686 items**, plus **77
constructed values**, covering all 123 component IDs. It includes the
15 registered predicate kinds, presence and exact conditions, nested
conditions and direct holders. The native decoder must consume each
value entirely and reproduce the bytes. The corpus produced **25,229
matches and zero differences** on the desktop. This is a separate codec
test. It is outside the 1,921 paired observations.

## What still needs evidence

* Executing all recipes, every tagged alternative and custom data-pack display,
  including full inventories, damaged tools, special remainders and reloads.
* Testing all component patches through actual item use, changes of equipment,
  transfer and save exchange. A matched wire representation does not prove
  the gameplay behavior of each predicate. Complex Adventure block-entity
  checks remain limited.
* Testing Spectator camera targets, travel while mounted, Hardcore death and
  respawn, and mode changes in the middle of actions.

## Reproduce with private reference data

Use a prepared 26.4.1 test environment and fresh output directories.
Keep the server, runtime, reports and packet captures private. Stage the
matching ARM64 executable on the test host before the remote run.

```sh
python3 -B tests/bam_comparisons.py build/books-java --reference --groups recipe_book game_modes
python3 -B tests/bam_comparisons.py build/books-local --exe build/bam-amd64 --against build/books-java --groups recipe_book game_modes
python3 -B tests/bam_comparisons.py build/books-tv --host "$BOX" --exe build/bam-arm64 --against build/books-java --groups recipe_book game_modes
python3 -B tests/bam_components.py build/component-samples
BAM_RECIPE_CATALOG="$PWD/build/books-java/recipe_catalog.add0" BAM_COMPONENT_REFERENCE="$PWD/build/component-samples/rows.bin" scripts/check gameplay
```
