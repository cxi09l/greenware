# Gallery of Tides

A maritime observatory built from 18 Greenware models. A single arcade repeats
along both galleries, four matching pavilions carry the bells, and mirrored
positions let two lions and two griffins share their castings. The paintings,
vault, clock lettering, mosaic and material maps are drawn by the Python
programs here. No image files, fonts or network services are required.

## Build the whole gallery

With Greenware installed, run these commands from the parent of the copied
`gallery` directory. Keep the files together when moving the example.

```sh
greenware build --program gallery/tides.scene.gw.py --out out/gallery
greenware check --bundle out/gallery/tides
```

For a Windows checkout with several builders, use the shared drawing queue.

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
& $py scripts/one_at_a_time.py --shared $py -m greenware build --program examples/gallery/tides.scene.gw.py --out out/gallery
& $py scripts/one_at_a_time.py --shared $py -m greenware check --bundle out/gallery/tides
```

Open `out/gallery/tides/tides.scene.glb` in a glTF viewer. Keep the bundle
beside it for editing. To build another arrangement in its own bundle, pass
`--params '{"exhibits":"none"}'` and change `--out` to a fresh folder.

| `exhibits` | Contents |
| --- | --- |
| `none` | Hall, terrace, furniture, paintings and empty plinths |
| `lions` | Adds the two marble lions |
| `statuary` | Adds lions and bronze griffins |
| `all` | Full collection with the tide clock, the default |

## Reuse a model

Each `.gw.py` model builds independently. Here is the lighter lion for a
separate scene, followed by the full clock.

```powershell
& $py scripts/one_at_a_time.py --shared $py -m greenware build --program examples/gallery/lion.gw.py --params '{"detail":"runtime"}' --out out/castings
& $py scripts/one_at_a_time.py --shared $py -m greenware build --program examples/gallery/armillary.gw.py --out out/castings
```

The lion and griffin offer `runtime`, `mid` (default) and `master` detail.
Their feet sit at z = 0, facing −Y. For a different collection, edit
[`EXHIBITS`](tides.py) and the selection in [the scene](tides.scene.gw.py).
Each placement specifies the model, a unique key, its origin in metres and
its turn in degrees about +Z. [The architectural survey](survey.py) places
the stonework. [The material recipes](glazes.py) control shared finishes.

## View and walk

Run `& $py -B examples/gallery/navigation.py` to check the routes and print
the camera and clearance survey as JSON. The `hero` view looks from the
entrance toward the circular north window. Convert each point (x, y, z) to
(x, z, −y) in a glTF viewer. The sea, sky and atmospheric effects belong to
the viewer. Sea level is z = −3.5 m. Follow the [walking survey](navigation.py)
for stair heights and the route past the clock. With a copied workshop,
run `python gallery/navigation.py` or `python gallery/audit.py` directly.

For a geometry check before drawing, run `& $py -B examples/gallery/audit.py`.
It checks the architectural modules at export precision. Add a model name,
for example `armillary`, to inspect one model.
