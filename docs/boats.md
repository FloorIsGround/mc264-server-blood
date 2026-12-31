# Boats

On a generated world, try `/wild deep_ocean` and wait for terrain to arrive.
Stay at the water surface and use `/summon boat`. On an imported map, find
a stretch of open water first. The command looks for space near you and
adds one oak boat. Right-click the boat to board. Use the normal movement
keys to steer and the sneak key to get out. Punch your empty boat to
remove it.

Each connection can have one boat and only its owner can operate it.
Other players can watch from shore or their own boats. The server supports
at most eight boats, which also count toward the shared 256-entity limit.
The boat stays available after a normal dismount. It disappears on travel,
disconnect, loss of the owner's view, eviction, removal of its supporting
water or obstruction of its clearance. Boats are temporary and do not
appear in world saves.

## Motion and delivery

The client steers its boat locally and sends predicted positions. The server
accepts a proposal only from the seated owner. Ordinary player movement
can turn the rider's view but cannot move the boat. Each tick replenishes
0.6 blocks of horizontal travel up to a maximum allowance of 1.8 blocks.
At most four proposals per tick get a collision check. The server samples
a move at intervals of at most a quarter block, checks the hull and rider
clearance, and rejects collisions with solid terrain, lava or another
boat. A rejected move can trigger one position correction per tick.

This model supports a single water level with limited vertical bobbing.
Water must remain under the center of the hull. The boat cannot climb
a waterfall, slide on ice or travel over dry ground. Every part of the
hull must stay in resident terrain already sent to the owner. Normal
player streaming follows accepted rider positions. An empty boat does
not request terrain or prevent eviction.

Observers receive the boat and player before the passenger list. The server
updates the vehicle's position as a unit and sends a fresh attachment
when a watcher returns. A normal dismount looks for a clear adjacent
shore or water cell. If a terrain change leaves no clear exit, the server
returns the player to spawn. Paddle input is accepted. Remote paddle
animations and additional passengers are outside this implementation.

## Checks

Run the native tests and a disposable two-peer test from the project root.

```sh
scripts/workshop-blood test entities_tests.blood boat_tests.blood --engine native
scripts/build-workshop amd64
python3 tests/boats.py --trace build/boats.txt
tests/compat/check.sh build/boats.txt
```

The TCP test finds an open ocean lane in seed 34, crosses a chunk boundary,
checks watcher re-entry and rider correction, dismounts, boards again and
checks cleanup after travel and disconnect. The last command uses the
pinned 26.4.1 packet codecs to decode the rider's trace. Omit
`--trace build/boats.txt` if the decoder check is unnecessary.

With a stock desktop client, check that right-clicking boards immediately,
turns and sustained forward motion cross a chunk boundary smoothly, the
camera stays with the rider during corrections, and sneaking releases the
rider on both water and shore. Have a second player check the seated pose,
movement, leaving and returning to view, and dismount. The synthetic
checks exercise the network exchange and cannot confirm rendering, local
prediction or camera behavior.
