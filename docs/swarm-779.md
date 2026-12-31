# Targeted gameplay comparison for Java 26.4.1

The [protocol 779 course](../tests/bam_swarm.py) compares observable behavior on
fresh worlds. It uses a local copy of the official dedicated server as the
control and runs the same packet client against a separately staged BAM
executable. The playtest stayed on its existing build and world. Commands set up the
course, and regular client packets drive eating, movement, inventory clicks
and the abrupt disconnect. Only the test operator can read entity tags.

The starting revision was `3a218c1`, ARM64 binary `05f06e94d8dd`. The
candidate was `c467ae9`, ARM64 binary `13dfcc0d589f`. The server used
view 8, simulation 3 and four terrain
workers on the TV box with the CPU capped at 1.8 GHz. Observations are
deliberately concentrated on suspected bugs. Their match rate cannot
estimate overall server parity. Two fresh ARM64 runs produced identical
result files. Both kept all 16 previously matching observations.

| Behavior | Previous matches | Revised matches | What the control established |
| --- | ---: | ---: | --- |
| Experience selectors | 5/8 | 8/8 | A level 7 player matches exact and inclusive ranges. Negative and duplicate bounds must not execute. |
| Food and returned items | 2/5 | 5/5 | At full hunger the guest went from 5.0 to 6.2 saturation with honey, then 15.8 with a golden apple. The custom remainder produced three bottles. |
| Landings | 2/6 | 6/6 | An eight-block fall onto obsidian costs five health. Slime protects in both poses. The respective statistics advance by 800, 800 and 0 cm. |
| Regeneration | 2/3 | 3/3 | Two seconds at amplifier 0 or 32 leaves health at 12. Amplifier 4 restores it to 20. |
| Dolphin moisture and damage | 3/6 | 6/6 | With one moisture point, dry dolphins take damage, water restores 2,400 and NoAI skips the update. |
| Tier one beacon | 2/3 | 3/3 | A beacon at X=0 reaches a player centered at X=21.125 and misses at X=21.5. |
| Disconnect at a crafting table | 0/2 | 2/2 | Drop two logs and three carried diamonds exactly once. No planks from the result preview and nothing in inventory on rejoin. |
| **Total** | **16/33** | **33/33** | One matched observation can include several fields. |

## Coverage and limits

* The food guest joins after the difficulty changes to Normal. Otherwise
  Peaceful recovery during login adds a variable amount of saturation.
  An earlier probe also encoded one extra length in the nested component.
  Incomplete runs were excluded. The table uses the same final probe for
  both executables and Java.
* For effects, native tests cover finite and infinite durations and shifts
  for Poison, Regeneration and Wither. The protocol course checks finite
  Regeneration. Infinite effect phase relative to entity age remains open.
* The landing checks use the center of each support block. Mixed supports
  and edge landings remain open. Beacon tests include primary and secondary
  recipients, spectator exclusion and dimension height. Ambient flags and
  full beacon lifecycle are separate work.
* The cow test is separate from the 33 observations. It compares a hurt
  cow with an untouched one on the same stroll past a bystander for eight
  ticks. A player attack still causes motion beyond the initial hurt
  animation. The [animal course](../tests/bam_market.py) also recorded one
  hit and movement beyond the initial impulse for seven active subjects.
  The NoAI cow stayed put. The view-8 client observed 900 ticks over
  45.023 seconds, or 19.99 TPS. This is an average for that run.
  It does not bound individual pauses or measure terrain throughput.
* Native tests cover the dolphin entity compound round trip, including malformed input and
  signed integer wrap. There was no disk restart for this mob. Axolotl
  behavior, dolphin flopping, treasure hunting and
  assistance remain open. Other workstations need separate disconnect tests.

## Reproduction

Prepare the runtime and executable as described in the [README](../README.md).
Running the reference requires the locally supplied 26.4.1 bundle and accepted
EULA. The [saved Java observations](../tests/bam_swarm_java.json) can also serve
as the comparison input. Use a new result directory each time. Set `BAM_HOST` to the test machine.

```bash
set -eu
mkdir -p build
out=$(mktemp -d build/gameplay.XXXXXXXX)
for package in xb_commands xb_mobs xb_player xb_server
do
    scripts/blood --frozen test "$package" -k 'BAM swarm' --timeout 600
done
scripts/check source
python3 -B tests/bam_swarm.py "$out/java.json" --reference --distance 8
scripts/build arm64 server
scripts/install-arm64 "$BAM_HOST"
python3 -B tests/bam_swarm.py "$out/arm.json" --host "$BAM_HOST" \
    --exe build/bam-arm64 --distance 8 --against "$out/java.json"
```

Run the movement check separately because destinations are random.

```bash
python3 -B tests/bam_market.py "$out/animals.json" --host "$BAM_HOST" \
    --exe build/bam-arm64 --distance 8 --animals
```

## Parallel trial

Ten workers took separate scopes with at most three active at a time.
The first group checked dolphin ticking, level selectors and returned
item templates. The second handled landing, saturation and panic. The
third covered crafting disconnects, beacon range and effect intervals.
The last worker connected dolphin moisture to entity data and storage.
Desktop builds, native checks and Java runs used one heavy job at a time.
The ARM64 tests could overlap with a desktop check. Worker handoffs finished about 13½
minutes after the first assignment. The first full ARM64 comparison and all 18 new
native tests finished about 21 minutes after trial setup began. Ten
other native regression tests also passed. The merchant disconnect
regression matched the five fields in its Java capture, including the
two recoverable payment stacks. The first comparison used a prior
four-field capture that omitted those stacks.

The AMD64 build `dbdf85f0d0f6` used the same source manifest as ARM64.
It passed startup, login, restart and the 33 checks against the saved
Java fixture. Both targets, the second TV comparison and the extra
regressions took about 27 minutes in total from trial setup.

Review caught invalid test syntax and types, expanded the landing check
to the final movement packet, kept the existing public container cleanup
path and removed a duplicate dolphin update. This was a single run on
different defects. There was no matched single-worker run to measure
a speedup against.
