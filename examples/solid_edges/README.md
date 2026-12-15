# Make a rounded part with a through-hole

The [portable lamp](worklight.gw.py) has two holes for the axle, a head that tilts and
a grip. The [visitor station](station.gw.py) has rounded window trim, an opening door
and an interior bench. Both are editable Python programs. The station teaches how to
fit a casing around a real opening. From a local installation with the `solids`
extra, start in a fresh directory.

```sh
greenware examples --copy example:solid_edges/station --out programs
greenware build --program programs/solid_edges/station.gw.py --out out/solids
greenware build --program programs/solid_edges/station.gw.py --params '{"sill_radius":0.012}' --out revised
greenware measure --bundle revised/station --detail full --json
```

For a development checkout, run the following from the repository root.

```powershell
uv sync --locked --extra solids
.venv/Scripts/greenware build --program examples/solid_edges/worklight.gw.py --out out/solids
.venv/Scripts/greenware check --bundle out/solids/worklight
.venv/Scripts/greenware picture --bundle out/solids/worklight
.venv/Scripts/greenware build --program examples/solid_edges/worklight.gw.py --params '{"width":0.42,"paint":"#287C96"}' --out out/solids
.venv/Scripts/greenware build --program examples/solid_edges/station.gw.py --out out/solids
```

The second build changes the housing and stand together. Keep the width from 0.25 to
0.55 metres. Change `radius` to round the housing more or less. On the station, change
`sill_radius` from 0.016 to 0.012. Inspect the round-over on the top of each sill and
header. The uprights meet them at 1.05 and 2.10 metres. Run `greenware measure` on the
bundle with `--detail full --json`. A clean level omits `flush_faces`. If the uprights extend
through the headers, their front faces occupy the same plane and can flicker.
Keep each asset's group names when updating a game.

## Start with one part

```python
from greenware import box, chamfer, cut, cylinder, fillet

plate = box(.18, .12, .025)
bore = cylinder(.015, .05, at=(.015, 0, -.025))
rim = fillet(cut(plate, bore), radius=.004, edges="top")
flat_rim = chamfer(cut(plate, bore), width=.004, edges="top")
```

Give either rim to `asset.part`. The cylinder starts below the plate and comes out
above it. Cutting first includes the rim of the hole in the treatment. Cutting after
the fillet keeps the hole sharp. Select `top`, `bottom`, `sides` or `all`. The minimum
turn between faces defaults to 30 degrees. Seams and inward corners are skipped.

Use boxes without a radius, round spheres, cylinders, capsules and their Boolean
combinations in these parts. Use `bevel` on a separate mesh or loft. The optional
kernel loads only when drawing exact solids. A radius that cannot fit can produce a
smaller tested suggestion. Try it and check the complete assembly again.

Default triangle counts for the lamp are 5,496, 3,380 and 2,792. For the station they
are 2,436, 1,212 and 788. The curves get coarser at a distance. Small details can still
matter on the last level, so look at that mesh before setting a tighter budget.
