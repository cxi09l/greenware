# Build a hillside in metres

Start in the Greenware checkout with its environment active. The [Ridge Lake example](../examples/ridge_lake/README.md)
puts a shelter on a graded pad, shapes a footpath and plants trees above a lake.
For a second example, [Frostwater](../examples/frostwater/README.md) ties two water
levels, tree and reed locations and a bridge to the same survey. See the
[engine guide](engines.md#scenes) for supported scene imports.

By default, Greenware builds distinct asset programs in first-placement order. For **independent**
programs that have no side effects, set `GREENWARE_SCENE_JOBS` to 2, 3 or 4 to overlap
their separate Python processes. This does not start parallel renderers. Trust checks still
apply to every program. The rest of a batch can start even when one asset later fails.
Use 1 or unset the variable if scripts rely on execution order or shared files.

```sh
greenware discover --ids technique:terrain
greenware build --program examples/ridge_lake/ridge_lake.scene.gw.py
greenware check --bundle out/ridge_lake
greenware measure --bundle out/ridge_lake
greenware picture --bundle out/ridge_lake
greenware matrix --bundle out/ridge_lake --engines three godot blender
```

Change the number of trees, paint and mist by setting the scene parameters. Keep the new build in
a separate folder to compare the two, or leave out `--out revised` to update the working build.

```sh
greenware build --program examples/ridge_lake/ridge_lake.scene.gw.py --out revised --params '{"trees":22,"paint":"#386b6f","mist":72}'
greenware picture --bundle revised/ridge_lake
```

## Keep a reviewed hillside

After inspecting the pictures and the measurements, use the generation from that review. Keep
`bundle_generation` from `measure --json` in a variable so another build cannot change your choice.

**Windows · PowerShell 7**

```powershell
$review = greenware measure --bundle out/ridge_lake --json | ConvertFrom-Json
$review.totals
$saved = greenware save --bundle out/ridge_lake --generation $review.bundle_generation --json | ConvertFrom-Json
greenware fetch --revision $saved.revision --out recovered/ridge_lake
greenware source --program recovered/ridge_lake --history
greenware export --revision $saved.revision --out game/ridge_lake --runtime
greenware matrix --bundle game/ridge_lake --engines three godot blender
```

**macOS · zsh** and **Linux · bash**

```sh
gen="$(greenware measure --bundle out/ridge_lake --json | python -c 'import json, sys; print(json.load(sys.stdin)["bundle_generation"])')"
rev="$(greenware save --bundle out/ridge_lake --generation "$gen" --json | python -c 'import json, sys; print(json.load(sys.stdin)["revision"])')"
greenware fetch --revision "$rev" --out recovered/ridge_lake
greenware source --program recovered/ridge_lake --history
greenware export --revision "$rev" --out game/ridge_lake --runtime
greenware matrix --bundle game/ridge_lake --engines three godot blender
```

Give each delivery a new destination. Fetch restores the exact author files. A review covers
every placed revision, including two sizes made by the same tree program. Project notes and
pictures stay behind. A runtime copy keeps the meshes, placement keys, atmosphere, credit and
lineage. For Unity, import the individual folders under `assets/` and arrange them in the project.
To send the complete author copy, leave off `--runtime`. Add `--history` only when the recipient
should also receive earlier programs and their inputs. Keep the original workspace available
for that step. Receiving a bundle never grants permission to run its programs.

## One surface for drawing and placement

Share a plain helper between the asset and scene. In [valley.py](../examples/ridge_lake/valley.py)
the seed, corner, cell size and grading order determine a single surface.
To try a smaller one, put this in `land.py` beside both programs.

```python
from greenware import terrain

def site():
    g = terrain.Ground.from_function(lambda x, y: .18*x + .06*y,
                                     origin=(-5, -4), cells=(40, 32), cell=.25)
    g = g.pad((2, 1), (2, 2), height=.45, shoulder=.6)
    return g.pool((-5, -4, 0, 4), level=-.3)
```

In the ground asset, add `site().mesh()` to your grass group and `site().water_mesh()` to a
water group. Define a material for each. In the scene, place that asset at the origin, unturned.
Then reuse the helper to place the other assets.

```python
g = site()
g.place(scene, hut, key="shelter", at=(2, 1), footprint=(2, 2), max_gap=.01)
plan = g.scatter(12, seed=43, prefix="fir", spacing=1.3, max_slope=26, exclude=[(2, 1, 2)])
if plan.missing:
    raise ValueError(f"Need {plan.missing} more sites. Try fewer trees or check plan.rejected.")
plan.place(scene, fir)
```

- `Ground(rows, cell=(dx, dy), origin=(x, y))` also takes a height map. X advances along each
  row. Successive rows advance along Y. Heights and cell sizes are metres. Z points up.
- `at(x, y)` interpolates the triangle under the point. Read its `.z`, `.normal`, `.slope_deg`
  and water `.depth`. A cell splits from its low-X, low-Y corner to its high-X, high-Y corner.
  At an edge either face may have a different slope. `route` includes triangle and shore crossings.
  `trail` takes explicit (x, y, z) stations. Grade before placing things.
- `support(centre, size, turn=...)` checks every triangle inside a rotated rectangular footprint.
  Placement rests on its highest point. Set `foot` to the model's local contact height and
  `max_gap` in metres to catch unsupported corners. A pad levels every touched cell, so allow
  room around it. A path much narrower than one cell needs a finer grid.
- Candidate keys come from the sequence of attempted sites. Reducing the count keeps the
  earlier accepted trees and their names. Changing terrain can change which sites qualify.
  The spacing test covers centres. Use exclusion discs for clearances around existing objects.
- `water_mesh(index)` clips one horizontal pool to wet triangles. A dry pool raises an error.
  `skirt(bottom=...)` adds vertical sides for a cutaway. It leaves the base open. Use separate
  water bounds and avoid overlapping surfaces. A tile has one ground height at each point.
  Model bridges, caves and overhangs as separate assets.

## Give the game a choice of light

```python
scene.environment(sky=(.52, .72, .88), sun=(-.8, -.55, .86),
                  sun_color=(1., .79, .56), sun_strength=1.28,
                  fog=(.66, .8, .9), fog_distance=46.)
```

Colours are linear RGB in [0, 1]. The sun vector points toward the sun in scene axes.
The light is directional. Omit the mist settings for clear air. With a distance alone the mist
takes the sky colour. The distance in metres is where the fog contributes about 63 percent.
The engines differ in falloff, blending and tone mapping. Expect the same direction and
distance with visible differences in haze. From three.js r188 the helper's sky fill also shows as a
reflection, so metals and wet or glossy surfaces look brighter than in r187 and earlier. Lower `fill.intensity`
to reduce it.

The record, sidecar and measurements carry these choices. Geometry imports leave project lights
and world settings alone. Apply the detached choices from the [Godot](../importers/greenware-godot/README.md)
or [three.js](../importers/greenware-three/README.md) helper if you want them. The neutral comparison
sheet keeps its own light. Other importers can use the data directly, without changing their defaults.

## Revise a placed scene

Give each placement a unique `key` that starts with a letter and uses letters, digits, hyphens or
underscores, up to 64 characters. Case alone cannot distinguish keys. Keep those keys across edits.
Godot and three.js can revise static full-detail scenes by key. Godot also handles moving parts
and characters whose hierarchy, skin and rest skeleton remain compatible. See the
[Godot workflow](../importers/greenware-godot/README.md). Preserve your project copy, especially
if you painted texture pixels in place. Move retired placements outside the imported root before
updating. Play clips on the asset-specific path. A project can always load
a second copy separately to examine a layout change.
