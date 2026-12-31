# Seed 5 Survival route

This route resumes the four-visit [diamond save](mining-779.md). The stock
client had made a diamond pickaxe and kept one diamond. The later fresh
run saved only through iron, so the two inventories must never be combined.

The Survival connection is a non-operator. The runner checks protocol
779 game mode at login and on dimension changes, restricts outbound play
packets and checks the cold save. It does not edit player data. Server
position confirmations are necessary on login and when walking through
a portal. The path planner uses the loaded blocks. Offline seed maps and
the Java structure checks inform waypoint choice.

## Checkpoints

Each step starts a separate instance with a copy of the previous save,
normal difficulty, view 8, simulation 3 and four ARM64 workers. The client
initially requests a small window. The Nether walking check requests 8
and verifies 329 columns. Files stay in the ignored build tree. The
original world and the public playtest are separate. An interrupted attempt
can leave a useful diagnostic save, including a dead player. Resume only
from an inspected checkpoint with a living player.

Use a staged ARM64 build and an available private runtime. For example,
the first leg expects the existing seed 5 diamond checkpoint under
`build/overnight-779/stock-779/diamond1/4/checkpoint`. Choose a fresh
output name for each run.

```sh
python3 -B tests/bam_expedition.py "$BAM_BOX" diamond gravel1 gravel --exe build/bam-arm64
python3 -B tests/bam_expedition.py "$BAM_BOX" gravel1 shaft1 shaft --exe build/bam-arm64
python3 -B tests/bam_expedition.py localhost shaft1 reference1 inspect --java
```

A Java comparison uses the pinned local server on loopback and the
previously accepted EULA. It copies the selected save into a temporary
directory. Java never writes the next TV checkpoint. The stock check uses
a separate software-rendered display and a temporary game profile.
The route is checkpointed and assisted by seed inspection. It is not
a blind, single-life speedrun.

## Observations

* The open shaft exposed the player to skeleton arrows on two attempts.
  A second path exposed lava beside the tunnel. Restarting the isolated
  test from the pre-descent save allowed a sheltered route to Y -57.
* The player collected iron, flint and two more diamonds, made flint
  and steel, collected 20 obsidian beneath a spring and built a portal.
  The stock client displayed the lit portal, level 5, three diamonds,
  the pickaxe and ten remaining obsidian.
* On disposable copies of the same checkpoint the Java and ARM64
  players entered the Nether at (-2.5, 36, -13.5). The 5 by 3 by 5
  sample of block types, inventory, health, hunger and XP matched.
  Mob positions differed.
* In a separate stationary movement test both servers accepted a position
  with a rotation in each of two client ticks. Sending a second position
  before ending the next client tick produced the same translated invalid
  movement disconnect, even with a 200 ms pause. The original ARM64
  build had accepted multiple positions in one client tick.

## Mining after a chunk crossing

The Nether view at eight spans 329 columns. The eviction pass runs above
256 columns. During movement the session is temporarily outside the session
map, so cleanup could lose the moving player and discard columns that
were already on screen. It now consults the streamer's window first and
keeps forced columns. The previous movement build failed twice at
(2, 73, -21). A fresh swing did not recover it. The fixed ARM64 binary
and Java mined the same six netherrack on the first sixteen steps and
finished at (4.5, 72, -21.5) with matching health, XP and inventory.

The `crossing` leg starts on the pillar checkpoint at (-3.5, 68, -13.5).
Run it on copies of that same save. The focused native regression is
`scripts/blood --frozen test xb_server -k stage10_dim_chunk_eviction`.

## Nether route and combat

The paired crossing is a diagnostic branch. Piglins killed the unarmored
player on the subsequent open path. The main route went back to the
pillar checkpoint and mined through covered terrain instead. The first
140 netherrack and the final 193 blocks on the detour had no rejected breaks.
The stock check at the Overworld gate and the walk use the same player.

To follow this route, pass the prior output name as the next start name.
The coordinates are seed-specific. Inspect health, inventory and the local
terrain at each checkpoint. Natural mob movement, flowing lava and item
motion can require a detour. This is a field test, not a deterministic
fixture.

| Leg | Expected observation |
| --- | --- |
| gravel, shaft, sheltered, bypass | Flint and steel and a tunnel beneath the spring |
| quarry | 20 collected obsidian and a return to the portal site |
| gateway, stock, nether | Lit frame, a stock inventory check and arrival in the Nether |
| rise, shelter, gallery | Up the pillar and through the tunnel to warped wood |
| workbench | Craft a diamond sword, then retrieve the table |
| camp, hunt | Build a two-block-high roof and fight from cover |
| grove | Move to the lower grove and repeat the hunt |

For a paired reference use `--java` on a copy of the same input. The
`client_frames` leg deliberately ends the connection on an invalid
second stationary position. Keep it off the progression branch.
The `duel` leg follows the eyes of a visible Enderman until anger,
looks away, then attacks only within sword reach. A kill and an item
pickup are separate observations. Use the inventory and the stopped
world to count usable pearls.

## Checkpoint and server findings

On this run the main branch went from the diamond save through the two
shelters, the recovered pearls, the mushroom detour and the fortress.
The first 46 saved handoffs through the last food stop matched the
preceding player data. The connection observed 28 Enderman deaths and
13 blaze deaths after attacking. Some kills yielded no item. The player
recovered nine pearls and five rods. The Java copy and the TV server
both produced nine Eyes of Ender, one leftover blaze powder and the
same player inventory after crafting replacement tools.

* After server restart, compare the stored named loot records with
  `draws.json`. Java and ARM64 produced identical Enderman sequence state
  after one kill from the same checkpoint. Java reopened the ARM64 state
  without resetting it. The first paired kill at the slab shelter also
  produced identical blaze sequence state. Earlier saves cannot recover
  sequence progress they did not record.
* The Java log showed 57 failed carried-block decodes when opening an
  earlier BAM save. In the checked area the updated server wrote 61
  carried states using strings or modern compounds. No serialization
  warning remained on the Java replay. The server upgrades records
  as entities are loaded and saved.
* Before the movement change, unsupported blazes stayed at Y 78 above
  the platform. Replaying the same save on both servers placed the three
  affected blazes at Y 77. Another above the stairs settled at Y 75.
  The new lift uses a per-mob height tolerance. Matching these landings
  does not establish identical target selection or flight paths.
* The protected fortress ledge allowed melee combat without the heavy
  damage seen through the first ceiling opening. The player took damage
  in later sorties. The live save still needs health and food checks.
  A rod on the platform counts only after it enters inventory.

For a saved route, `python3 -B tests/bam_expedition_audit.py NAME`
walks the selected output's parents back to the original checkpoint.
It checks recorded player fields against both stopped saves, refuses
cycles, Java parents and dead branches, and audits packet counts. The
travel distance adds individual movement segments including jumps.
The saved game clock divided by the matching wall interval is an
approximation of TPS. Short intervals are sensitive to packet timing.

The code includes diagnostic branches for short duels, the failed
ceiling approach and alternative firing slits. Do not combine items from
different branches. Resume by using the output of a successful attempt.
The TV test instance and reference server are stopped between legs.

## From the fortress to the island

The route used the seed to identify a stronghold. The player saved the
Eyes for the frame, so this run does not test tracking a thrown Eye or
exploring the stronghold corridors. The player used two Nether portals,
ordinary mining, bridging and walking. All of the checkpoint names
below refer to private test saves.

| Leg | Result on the TV box |
| --- | --- |
| supplies, snack | Nine crafted Eyes, spare blaze powder and a mushroom stew |
| high, north | Pillar to Y 112 and a covered route to the second gate |
| gate2, return_trip | Ten obsidian and flint and steel, then a four-second wait in the lit gate |
| descent | Walk to the grass above the room, dig down to the roof at Y 7 |
| activate | Fill nine empty frames and walk into the active portal |
| stock | Inspect the island, level 16 and inventory on the unmodified desktop client |
| island | Sneak out from the obsidian edge, place nine blocks against neighboring faces and mine under the island |

The second gate landed at (-238.5, 66, -1453.5) in both releases.
All compared player fields matched Java. On a separate copy of the
same room, both servers identified the same nine empty frames. The
fall onto the frame took two health points on the first build. Java
took one. The corrected calculation scales the airborne distance
above the safe threshold before rounding down. It now costs one on
both servers. The last Eye lifted the player from Y 2.8125 to 3.
Both arrived at (100.5, 49, 0.5) on obsidian with identical items,
hunger and XP. Two separate silverfish hits left the TV player at
8.1 health compared with 10.1 in the reference replay.

The first island attempt stopped at an overhang where the player
needed to clear headroom before placing the last bridge block.
Another attempt found two Dragons after reopening a save with only
one. Both died without a sword strike. The egg and open exit on
that branch do not count as a win. The server now waits for the
columns covering the local Dragon orbit before spawning a replacement.
The replay starts from the same stock-client save with one living
Dragon west of the center. The damage checks cover an uncredited
breath hit, player hits, effect immunity and healing with a live
crystal. The eight client part IDs follow the tracked parent. Head
and neck strikes deal full damage, with reduced damage elsewhere.
The server currently estimates the part boxes from level flight.

## First victory and return

| Leg | Observed result |
| --- | --- |
| arena | Mine to the perch and open a side shaft into a two-high escape tunnel |
| prepare | Extend cover to X 19 and use warped planks to craft six ladders |
| tower | Build the attack pillar and climbable side, then withdraw |
| dragon | Sprint back late in the orbit, climb, jump and strike the neck while descending, and retreat after each perch |
| home | Reopen the world, verify the exit, egg and gateway, walk into the fountain and respond to the credits screen |
| stock | Reconnect the same player from the official desktop client after a clean TV shutdown |

A shorter tunnel left the climb inside a lingering cloud. Rebuilding the
pillar between perches also left the player exposed. The successful route
used a fixed four-block ladder and a separate shaft for retreat. Clouds
now start at their actual base. Under the low ceiling, the client limits
jump height to the clearance available to a 1.8-block-tall player.

The final combat session started with 200 Dragon health, ten live
crystals, a diamond sword and no armor. The player sent 32 neck strikes,
eight per perch. The last observed Dragon health after each attack
window was 127, 83, 39 and 0. Crystal healing was visible between hits.
The player kept 8.1 health. The server saved one Dragon kill and the
completed Free the End advancement. The first 2,484 XP had reached the
player when combat ended. Saved orbs accounted for the remaining 9,516.
The total for the first victory was 12,000. The current implementation
releases the reward together. The Java death sequence and staged XP
release still need work.

The stopped save contained an egg at (0, 63, 0), an active fountain
at Y 59 and a framed gateway at (-57, 75, 77). The first gateway used
slot 7 of the world-seeded order. Java reopened the TV save during the
fight and after victory. The compared fight records matched after
both Java saves. The living Dragon's UUID must also match its entity
record even if the last player logs out with the Dragon in another
column. The victory save had no Dragon left and 19 gateway slots.

Both servers sent the first credits event once. The protocol client
responded with the normal skip request. The saved player had seen the
credits and kept the spare diamond, gear and health. The stock check
covers the later login. It does not test the credits animation itself.
The first paired return picked up 2,477 more XP on BAM than Java by
disconnect. The difference equals one large orb. Orb timing and passage
through portals still warrant a separate comparison.

The first BAM exit used the exact world spawn and retained the downward
camera angle from entering the portal. The revised exit checks the saved
Overworld respawn point first. The fallback uses the normal valid-column
search and spawn orientation. With a radius of 10 the final TV return was
(-3.5, 65, 1.5) and the Java sample was (4.5, 65, -1.5). The stock client
reopened the TV save at level 68, with 8.1 health and 15 food. Its
inventory still contained the diamond pick, sword and spare diamond.
The personal bed path and non-Overworld respawn points still need
separate live checks.

For a final stock checkpoint, run
`python3 -B tests/bam_expedition_audit.py NAME --complete`.
It checks the recorded chain against both sides of each player save,
the saved statistics and advancements, fight identity, first XP total,
credits, remaining gateway order and stock sessions. In this run there
were 60 handoffs from the diamond checkpoint, 3,425 blocks of recorded
movement and 2,246 mined blocks. The selected chain excludes failed
attempts. It spans multiple native builds as issues were fixed.

The tunnel under the island covered 4,454 ticks in 222.754 seconds
(19.995 TPS). The combat session covered 1,532 ticks in 76.689 seconds
(19.977 TPS). A shorter gate-construction interval was slower, about
17 TPS over 24 seconds. None of these averages promises a 50 ms
deadline on every tick. Full Java combat parity remains open, including
the flight path, exact part motion, attack selection, crystal destruction
and resummoning. The successful strategy relies on BAM's predictable
orbit and was not replayed as a Java Dragon kill.
