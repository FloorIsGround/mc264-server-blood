# Entities

The native server simulates sheep, cows, pigs, chickens, rabbits, goats,
loose items and experience orbs on its main tick thread. They use the
client's existing renderer. Only the optional packet check requires Java.

| Action | Result |
| --- | --- |
| Drop key or `/drop` | Throw one item from the selected hotbar stack. Control plus the drop key throws the whole stack. |
| Drop from the creative inventory | Throw the supplied plain block stack up to its item limit. |
| `/orb` | Throw an orb worth three experience points. |
| `/summon sheep`, `/summon pig`, `/summon cow`, `/summon chicken`, `/summon rabbit`, `/summon goat` | Find a nearby dry landing spot for the selected animal. |
| Main-hand use on an animal | Calm the animal for three seconds, restore one point of health and report its current health. |
| Attack an animal | Deal two points of damage and knock the animal back. |
| `/entities` | Show the loose-item, orb, animal and locally visible counts, XP and coordinates of your summons. |

## Passive animals

Twice a second, each ready player contributes up to three candidate
columns from a seven-by-seven neighborhood. The seed and column coordinates
determine the proposed location. The server checks the loaded biome,
ground and headroom before admitting an animal. Natural spawns require a
delivered chunk, space outside the workshop and at least 12 horizontal
blocks of separation from every player. Summons can use nearby dry,
solid ground.

Grass supports the four farm animals. Rabbits also appear on desert sand,
on snow in cold areas and on grass in plains, meadows and some forests.
The terrain determines their coats, including gold in deserts and white
or spotted coats on snow. Goats favor stone, snow or grass on high peaks
and snowy slopes. Some also appear in meadows. Both horns are present,
and a small share have the screaming variant.

The [Horizon spawning design](https://github.com/horizon-rust/horizon/blob/main/docs/parallel-natural-spawning.md)
informed the separation between proposing locations and validating them.
Blood & Metal runs both steps in one bounded pass on the world thread.

Animals choose short walks around a home point, pause, turn gradually
and steer away from nearby players. They can mount a single block and
avoid steep drops. Sheep vary in wool color. Cow, pig and chicken
appearance follows the local biome. The server transmits movement and
head direction at most five times per second per animal.

On open ground each animal steers directly. When blocked, it can search
a nine-by-nine neighborhood for a dry route with enough headroom. The
search takes at most eight cardinal steps to the reachable cell closest
to the goal. Each movement still checks the current blocks, so a new
wall or missing column stops the walker. Only two searches can start per
tick, and each animal waits at least 16 ticks between searches. Routes
are temporary. Restart restores the steering target and the animal can
plan a fresh route.

All six species use this walking model. Rabbit jumping, goat ramming and
horn loss are outside the current simulation.

Natural spawning stops at eight nearby animals or 24 animals worldwide.
Natural animals disappear when the home or current column is evicted,
or when no player has either column in view. Returning can generate new
animals. The animals have local steering, without long-range pathfinding
or breeding.

## Summoned animals

Each login profile can summon four animals. The world holds at most 32
animals including natural spawns and sleeping summons. All count toward
the existing 256-entity limit. Use `/entities` to find your summons even
after travelling far away. It reports block coordinates for each living
summon. The server identifies the summoner by login UUID. A client
presenting an all-zero UUID uses its case-insensitive name instead.
These LAN identities serve for accounting and provide no authentication.

When a summon leaves every player's delivery window or its current column
is evicted, its position, motion and short action timers freeze. No animal
loads or pins a chunk. The same network ID and UUID return when a player
receives the current column again. The home column can stay unloaded.
Any player can still interact with a visible summon.

A file-backed world saves its living summons at graceful shutdown, alongside
the clock. Restart restores their identity, profile, species, appearance,
health, location, heading, velocity, home, steering target and remaining
cooldowns. Dying animals never return. Worlds running in memory keep summons
only for the session. A crash or forced kill can lose changes since the last
clean shutdown, including summons and deaths.

The versioned `<world>.d/animals.bca` snapshot uses a single atomic durable
replacement. Its `BCA1` header records the seed, legacy flag, next entity
ID and count. Up to 32 fixed 131-byte records and a CRC32 bring its maximum
size to 4,214 bytes. A new world without summons creates no such file.
An empty snapshot replaces a previous save when the last summon dies.
Startup refuses corrupt records, duplicate IDs, invalid profile counts and
mismatched world metadata before modifying the pool.

## Animal interactions

These are Blood & Metal's creative rules. Attacks and main-hand use require a
visible animal, a delivered chunk and an unobstructed line from the
player's eye to the center of the animal. Reach extends five blocks to its
nearest face. Each player has a five-tick interaction cooldown. A hit
protects the animal from repeated damage for eight ticks. Soothing also
has a 60-tick per-animal cooldown. The heart animation indicates calming.

Rabbits start with three health, chickens with four, sheep with eight and
cows, pigs and goats with ten. The server updates current health in the entity metadata. Clients
receive a single damage event for a nonlethal hit or a death event for a
lethal hit. Each client plays its own effects. The server removes the
animal after 20 ticks and releases one experience point as an orb if the
area is still observed and resident. There is no item loot or PvP damage.

## Items and orbs

A player can collect an item after one second by moving within 1.5 blocks
of it. The closest eligible player receives it. Matching stacks across
the hotbar and main pack fill first, followed by the selected slot if
empty, then another empty slot. If only part of the stack fits, clients
see the remaining quantity on the same loose entity. A full inventory
leaves the entire stack on the ground.

After half a second an orb seeks the nearest player within six blocks.
The level thresholds follow Java 26.4.1. For example, the first two levels
start at seven and 16 points. `/entities` shows the total and level even if
the creative HUD hides its experience bar.

## Lifecycle

The server applies gravity and drag, resolves collisions one axis at a
time, floats loose objects in water and removes them in lava or below the
world. A motion-blocking state is treated as a full cube. Small shapes,
fluid flow and individual item-specific properties are outside this model.
The server checks support again each tick, so removing a floor releases
resting items.

A player receives an object's spawn and metadata only after its chunk has
been sent. Leaving that view removes the object for that player. Returning
while it is still alive sends a new snapshot with the same network ID and
UUID. Loose objects send positions every other active tick in flight
and on contact. The player and entity ID ranges are disjoint.

Drops live for 6,000 active ticks and orbs for 2,400. At 20 ticks per second
these are five and two minutes. Objects in evicted columns stop moving but
keep aging while the world is active. They do not request new chunks.
Dropping has a four-tick cooldown and a limit of 48 live drops and orbs
per connection. The global limit of 256 includes animals. The server
temporarily hides objects from a player whose outbound queue is nearly full.

Restarting clears natural animals, loose items and orbs. A persistent
world keeps player XP in the [profile](storage.md#player-profiles). Survival inventory and death drops are outside this
system.

## Checks

Run the focused tests from the project root. The persistence test starts
its own one-worker loopback servers and uses a temporary world under
`build/`. It checks eviction in a non-origin column, return, a graceful
restart, a changed connection ID, injury, death and a second restart.
The second loopback test checks command suggestions, rabbit and goat
metadata, movement, identities and restoration after shutdown.

```sh
scripts/workshop-blood test entities_tests.blood entities_animals_tests.blood entities_interact_tests.blood entities_persistence_tests.blood --engine native
scripts/build-workshop amd64
python3 tests/entities_persistence.py
python3 tests/entities_animals_extra.py --trace build/animals-extra.txt
```

Optionally run `tests/compat/check.sh build/animals-extra.txt` to decode
the recorded packets with the pinned protocol library.

Each example below expects its own fresh disposable server on loopback
port 25575, with two player slots available and a clear spawn area.

```sh
python3 tests/entities.py 127.0.0.1 25575 --trace build/entities.txt
tests/compat/check.sh build/entities.txt
python3 tests/entities_animals.py 127.0.0.1 25575 --trace build/animals.txt
tests/compat/check.sh build/animals.txt
python3 tests/entities_interact.py 127.0.0.1 25575 --trace build/interactions.txt
tests/compat/check.sh build/interactions.txt
```

The native tests cover physics, animal spawning, movement, collection,
expiry, limits, ID allocation, visibility, save integrity and restoration.
The three additional TCP tests use synthetic players to check drop and
pickup, XP, creature metadata, movement, observer travel, injury and
removal. The optional decoder commands check the recorded packets with
the pinned 26.4.1 library. See the
[compatibility notes](../tests/compat/README.md).
