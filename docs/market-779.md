# Animal reactions and merchant transactions

These tests use an isolated Java 26.4.1 server and disposable worlds on
the four-core ARM64 TV box. An operator prepares a platform and test
subjects. Ordinary visitor connections do the attacking and trading.
The clients use play packets, including a selection hint and slot clicks.
An inventory resync lets the test inspect actual server contents after a
click. The clients do not predict trade results. This is separate from
the command-free [Survival expedition](expedition-779.md).

## Reactions to damage

A ten-tick animation flag used to steer an animal away from the nearest
targetable player. That excluded the Creative attacker on the playtest
server. It also picked the wrong player in a group, and villagers bypassed
the branch entirely.

For supported land animals and villagers, a successful hit now starts a
separate movement task. The first destination uses the direction of
impact. The ordinary ground navigator checks body width, footing and
clearance. Later legs can turn. Replanning stops after 40 simulated ticks
and a blocked or unfinished path expires by tick 80. The per-dimension
limit of six route searches per tick spreads work when several animals
take damage at once. The state is transient and clears on removal.
Retaliating neutral mobs retain their existing combat behavior.

Each visit records horizontal path length starting 0.65 seconds after a
single empty-hand hit and ending about 5.2 seconds after the hit. Excluding
the beginning reduces the contribution of knockback. Idle wandering and
the end of the initial impulse can still contribute. These are individual
encounters, not a distribution or an exact path comparison.

| Subject | Previous BAM Survival | Java Survival | Revised BAM Survival | Java Creative | Revised BAM Creative |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cow | 0.15 | 8.06 | 5.65 | 8.39 | 5.40 |
| Sheep | 0.12 | 9.85 | 10.38 | 6.32 | 5.80 |
| Pig | 5.39 | 6.38 | 13.74 | 8.56 | 8.05 |
| Chicken | 0.22 | 4.33 | 8.64 | 7.75 | 8.11 |
| Villager | 7.72 | 6.30 | 18.22 | 14.14 | 15.90 |
| Rabbit | 0.42 | 11.64 | 18.58 | 11.79 | 12.59 |
| Horse | 0.12 | 7.41 | 10.83 | 5.12 | 8.02 |
| Cow with AI disabled | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| Active median | 0.22 | 7.41 | 10.83 | 8.39 | 8.05 |

Each of the final TV runs received 329 columns at view distance 8 and
covered 900 ticks in 45.036 seconds (19.984 TPS). The box used four
terrain workers, simulation distance 3 and a 1.8 GHz CPU ceiling. The
earlier controls used the smaller initial client window in the same arena.
Each row represents one trial per column. These measurements demonstrate
movement after damage, with room to improve the initial impulse, rabbit
hopping and villager route length. They do not measure crowded farms,
flight or terrain generation throughput.

## Merchant checks

* Two Survival visitors approached the same villager. Opening a second
  session was refused while the first was active.
* A payment of books and emeralds in reverse order showed the correct
  preview. Selecting a different offer returned the old payment and
  collected the new inputs. Stack merging keeps distinct component
  variants separate.
* The fixture bought three bookshelves, then exchanged eight wheat in a
  trade limited to two uses. Closing returned the five leftover wheat.
  The merchant retained 7 XP, three bookshelf sales and the exhausted
  wheat trade across a server restart.
* With 34 stone stacks and two partly occupied inventory slots, a
  shift-click that could not fit the result left both payments intact.
* A generated novice farmer supplied two valid offers. Exact random
  picks are allowed to vary.
* A separate customer hitting a villager raised the cost of the four-wheat
  test trade by two wheat for the attacker. The second customer kept
  their own price and their open menu. The penalty survived a cold
  restart. The workstation test also produced a farmer from a previously
  unemployed villager at a composter.
* Hero of the Village reduced both test costs by one. A lost connection
  dropped ten emeralds and five books at the player, with no result item.
  A reconnect found the original inventory empty and the merchant free.
  Closing normally instead refunds unused payments into available slots.
* The native registry test loads 393 trade resources and 68 trade sets.
  With a fixed seed and plains variant it checks nonempty generated
  offers and resolved items for each of the 65 profession and level
  combinations and for a wandering trader. It does not compare each
  randomized offer, special item component or enchantment with Java.

Negative reputation uses player UUIDs, the existing villager gossip NBT
and the persistent world clock. The live handoff format is now version 16.
The reader accepts versions 8 through 16. An older executable cannot
consume a new version 16 handoff. Use a stopped-world restart to roll back.

Remaining comparisons include village-wide gossip, curing and demand over
multiple restocks, modded item predicates, every biome variant, and visual
inspection of the merchant screen. The merchant comparisons use protocol
messages and inventory contents.

## Reproduction

Use the private reference environment, a staged ARM64 executable and an
unused output path. Run one desktop process at a time. For example,

```sh
python3 -B tests/bam_market.py build/java-shop.json --reference --distance 8
python3 -B tests/bam_market.py build/arm-shop.json --exe build/bam-arm64 --host "$BAM_BOX" --distance 8 --against build/java-shop.json
```

Repeat both commands with new output names and matching
`--reputation` or `--interrupted` flags. Use `--animals` and
`--creative` without `--against` for movement trials. The active
subjects must take one hit and keep moving beyond the initial shove.
A cow with AI disabled must remain in place.

The focused native checks use the same extracted game data as the TV
runtime. Set `BAM_VANILLA_DATA` to its absolute directory before running
the server tests to include the optional trade data check.

```sh
scripts/blood --frozen test xb_mobs -k 'BAM panic'
scripts/blood --frozen test xb_menu -k 'BAM merchant'
scripts/blood --frozen test xb_server -k 'BAM market'
```
