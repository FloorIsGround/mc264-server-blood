# Blood & Metal work estimate for Java Edition 26.4.1

> Historical record from before the public handoff. Earlier build IDs,
> estimates and references to a live test machine are preserved for context.
> Use the [current handoff](handoff.md) for setup and project status.

Planning snapshot on December 30, 2026, starting from `34f8bf8`. The [parity
checklist](parity-779.md) records behavior and evidence. This estimate asks
how much more project time three different outcomes might take. The earlier
65% graphic was a judgment about capability. It cannot predict remaining hours.

## What the project has already cost

* The first local tool setup on December 28 at 06:17 Central through the
  December 30 07:59 commit spans just under 50 hours. The first Git
  snapshot already contained a working server. The 83 commits cover
  only the last 24 hours and 32 minutes of that interval.
* I counted intervals with at least one Git commit, source modification or
  build result. Five-minute intervals covered 39.3 hours, 15-minute intervals
  covered 41.5 and 30-minute intervals covered 43. These are activity
  indicators. They can include unattended tests, miss thinking time or
  early edits overwritten later, and count overlapping work only once.
  They cannot recover a human timesheet or the work behind the upstream engine.
* The audit used commit times and the modification times of tracked paths
  in `engine`, `tests`, `scripts`, `server`, `beichen` and `docs`, plus
  `.log`, `.json`, `.sources` and `.sha256` files up to five levels inside
  `build`. The cutoffs were the birth time of `.tools/blood` and the
  timestamp of `34f8bf8`. Time bins start at multiples of the bin length
  since the Unix epoch. This is local evidence and will change after edits.
* Against the pinned [BeichenMC base](../NOTICE), 373 of 841 Blood files
  in `engine/pkg` had new paths, 181 had different contents at the same
  path and 287 were identical at the same path. The complete package-tree
  diff had 52,672 added and 10,969 removed lines, including 15,954 added
  lines in files ending in `tests.blood`. A new path can contain inherited
  code. This comparison measures the size of the changes, not authorship.
* Separately, the Git diff between `f4fb638` and `34f8bf8` includes
  13,589 added lines in the top-level test directory. Do not add the
  entire Git diff to the upstream comparison. They overlap.

## Milestones and pass conditions

The estimates use one ongoing engineering session, one heavy desktop job at
a time and the four-core box for isolated trials. Hours include ordinary
builds, diagnosis, fixes and reruns. A long run overlapping other work
counts once. Ranges represent favorable and difficult scenarios, without a
statistical confidence interpretation. All totals start from the snapshot.

| Outcome | Additional hours from snapshot | Evidence needed |
| --- | ---: | --- |
| One complete Survival route | 20 to 50 | A stock client starts fresh and completes the End and return, including recovery and cold restarts. No operator assistance. |
| A small trusted LAN world worth keeping | 60 to 140 | Also repeat mixed play with two to four people, chunk and dimension changes, shared inventory, deaths, saves, recovery and extended play on the box. |
| Broad dedicated-server replacement | 300 to 800 | Also test real accounts, signed chat, permissions, world exchange and recovery, technical builds, commands, packs and long multiplayer workloads against the fixed release. |

A successful first playthrough can still hide duplication, world damage and
edge cases in other seeds. A trusted LAN trial also leaves online identity
open. Keep the test profile off the public internet. Real-account access,
people for group play, hardware outages and time away can extend the calendar.
Exact equivalence on every possible input has no defensible deadline. The
estimate excludes new game versions, mod loaders, a clean-room rewrite,
and reproducing JVM-specific internals.

## Where the hours go

The rows assign each open checklist ID to one primary area. The three
columns below are **increments**. A shared change is budgeted where it is
first needed. Later columns cover extra breadth, interactions and retesting.
The task counts are an inventory, not multipliers.

| Area and checklist prefixes | Open | First route | Then LAN | Then broad use |
| --- | ---: | ---: | ---: | ---: |
| Survival, items, movement, combat, effects, farming (S I P K E F) | 68 | 8–16 | 12–28 | 30–90 |
| Terrain, chunks, blocks and redstone (W C B) | 63 | 3–8 | 6–15 | 50–150 |
| Mobs, loot and advancements (M L) | 50 | 6–16 | 6–15 | 50–140 |
| Saves and migration (D) | 15 | 1–3 | 7–15 | 20–50 |
| Login and server operations (N R) | 29 | 0 | 2–5 | 30–80 |
| Commands and data packs (A X) | 28 | 0 | 0 | 40–110 |
| Multiplayer, performance and reliability (Q) | 12 | 2–7 | 7–12 | 20–40 |
| Total | 265 | 20–50 | 40–90 | 240–660 |

These are engineering allowances based on the work still described by each
area. A focused comparison can take minutes when fixtures exist. For scale,
the first navigation test commit through its ARM64 report spanned 23 minutes,
the mining implementation through its release report spanned 52 minutes,
and the empty-server and inventory fixes spanned about an hour between
reports. Those are recorded windows, not complete task durations. The
two release compiles for `9e379be` alone took about 6.5 minutes in series.

The low end assumes most core mechanisms work and several scenarios reuse
one harness and one build. The high end allows for changes to shared systems
such as entity persistence, redstone ordering, dimension transitions or
pack reloads. A subsystem rewrite or a newly discovered class of save loss
can exceed the high end. Reestimate after the first portal round trip,
after the dragon fight and after a long mixed-player run.

## Why the counts do not give a finish date

At this snapshot 9 of 274 work items met the full criterion, 144 were
partial, 88 needed verification, 21 had explicit gaps, 6 were conditional
and 6 were hardware goals. All 19 top-priority entries still had open
work, including 9 save entries. A single dragon-fight item covers multiple
AI phases, hit detection, crystal healing, rewards, gateways and recovery.
A single configuration check can be much smaller.

The [earlier suite](recovery-779.md) matched 3,401 observations per
architecture. Of these, 1,800 were recipe catalog entries. The
[later targeted run](idle-mining-779.md) matched 191 per architecture
with overlapping coverage. Neither result establishes general readiness.
The [stock Survival run](settlement-779.md) through diamond equipment
and three restarts is stronger evidence for early play than either count.
