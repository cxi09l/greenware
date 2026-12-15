# Frostwater

A cedar footbridge crosses the narrow part of a mountain lake. The example puts the
shoreline, trail, trees and reed roots on one [survey](survey.py). It lets you raise the
water and see where the placement rules stop making sense.

## Start with one model

From the [checkout root](../../README.md#build-a-bench), pick any of these.

```powershell
greenware build --program examples/frostwater/bridge.gw.py --params '{"span":5.6}' --out studies
greenware build --program examples/frostwater/tamarack.gw.py --params '{"season":"late"}' --out studies
greenware build --program examples/frostwater/reed.gw.py --params '{"dragonfly":false}' --out studies
```

The [bridge](bridge.gw.py) uses the tread surface as its origin. Look along the deck and
check the posts and ramps. The [tamarack](tamarack.gw.py) has an early green-gold and a
late copper-gold season. Change `seed` separately to vary the branching. The [reed bed](reed.gw.py)
can carry a scarlet dragonfly. Check the seed heads and where the blades meet.

## Keep a tree full at a distance

The [pioneer](pioneer.gw.py) is a separate broadleaf study. Its long branches reach
in different directions. The last level keeps the large leaves and simplifies their
outlines. It drops the smallest leaves close to the stem.

```powershell
greenware build --program examples/frostwater/pioneer.gw.py --out studies
greenware measure --bundle studies/pioneer --detail full
greenware picture --bundle studies/pioneer --clay --each
greenware build --program examples/frostwater/pioneer.gw.py --params '{"seed":1902}' --out variants
```

At the default seed, the last level keeps 96.2% of the full tree's mean projected
area with 1,424 of the original 7,150 triangles. Compare the outer branches on
`studies/pioneer/sheet.png` and look for gaps in the crown from several directions.
A tree can pass
its central cover checks and still look thin at the edges.

## Change the water level

```powershell
greenware build --program examples/frostwater/lagoon.scene.gw.py
greenware build --program examples/frostwater/lagoon.scene.gw.py --params '{"water_level":0.12}' --out studies
greenware measure --bundle studies/lagoon
greenware picture --bundle studies/lagoon
greenware check --bundle studies/lagoon
```

The [scene](lagoon.scene.gw.py) passes metres into [the lake bed](lakebed.gw.py). The two
studies use the first-frost shore at 0 m and the high-water mark at +0.12 m.
Look for gaps at the abutments, water across the trail and plants floating off the bank.

| High-water study | Measured | Authored budget |
|---|---:|---:|
| Placements | 27 across 7 asset variants | — |
| Draw calls | 62 | 105 |
| Stored triangles | 81,972 | — |
| Drawn triangles | 178,462 | 190,000 |

The scene sets the bridge's `span` from `SPAN` in the survey. To widen the crossing in
the scene, change the survey and check the terrain at each end. A separate bridge study
is a useful way to check the woodwork first.

For the intended first-light look, apply the [suggested sun, sky and fog](../../docs/terrain.md#give-the-game-a-choice-of-light)
in Godot or three.js. Keep the neutral review sheet for comparing geometry.
