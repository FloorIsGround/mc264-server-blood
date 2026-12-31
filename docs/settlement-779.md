# Long-lived settlement and Survival checks

## Settlement

The [settlement probe](../tests/bam_day_cycle.py) runs two 24,000-tick
legs at the ordinary game rate. It samples after each 4,800 ticks,
moves the observer far enough to receive a chunk withdrawal, then returns.
An empty interval of 75 seconds separates the legs. A cold restart follows.
The operator sets up the test area and advances no clock manually.

The 33 observations consist of initial actor presence, ten presses, ten
checks before travel, ten checks after travel, one after the empty interval
and one after the cold restart. Each settlement check records the barrel
and furnace inventory, button reset, two actor types, continuity of their
identities within that save, and crop presence. Raw identifiers remain in
memory. The timing logs record wheat age separately. Clock packets arrive
in batches, so the observed legs can slightly exceed the targets.

The desktop BAM source at `aadcf9f` ran 24,040 ticks in each leg.
The cow and villager kept both identities in all 22 samples. The wheat
reached maturity, the button reset each time, and the last cold load
held ten emeralds and two iron ingots. The run used an isolated station
on seed 34, view 3 and simulation 3. Only the operator was present.
The two test entities had their AI disabled. This leaves busy settlements,
trades, autonomous farming and multiplayer activity open.

The long Java test was interrupted at world age 43,413 during the
ninth interval. The original log contains 17 complete settlement
samples through eight trips and the empty interval. Only those
observations count toward the uninterrupted comparison. The nine
button press reactions had been kept in memory. Their outcomes are
unknown. The probe now logs each reaction as soon as it arrives.

| State observed on both servers | Matches through the interruption |
| --- | ---: |
| Barrel contents, including the stack position | 17 / 17 |
| Furnace output | 17 / 17 |
| Button released at the later sample | 17 / 17 |
| Wheat present | 17 / 17 |
| Cow and villager visible to the observer | 6 / 17 |
| Original identities visible | 6 / 17 |

Both wheat plants matured. Crop ages differed along the way. One
plant per world cannot establish growth-rate parity. The Java viewer
sometimes lacked both actors after a trip even though the saved region
still contained both stationary entities with persistence flags.
Their original identities reappeared after the third and eighth trips
and on reconnect. BAM showed the pair at every sample. That is a
difference in tracking. The observations do not establish a loss
of persistent entities.

The [short diagnostic](../tests/bam_entity_return.py) used independent
command markers to test server selection as well as the viewer's spawn
packets. All six checks matched on a fresh Java world and BAM `146541d`.
The server could select both actors and the viewer tracked both
identities initially, after one round trip, after a movement packet,
in the adjacent chunk, at home and after reconnect. The longer run's
intermittent behavior did not reproduce on this short path. A separate
short settlement pass on this BAM build retained both actors and
inventories at all six checkpoints.

Java logged a pause after 60 seconds empty. From the last sample before
disconnect to the first after the 75-second interval, Java advanced
1,260 ticks and BAM advanced 1,540. These counts include disconnect
and join time. The difference of 280 ticks applies to this run.
A [subsequent isolated comparison](idle-mining-779.md) verified configurable
pause and resume. The original settlement timings above describe the
earlier engine.

### Continuation after the interruption

The interrupted save had age 43,413, the ninth barrel edit, two ingots,
both actor records and a released stone button. A byte-verified copy was
reopened on Java. The probe continued to the ninth and tenth target
ages, traveled out and back at each one, then restarted once more.
The source save was checked again after the continuation. This extra
restart changes the schedule, so these five samples are reported separately.

* Inventory agreement on the continuation was 5 of 5 for the
  barrel and 5 of 5 for the furnace. The button was released
  at 5 of 5 checks. Wheat was present at 5 of 5.
* Both original actor identities were visible at 5 of 5 checks,
  including the last cold join.
* The tenth button press was observed.
  The first nine press reactions remain unscored.

Use separate directories or new file names with the private runtime and
the matching native build. A clean comparison stores the complete
observations. A differing comparison also keeps its JSON and exits with
an error. With `--quick` the test takes two 500-tick samples and uses a
three-second empty interval. Keep the long and short profiles separate.

```sh
python3 -B tests/bam_day_cycle.py build/settlement-java.json --reference
python3 -B tests/bam_day_cycle.py build/settlement-local.json --exe build/bam-amd64 --against build/settlement-java.json
```

The guarded ARM64 option accepts a longer limit for this scenario. A full
two-day run needs about 42 minutes per server. The results above are from
the desktop.

## Fresh Survival

[The stock client test](../tests/bam_stock_survival.py) checks the local
26.4.1 client, its library hashes and the asset index before launch. It
uses an ephemeral software display and a new game profile for each visit.
It controls the game using mouse and keyboard input. A loopback relay
observes the protocol while forwarding the original bytes. The test
rejects command packets, Creative inventory updates, operator grants and
unexpected position corrections. After shutdown it reads the actual
saved player inventory, position, health and selected hotbar slot.

The route assumes Linux on AMD64, Xvfb, xauth, xdotool, glxinfo,
ImageMagick, a compatible Java runtime and the previously prepared
private client under `.tools/client`. No existing launcher profile or
account is used. Choose a fresh output path under `build/`.

```sh
python3 -B tests/bam_stock_survival.py build/stock-journey --exe build/bam-amd64 \
  --seed 5 --wood --tools --mine --smelt --iron --diamonds --visits 4
```

The desktop run on engine `146541d` began at a fresh spawn and completed
all four visits to the same world, including three full server restarts.
No checkpoint was restored during this run. Each subsequent join placed
the player at the position saved at the end of the preceding visit.
The relay recorded 105 menu clicks and one initial position packet
per visit. There were no operator grants or command packets.

| Visit | Last Y | Saved progress |
| --- | ---: | --- |
| 1 | 65 | Two logs left after crafting a workbench |
| 2 | 54 | Wooden and stone picks, copper smelted in a furnace |
| 3 | 41 | Four iron smelted, iron pick and spare ingot, all seven raw copper in one slot |
| 4 | -15 | Four diamonds mined, diamond pick and one spare diamond, 12.50 health |

The inventory files and the in-game crafting screens both show the
progression. The [earlier run](mining-779.md) used checkpoint copies
after the second visit while developing the route.

The route uses normal Survival rules on a selected seed. It reaches a
specific oak, copper and coal, an iron vein and a deepslate diamond vein.
Different starting scenery, drop placement, frame timing or screen scale
can invalidate recorded coordinates. Keep diagnostic captures, copies
of saves and the client files outside the repository. Enchanting, the
Nether, the End and the rest of the [playthrough](parity-779.md) remain.
