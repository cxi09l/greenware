# Repeating texture strips

Use `greenware.geom.pack_strips` to put several **repeat-sampled** surfaces on one material while keeping their texel density. Typical candidates are trim, woven panels, masonry and cable jackets. For upright images whose UVs already fit in a rectangle, see [the regular atlas](authoring.md).

## Plan once and paint every channel

Each entry in `patches` is an indexed mesh patch. Several patches can use the same source tile. The keys in `periods` are the source names in the desired strip order. Sizes are **width, height** in pixels. Arrays are **height, width, channels**. The image origin is the upper left. U increases rightward and V increases downward. At the pixel center of row j, column i, UV equals `((i+.5)/width, (j+.5)/height)`.

```python
from greenware import mesh
from greenware.geom import StripPatch, pack_strips

# tile maps each patch key to its source name. All source maps use UV0.
patches = {
    key: StripPatch(tile[key], uv0[key], triangles[key], positions[key], normals[key])
    for key in tile
}
periods = {k: pixels.shape[:2][::-1] for k, pixels in base_images.items()}
layout = pack_strips(patches, periods, axis="u", padding=32, alignment=64)
orm = layout.paint(orm_images)
asset.material("panels", base_color="#ffffff", metallic=1., roughness=1.,
               base_map=layout.paint(base_images),
               mr_map=orm, occlusion_map=orm,
               normal_map=layout.paint(normal_images))

for key, out in layout.patches.items():
    rows = out.source_vertices
    shape = mesh(positions[key][rows], out.indices, uv0=out.uv0,
                 normals=normals[key][rows], colors=colors[key][rows],
                 weights={bone: w[rows] for bone, w in weights[key].items()},
                 weight_bits=16)
    asset.part(shape, key=key, group=groups[key], material="panels", on=owners[key])
```

The example assumes an existing asset with named bones, local geometry and 16-bit weights. Keep the existing owner, precision and slot groups. For static parts, omit the rig arguments. Preserve **every** original vertex stream with the same gather, including additional UV sets and custom values. Compute smooth normals on the original topology before duplicating rows. The planner never modifies an asset. It keeps the triangle count, order and winding. `out.source_vertices[out.indices]` recovers the input index triples. Unused rows drop out.

Each `paint` call takes one uint8 image per source. Within a call, use one matching channel layout throughout, from a two-dimensional plane to RGB or RGBA. The method copies pixels unchanged. It applies no color conversion, scalar factors or resampling. Use the same layout for color, linear roughness and metalness, ambient occlusion and tangent-space normals. A combined ORM image stores occlusion in red, roughness in green and metalness in blue. Leave glTF normal maps in +Y convention. The positive U/V scale never rotates a tile or flips a channel. The final exporter generates tangents from the remapped surface, including reflected chart splits.

Keep materials with different culling, alpha, texture coordinates, scalar gains or override behavior separate unless their differences have been reconciled deliberately. Preserve independent swap boundaries. A shared page can still require a separate primitive per slot. Measure the emitted primitives, vertex count, compressed size and decoded memory. Repeating a tall tile in a short strip can cost more memory than leaving it alone.

## What happens at a boundary

With `axis="u"`, the planner fits whole triangles horizontally. It shifts all three corners of a triangle by the same integral number of source periods. Neighbors needing different shifts get copies of their shared rows. Taking the fractional part of each corner independently would interpolate across the wrong part of the texture. A triangle spanning more than one repeat keeps its entire span. Try `axis="v"` for a vertical layout.

The transverse direction uses the least common multiple of source periods and a repeating texture sampler. UVs there can remain negative or exceed one. Each source must repeat on both axes. A clamp or mirror sampler, a lightmap, or a tile with special border behavior needs separate handling. Strip edges continue from the source image with modular addressing. Even a cropped strip gets neighbors from the original full tile.

`layout.size` gives the final pixel dimensions. For a region r, `r.start` is the first interior pixel on the packed axis, `r.span` the reserved interior width, and `r.phase` the corresponding start in the original tile. For an atlas pixel at column x on a U strip, the source column is `(x - r.start + r.phase) % r.period[0]`. Apply the same rule to rows for V. A solid 1×1 swatch with constant zero UVs can occupy two adjoining gutters and have zero interior span.

## Seams, limits and filtering

- `padding` gives the number of repeated source pixels on **each** side. `alignment` rounds each full width including both gutters up to a power-of-two multiple. Both default to 32 pixels. The source phase grid uses the common divisor of alignment, padding and the source period. `extra={"cord": 64}` requests more room for that source before rounding. Try a larger span if a prominent edge splits.
- `seam="compact"` uses NumPy. It scores shared rows that would split. `seam="tangent"` needs positions, benefits from smooth normals and uses the optional SciPy runner dependency. For strips narrower than two repeats it computes a minimum cut that penalizes separating unlike surface tangent directions. Wider strips use a placement near zero offset. Both modes find the smallest allowed aligned span and consider at most 32 feasible phases for seam quality. Tangent averaging can change along a duplicated edge. Inspect grazing light and strong normal maps.
- `layout.safe_mip` is the minimum of the per-region bounds. It assumes a 2×2 box mip chain with aligned boundaries and bilinear sampling, up to floating-point rounding. For example, 32 pixels of padding with widths aligned to 64 isolates neighboring strips through mip 6. This bounds leakage. A shifted filter phase can still change averaged detail. Trilinear filtering needs both selected levels inside the bound. Anisotropy, compression blocks and engine mip generation can extend the footprint. Beyond the bound use wider gutters, a sampler mip limit where available, or a separate far-level material. Never expect independent colors in the final 1×1 mip of a shared texture.
- `max_size` defaults to 4096 per side. Incompatible periods or oversize inputs fail before painting. The usual PNG and bundle byte limits still apply. UVs are checked at float32 mesh precision. A change of triangle orientation or a rounding loss above 1/1024 texel is rejected. Retain full-precision UVs in the importer. Half-precision storage can move a tightly packed coordinate by an entire pixel.

## Check the result at a distance

From a development checkout, run the comparison under the drawing lock.

```sh
python scripts/one_at_a_time.py --shared python scripts/check_atlas_distance.py
```

Open `comparison.png` in the printed output folder. Each row uses the same camera lens and light. Read across from two separate materials to one packed material and then to the separate materials with normal maps disabled. The last column should look flatter. If all three match, the test has lost its ability to detect a missing normal map.

The two panels repeat their own colour and tangent-space normal tiles four times across and down. Each 64-pixel tile covers half a metre. The check reads back the exported GLBs and compares every RGB channel on each panel, including the outer edges and interior seam copies.

| Camera distance | Panel width | Expected texture filtering |
| --- | ---: | --- |
| 2.5 m | 128 px | mip 1 |
| 6.67 m | 48 px | blend of mips 2 and 3 |
| 10 m | 32 px | mip 3 |

On an RTX 3070 using Greenware's Vulkan backend, packing reduced two draws to one and kept all 64 triangles. Across the six panel comparisons, the largest change in any 8-bit channel was 1 out of 255. The highest mean absolute difference was 0.0053 or less. Disabling normal maps changed each panel by at least 10.66 on average.

This check covers front-facing planar panels and trilinear filtering within the safe mip range. Inspect curved surfaces, grazing angles, compressed textures and anisotropic filtering in the destination engine.
