# Dedicated rules and crafting in 26.4.1

Protocol 779, Blood 0.0.26, standard feature set. The first comparison used
`5dc5503` after `c1cf7fa`. It paired a clean copy of the supplied Java server
with the AMD64 and ARM64 executables built from the same source manifest.
The box ran at 1.8 GHz with four generation workers, view 8, simulation 3.
The probes requested a small client window. These are functional probes.
They do not measure sustained performance at maximum client distance.

| Probe | Observations per native binary | What is compared |
| --- | ---: | --- |
| [Rules](../tests/bam_rules.py) | 375 | Defaults, command changes, two observers, permission checks, client events, settings, saved metadata and the next launch |
| [World actions](../tests/bam_rule_behaviors.py) | 15 | Mob versus entity drops, XP, TNT ignition and cancellation, water and lava source conversion |
| [Crafting](../tests/bam_crafting.py) | 24 | Ingredient and result slots and cursor before and after a click, with both the inventory and the crafting table |
| [Edit limits](../tests/bam_limits.py) | 13 | Saved values, then fill, clone and biome edits at, below and above the active volume limit |
| [Blast drops](../tests/bam_blast_loot.py) | 7 | Independent persisted values, then loss versus full recovery for three explosion sources |
| **Matched** | **434 / 434** | Each row is an observation or a group of related fields. Repeated and related cases are included. |

## What changed

* **R04 and R11.** 58 active names now share a typed registry, validation,
  tab suggestions, disk keys and handoff values. The 59th position belongs to
  the gated minecart rule. The standard server leaves this position unused.
  Legacy save keys are read. The current writer prefers canonical names.
  Hot handoffs write schema 9 and still accept schema 8. The 375 checks
  include actual cold restarts. The in-memory handoff has a separate Blood test.
* **R10.** The remote rule editor, difficulty and lock packets now check
  operator permissions. With one operator and one guest the reference
  differentiated unchanged menu writes, command writes, refused guest edits,
  a locked difficulty and a saved lock. The standard dedicated server is
  the scope here. The supplied server also allows a local
  single-player owner for difficulty and lock. This exception does not apply
  to a remote dedicated server. The editor always checks gamemaster permission.
* **R01 and R09.** A player killing a cow yielded both items and XP only when
  `mob_drops` allowed them, independent of `entity_drops`. The disabled TNT
  checks cover hand ignition, powered TNT and a running fuse. The separate
  [chain test](../tests/bam_entity_events.py) observed both fuses, cow and pig
  deaths, and all 145 removed cells immediately, with no stale cells on rejoin
  in the first ARM64 run. Source conversion was toggled for both fluids.
  Vines, projectile interactions and world-wide sounds need separate evidence.
* **R02 and B08.** Breaking an end crystal by hand now reaches the block
  explosion path. Secondary hits remove other crystals without a new blast.
  The Wither uses the mob decay setting. Each fixture flips the other two
  switches to the opposite value. The Wither and complex loot tables need
  separate trials.
* **R03 and I01.** The two player grids share one result transaction. It
  checks the winning recipe before consuming ingredients. Automatic
  crafters remain independent of player unlocks. The tests include locked
  and unlocked oak planks, repair of two damaged tools, a full inventory,
  reverse quick-move order, hotbar and offhand swaps, Q and Ctrl+Q.
  Six of the original 12 cases differed on the preceding desktop build.
  The expanded 24 passed on both architectures. These probes use stale final
  revisions to request authoritative contents, leaving predictive UI behavior
  and drag operations open. The [weather follow-up](survival-779.md) covers snow accumulation.

## Random blast footprints

The fixture counts the initial white wool in item entities against the number
of wool cells actually destroyed in each trial. Exact crater shape and the
drop distribution require separate statistical tests.

| Source | Decay | Java dropped / broken | ARM64 dropped / broken |
| --- | --- | ---: | ---: |
| Primed TNT | Off | 53 / 53 | 55 / 55 |
| Primed TNT | On | 10 / 54 | 10 / 54 |
| Creeper | Off | 38 / 38 | 37 / 37 |
| Creeper | On | 17 / 40 | 19 / 39 |
| End crystal | Off | 85 / 85 | 84 / 84 |
| End crystal | On | 19 / 86 | 17 / 86 |

## Reproduce

Use the private 26.4.1 runtime, accepted EULA and prepared binaries described
in [the handoff](handoff.md). Stage the matching ARM64 executable before using
`--host`. Each comparison uses a new temporary world. Choose a fresh output
directory each time. The reference and local tests run one at a time.

```sh
set -eu
run=$(mktemp -d build/rule-check.XXXXXXXX)
for name in rules rule_behaviors crafting limits blast_loot
do
    probe=tests/bam_$name.py
    python3 -B "$probe" "$run/$name-java.json" --reference
    python3 -B "$probe" "$run/$name-amd64.json" --exe build/bam-amd64 --against "$run/$name-java.json"
    python3 -B "$probe" "$run/$name-arm64.json" --exe build/bam-arm64 --host "$BAM_BOX" --distance 8 --against "$run/$name-java.json"
done
```

The JSON reports include the executable hash. Do not compare a result from
a different executable or reuse an output path. No world, reference binary,
game content, live player record or server credential belongs in a commit.
