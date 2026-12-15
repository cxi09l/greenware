# Share textures across a kit

For an example of a complete textured asset, start with the
[painted shelter](../examples/aurora_pass/shelter.gw.py). For a set of interchangeable
assets, use the shared palette and atlas pattern below.

Put a palette and a function that paints the images in the module that declares the family.
Give every asset the **whole** set of images, even when a particular asset draws only one of them.
The image dimensions and region names determine the layout. Changing one sign or the order of
the dictionary leaves the other tiles in place. Each material on each mesh costs a draw. Several
parts on the same mesh can share one atlas and one draw. Combining separate objects in the game
still depends on the engine and material bindings.

```python
# street.py
import numpy as np
from greenware import declare

BLOCK = declare.family("block", module=1., palette={
    "canvas": {"color": "#B84E2B", "roughness": .7, "metallic": 0.},
    "edge": {"color": "#F0CB82", "roughness": .7, "metallic": 0.},
    "trim": {"color": "#157381", "roughness": .7, "metallic": 0.},
})


def paint(asset, p):
    asset.palette(p.palette)
    y, x = np.indices((64, 64))
    stripe = np.where((x//8 % 2 == 0)[..., None], [184, 78, 43], [240, 203, 130])
    trim = np.full((64, 64, 3), [21, 115, 129], np.uint8)
    tiles = {"stripe": stripe.astype(np.uint8), "trim": trim}
    return asset.atlas("street", tiles, roughness=.7, metallic=0.)
```

```python
# sign.gw.py
from greenware import Asset, box
from street import BLOCK, paint

PARAMS = {**BLOCK}


def build(p):
    a = Asset("sign")
    paint(a, p)
    for i, region in enumerate(("stripe", "trim")):
        s = p.module
        a.part(box(s, s, s), at=((i-.5)*1.05*s, 0, s/2), group=region,
               material="street", region=region)
    a.targets(palette=True, texels_per_metre=(60, 70))
    return a
```

Run `greenware build --program sign.gw.py` and `greenware measure --bundle out/sign --detail full`.
To colour both panels teal, add `replace={"stripe": trim}` to the atlas call. To put different
finishes on each region, give `mr_maps` the same keys and dimensions with roughness in green
and metallic in blue. Leave the scalar factors out to use the raw map values.

- The layout keeps pieces upright and places four texels of repeating margin on each side.
  Use `gutter=8` and check again at distance if smaller mip levels sample another tile.
  Each part's UVs must fit inside zero to one. Use `unwrap` to lay out several parts together
  inside one region. To replace coordinates on a mesh, give `mesh_uvs="unwrap"`.
  A repeating surface with coordinates outside that range needs its own material.
- `palette()` warns by default. A hard target refuses the revision and keeps the last good folder.
  Check the named tile at the reported pixel, counting from zero at its top left. The measured
  colour and finish must be from the same slot. Image comparisons use eight bits per channel,
  including the material factors. They exclude unused padding, cut-out holes and invisible pixels.
  With different map sizes the check considers every pair of texels that overlaps in area.
  Vertex paint, filtering, lighting and engine overrides come later.
- `measure` gives the minimum and maximum density by level, part and map, using the delivered
  triangles and image dimensions. Density is the square root of texel area divided by surface
  area in square metres. The target needs at least one mapped part. Untextured parts have no density.
  The unwrap report also checks stretching and overlap within the original layout.
- Find copyable seeded NumPy examples with `greenware discover --tag seeded`. Ask for one with
  `greenware discover --ids technique:texture-brushed-metal`. The other endings are `quilt`,
  `panels`, `bark`, `stone` and `dither`. Adapt the code and seed to your own design.


## Check a modular scene

Choose the conventions your kit needs in each asset's `PARAMS`. A placement can override
a value given in `scene.shared()`. The build warns about disagreements so you can still
inspect the result. Run `greenware check --bundle out/street` on the scene. Its
`coherence` list explains differences separately from changed files and reproducibility.

- Use `module` for the module size in metres. The check compares the declared grid step,
  including placement overrides. It does not guess grid size from eaves or trim.
- Use `palette` for a shared palette name or dictionary. The check also compares the actual
  colour and finish slots set with `asset.palette()`. A shared name alone cannot describe a
  material. Supply the slots and a palette target to enforce actual pixels.
- Use `pivot_rule="ground"` for a bottom at Z zero, `"centre"` for an origin at the centre of
  the bounding box or `"corner"` for an origin at its minimum on every axis. These compare the
  full-detail rest mesh before placement within 0.01 mm. A custom rule is compared by name only.
- For interchangeable pieces use `attachment_names=["east", "west"]` for the exact set of
  attachment points, including case. Without a declared set, variants sharing the same asset
  name must still agree. Unrelated objects such as a lamp and a door can have different sockets.
- With no scene-wide value the first asset that declares a convention gives the comparison
  value for other participants. Assets without that declaration are outside that comparison.
  Use `scene.shared()` to require a convention from every asset.

A scene stores one copy of a shared atlas image in the GLB and reuses identical material
definitions. A repainted panel gets its own image. Each asset's separate delivery remains
self-contained. The scene's draw count still includes every placement.
