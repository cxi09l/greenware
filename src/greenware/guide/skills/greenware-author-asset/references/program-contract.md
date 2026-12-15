# Greenware Program Contract

## Files and names

The frame (metres, +Z up, front -Y, degrees, grounded on Z = 0) is on the grammar card.
Check the minimum Z in the bounds and a low side view. A tilted first loft segment can
put the base below ground. On thin trim, limit a box's corner radius to half its shortest side.

- Each program is `programs/<asset>.gw.py`, and its `Asset("<asset>")` takes the file's stem.
- Asset, group, material, key, bone and attachment names match `^[A-Za-z][A-Za-z0-9_-]{0,63}$`; attachment names
  stop at 57 characters, because their glTF node is `socket_<name>`.
- Unreal treats names without case, so two material roles or bones that differ only by case (`Steel`, `steel`)
  collide there.

## Parameters and seeds

Count steps from the minimum. For example, with a minimum of 0.65 m and steps of
0.02 m, choose 0.85 or 0.87 m as the default. A default of 0.86 m falls between steps.

- An optional top-level `PARAMS = {...}` holds defaults; `build(p)` reads them as attributes (`p.width`, `p.seed`).
- `pick = streams(p.seed)` gives one stream per feature (`pick("bolts")`, `pick("wear")`), so a new detail never
  changes the random draws of another.
- A program may import the standard library, `numpy`, `PIL`, `greenware.geom` and `.py` helpers in its own folder.
  Other packages are declared with PEP 723 inline metadata (`# /// script`).

## Value channels and vertex colours

- `TEXCOORD_0` is texture UVs.
- `TEXCOORD_1..3` hold up to 6 float32 named values, and `part` always takes one: a plain asset has 5 for its own
  values, and one with `behaviour("wind")` has 3, since `phase` and `kind` take two. `dry` is an ordinary value,
  written only when authored.
- `COLOR_0` carries linear RGBA in a plain viewer. Use `mesh(..., colors=...)` for explicit vertex colours
  or `asset.part(..., colors=...)` to paint a shape with a function of positions and normals.

## Parts records

Every program writes `parts-2` (`<asset>.parts.json`), and `<asset>.parts.bin` when it uses `mesh()` or embedded
PNG textures.

## Scenes

A scene places several assets, each keeping its own program: the scene's program names those programs and where
each copy stands. `discover(ids=["api:scene"])` gives every call.

- It is `programs/<scene>.scene.gw.py`, beside the assets' programs or in a folder above them, and its name matches
  `Scene("<scene>")`.
- Each asset is easier to fix built and looked at on its own first.
- Shared names (one palette, one module size) go in the `PARAMS` of every asset the scene places.
- `place(..., params={...})` gives one copy values of its own, which makes it another asset; few keep the scene small.
- A layout file the program reads is declared under `[tool.greenware]` `inputs` in its script metadata, or a change
  to it does not change the scene's source id.
- `at` is in metres; `turn` is degrees about `+Z`, or `(x, y, z)` degrees. There is no scale.

Its build writes `out/<scene>/`: each asset's own bundle once, under `assets/`, and `<scene>.scene.glb`,
in which each placement is a node sharing its asset's mesh. `<scene>.scene.gw.json` gives the totals. A missed
`scene.targets(draw_calls=, triangles=)` fails the build, unless `warn=` names it. `picture`, `measure` and
`check` take `out/<scene>/` whole. A plain scene picture shows eight views and the triangle count across all
placements. The report gives figures for one copy of each asset alongside its placement count. If a target
fails, the previous scene stays in place. To inspect a missed asset target, build that program using the
path and parameter values in the refusal. Use `matrix --bundle out/<scene> --engines blender three`
for the whole scene at full detail. Unreal can also check a saved map of static placements.
For other engines, far levels, project materials, `sheet`, `update`, `roblox` and `greenware.read`, give
one asset's bundle, `out/<scene>/assets/<asset>`.

### A complete scene

Two assets, with one module size and one wood colour:

```python
from greenware import Asset, box

PARAMS = {"module": 0.5, "wood": "#8A6B4A"}


def build(p):
    a = Asset("market_bench")
    a.material("oak", base_color=p.wood, roughness=0.8)
    seat = a.part(box(3 * p.module, p.module, 0.06), group="seat", material="oak", at=(0, 0, 0.42))
    for x in (-p.module, p.module):
        a.part(box(0.08, p.module, 0.4), group="legs", material="oak", on=seat, at=(x, 0, -0.22))
    return a
```

```python
from greenware import Asset, box, cylinder

PARAMS = {"module": 0.5, "wood": "#8A6B4A", "height": 3.0}


def build(p):
    a = Asset("market_lamp")
    a.material("oak", base_color=p.wood, roughness=0.8)
    post = a.part(cylinder(0.05, p.height), group="post", material="oak")
    a.part(box(0.6 * p.module, 0.6 * p.module, 0.3), group="lantern", material="metal", on=post,
           at=(0, 0, p.height + 0.14))
    return a
```

The scene, `programs/market_street.scene.gw.py`:

```python
from greenware import Scene

PARAMS = {"module": 0.6, "length": 24}


def build(p):
    scene = Scene("market_street")
    scene.shared(module=p.module, wood="#6E5136")
    lamp = scene.asset("market_lamp.gw.py")
    bench = scene.asset("market_bench.gw.py")
    for x in range(0, p.length, 8):
        scene.place(lamp, at=(x, 2, 0))
        scene.place(bench, at=(x + 4, 2, 0), turn=180)
    scene.place(lamp, at=(p.length, 2, 0), params={"height": 4.5})  # a taller one, at the end
    scene.targets(draw_calls=30, triangles=60_000)
    return scene
```

```sh
greenware build --program programs/market_street.scene.gw.py
```

The answer lists three assets, since the taller lamp is another one, in seven placements.
