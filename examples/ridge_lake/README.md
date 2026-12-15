# Ridge Lake

This is the shortest landscape example. A shelter sits on a graded pad above a lake.
A footpath follows the hill and a seeded grove grows around it. For a larger exercise,
try [Frostwater](../frostwater/README.md).

```powershell
greenware build --program examples/ridge_lake/ridge_lake.scene.gw.py
greenware picture --bundle out/ridge_lake
greenware check --bundle out/ridge_lake
greenware build --program examples/ridge_lake/ridge_lake.scene.gw.py --out studies --params '{"trees":22,"paint":"#386b6f","mist":72}'
```

Run from the [checkout root](../../README.md#build-a-bench). Keep the example folder
together if you copy it.

1. [valley.py](valley.py) defines the height field, the porch and the planting rules.
   Change the path or the foundation here so the geometry and placements stay aligned.
2. [ground.gw.py](ground.gw.py) draws that surface. [refuge.gw.py](refuge.gw.py)
   and [spruce.gw.py](spruce.gw.py) can each be built on their own.
3. [ridge_lake.scene.gw.py](ridge_lake.scene.gw.py) asks for a 5 mm maximum gap at
   the foundation and refuses a grove with too few valid sites. Try fewer trees if it
   cannot place them all.
4. Open `studies/ridge_lake` through an [importer](../../docs/engines.md#scenes).
   Compare the porch, path and planting at ground level. Apply the optional environment
   to see how `mist` changes the view.

The [terrain guide](../../docs/terrain.md) explains slope checks, water clipping,
placement keys, engine lighting and the limits of a height field.
