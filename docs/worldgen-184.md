# World generation baseline for releases 182 through 184

> Historical measurements for releases 182 through 184. See the
> [current comparison](worldgen-parity.md) for the standalone engine.

**Biome selection is the strongest result in this sample.** All 686 chunks in 14 targeted views matched the Java biome at every decoded cell. Six of the 588 Overworld chunks matched every block state. Geometry, block properties, caves and structures still change what a player sees. No overall parity percentage follows from these tests.

## Reference and scope

I used the supplied Java Edition 26.4.1 server, protocol 779, save data version 5141, seed 34 and fresh worlds on loopback. On the other side, `bam_columns-amd64` from release 182 generated the same coordinates from the private data pack. Patches 183 and 184 leave the terrain generator unchanged. The CPU comparison is on the workstation. The ARM64 distance runs measure streaming and simulation separately.

Each window contains 49 full-height chunks from the initial chunk packets. Each row covers the entire volume, including other biomes above and below the named area. The first seven centers came from Java's `locate biome` at (0, -16, 0). The other sites include reported tree defects, a frozen ocean, two village areas and both secondary dimensions. This deliberately samples difficult places. The older 441-chunk origin control overlaps the Ice Caves window, so it stays separate.

The occupied match counts cells with the **same non-air block and all the same properties at the same coordinates** divided by positions occupied on either side. It penalizes extra blocks and excludes shared empty sky. Exact chunks compare all states, including kinds of air. Height error is mean absolute difference in the top occupied Y, in blocks. A tall bamboo stalk can change this without moving the ground.

| Area | Center in chunks | Occupied match | Exact chunks / 49 | Height error |
| --- | ---: | ---: | ---: | ---: |
| Ice Caves | 2, 2 | 99.82% | 4 | 0.13 |
| Sulfur Caves | -22, -14 | 99.64% | 1 | <0.01 |
| Deep Dark | 40, 28 | 92.93% | 0 | 2.32 |
| Lush Caves | -40, 38 | 99.12% | 0 | 0.20 |
| Dripstone Caves | -4, -16 | 98.96% | 0 | 0.61 |
| Mangrove swamp | -78, -74 | 98.54% | 0 | 1.66 |
| Pale garden | 90, -28 | 96.68% | 0 | 2.20 |
| Giant spruce | 67, -92 | 98.41% | 0 | 0.69 |
| Bamboo jungle | 53, 195 | 91.21% | 0 | 7.49 |
| Icebergs and underground ice | -30, 41 | 98.88% | 0 | 0.13 |
| Plains village area | 1, -27 | 97.27% | 1 | 1.64 |
| Snowy village area | 3, 45 | 92.11% | 0 | 0.78 |
| Nether | -1, -1 | 99.99% | 21 | 0 |
| End | 6, 0 | 100% | 49 | 0 |

Across these twelve Overworld views, 18,828,424 of 19,440,739 occupied positions matched (96.85%). Surface height matched in 113,809 of 150,528 columns (75.61%), with mean error 1.49 blocks. In the separate saved Java origin control, the current generator matched 99.46% of the occupied union and 28 of 441 chunks exactly. All 441 biome volumes matched. The origin alone gives an optimistic picture.

## Checks on three more seeds

The same generator also ran against nine saved 26.4.1 Java views, each 49 chunks. I generated them in both forward and reverse coordinate orders. All matched their own reverse order, and every biome cell matched Java. Together with the 14 windows above, that gives 1,127 sampled chunks on four seeds, excluding the separate origin control.

| Seed | Overworld occupied match | Nether occupied match | End occupied match |
| ---: | ---: | ---: | ---: |
| -903298721 | 98.05% | 99.94% | 100% |
| 1 | 99.13% | 86.06% | 100% |
| 481516234200017 | 99.26% | 97.33% | 100% |

The seed-1 Nether view was entirely basalt deltas. Its heightmap agreed, but 191,062 states differed. The six leading substitutions were exchanges among basalt, blackstone and netherrack. Investigate material selection and surface random sequencing there. The distant Nether view on seed 481516234200017 was dominated by crimson forest and diverged primarily at Nether wart blocks. All 196 sampled End chunks across the four seeds matched exactly in block states and heights. These tests do not cover dragon fight logic, loot or later changes.

## Findings in priority order

1. **Deep Dark and structures.** The Deep Dark window contains 11,836 sculk blocks in Java and zero in Blood. Another 81,663 positions are air in Java and deepslate in Blood. The sculk placement routine exists, but the configured feature parser in `xb_worldgen/feature_data.blood` never constructs `SculkPatch` for the nested `minecraft:sculk_patch` in the 26.4.1 sequence. Unrecognized features fall through to `NoOp`. The routine in `feature_underground.blood` also only consumes a subset of the spreading parameters. First test the sequence, random draws and actual spread on a controlled patch. Check the large air discrepancy independently. Adding sculk alone cannot carve that space.

2. **Structures across chunk boundaries.** The snowy village area lacks 8,903 Java tuff-brick blocks and two vaults. Under the pale garden the corresponding counts are 4,584 bricks, four vaults and four trial spawners, also absent. A structure's name in the source is weak evidence of generation. The simple Ancient City and Trial Chamber rooms in the fallback pipeline do not establish template assembly in the active `terrain_memo.blood` path. That path has dedicated work for mines, dungeons, fortresses, fossils and bastions. Compare start positions, piece bounds, terrain adaptation and then block entities before judging structure parity. A window label does not assign every mismatch to that structure.

3. **Bamboo and overlapping vegetation.** The jungle had 29,895 Java and 29,204 native bamboo blocks. 12,365 positions contained bamboo on both sides with different states. Zero matched the full state. `place_bamboo_feature` writes one resolved state through the stalk. Compare age, leaves, growth stage, support, patch projection and random draw order. For jungle leaves, 494 of 6,330 Java states matched in place, with 11,018 leaves in Blood. The [controlled tree checks](preview.md#tree-checks) isolate individual placements. They cannot validate natural density or which neighboring writes win.

4. **Deep Freeze features.** Java describes a terrain-following, two-ended crevasse with variable shape, a connected footprint and separate carving and filling rules. The supplied ice configuration requests widths up to four, lengths up to sixteen, a ten-cell minimum footprint and sampled depths. Blood reads a scalar depth with a fallback of eight and writes a one-cell-wide straight line in one direction. In the frozen-ocean window there were 23 Java and 19 native brittle ice cells with zero exact matches. Ice crystals matched in 32 of 36 Java positions and icicles in 39 of 325. Test large and clustered icicles, barrier predicates and the final water surface separately. The near-origin Ice Caves sample contained 14,244 matching packed ice blocks but no icicles, so the farther sample matters. [Mojang's Java 26.4 feature definitions](https://www.minecraft.net/en-us/article/minecraft-java-edition-26-4)

5. **Sulfur.** There were 30,105 exact sulfur cells out of 30,276 in Java. None of 67 Java sulfur spike states matched, and Blood produced 110. The single potent sulfur block in this view was missing. Sample additional caves and all spring sizes before drawing conclusions about pools. [Mojang's sulfur generation notes](https://www.minecraft.net/en-us/article/minecraft-java-edition-26-2)

## Other version checks

- Java 26.4 also changed ore exposure, trunk width, feature placement bounds, speleothem options and density interpolation. The ore placement code returns immediately on exposure rejection. The generator reads ice cave gradient noise and replays contributions from nine neighboring origins. These checks cover code paths, with no claim of exact placement for arbitrary data packs. The stock feature files examined do not set a custom straight trunk width. [Java 26.4 technical changes](https://www.minecraft.net/en-us/article/minecraft-java-edition-26-4)
- Java 26.3 changed creature generation settings and Nether cave air. The loader reads the new spawn attributes. Neither side contained cave air in the sampled Nether window. This comparison does not exercise living populations. [Java 26.3 generation and biome changes](https://www.minecraft.net/en-us/article/minecraft-java-edition-26-3)
- Java 26.4 added cave generation beneath very old chunks. The 26.4.1 hotfix covers rain, maps and hostile spawning in upgraded worlds. The current Anvil loader restores or recomputes heightmaps, but I found no equivalent legacy below-zero terrain migration in the active path. No upgraded legacy save was exercised. Test those cases separately on copies. [Java 26.4](https://www.minecraft.net/en-us/article/minecraft-java-edition-26-4) [Java 26.4.1](https://www.minecraft.net/en-us/article/minecraft-java-edition-26-4-1)

This audit excludes lighting, entity and loot contents, all-seed coverage, interactive client rendering and simulation after delivery. A matched End island says little about outer islands. A correct biome ID does not guarantee its features exist.

## Reproduce

Use the [private data and accepted reference setup](lab.md#local-runtime-and-tests). The comparison checks the pinned server bundle digest. Raw packets and extracted data stay under the ignored build and tools directories. The Java reference runs with two logical CPUs and a 1.5 GiB heap limit on loopback.

```sh
scripts/build-beichen amd64 bam_columns
python3 -B tests/beichen_worldgen_audit.py --reference --output build/beichen/sites-new.json
python3 -B tests/beichen_columns.py --all
python3 -B tests/beichen_seeds.py --compare --both-orders
```

Omit `--reference` to reuse the captured 14 sites. The column check uses the existing seed-34 Java regions. The seeds check uses the separate saved Java views from `tests/beichen_seeds.py --reference` and replaces its per-seed comparison summaries. Keep a distinct output filename per generator. The JSON includes all block totals, exact property and position counts, and the leading state differences in each view.
