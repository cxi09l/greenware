# Reduce a download without losing a working build

Start with a finished [asset](authoring.md) or a complete scene. Keep its normal bundle for
editing, game updates and engine helpers. The viewer copy is one self-contained GLB. It has
no recipe, program, material source files, history or reference to the private sidecar.
The local report contains revision identifiers and credits. Only send the GLB to a public
viewer when you have permission and can meet the licensing terms. Node, material and action
names are still visible, as are the meshes and textures themselves.

## Pick a destination

| Need | Use |
| --- | --- |
| Import or update a game project | `greenware export --bundle out/hero --out delivery --runtime` |
| Keep the Greenware runtime contract and all levels with lossless mesh compression | Add `--compress meshopt` to the previous command for a compatible web helper |
| A viewer that loads one glTF file directly | `python -m greenware.optimize --bundle out/hero --out web --omit-test` |
| Hard budget for a particular file | Add `--max-bytes 10000000` to the viewer command. This is an example limit. No default limit is imposed. |

Use a new folder outside the build. If the input changed or a limit is missed, the operation
leaves the previous delivery alone. It reads one verified generation without executing author
code. The viewer copy can only be made from the full build. Use `--level 1` to select a
prebuilt far level of an asset. A scene exports the assembled level. Only the diagnostic
`test` animation is removable, and only on request. Gameplay clips stay.

```python
from greenware.optimize import optimize

receipt = optimize("out/hero", "web-compact", profile="compact", omit_test=True)
print(receipt["file"], receipt["required"], receipt["animations"])
print(receipt["output_bytes"], receipt["rgba_mip_bytes"])
for image in sorted(receipt["images"], key=lambda row: -row["output_bytes"])[:3]:
    print(image["roles"], image["codec"], image["output_bytes"])
```

The matching CLI option `--json` writes the complete report to standard output. The default
mesh encoder uses Node on PATH and the copy of meshoptimizer supplied with the Python package.
Use `--no-meshopt` if Node or a mesh decoder is unavailable. For a plain GLB with the
original PNGs, use the ordinary runtime export. The standalone profiles may use WebP when
Pillow supports it. PNGs stay when conversion fails the quality checks or would grow a map.

## Choose a quality level

| Profile | Textures | Geometry |
| --- | --- | --- |
| `exact` | Reuse identical images and keep all decoded pixels | Lossless streams |
| `balanced` (default) | Measure the changes to each image as described below | Lossless streams |
| `compact` | Same checks as balanced | Also round surface shading within the bounds below |

Every profile keeps indices, positions, UVs, skin weights, bone indices, bind matrices and
animation samples bit for bit. Identical animation data can share an accessor. An image shared
by material roles is encoded once. If roles disagree about colour space, only an exact encoding
is considered. Dimensions stay fixed. The encoder transcodes 8-bit RGB and RGBA up to 16 megapixels.
Larger images, 16-bit images and those with PNG colour keys, profiles or explicit gamma
stay in their original PNG form.

- Colour and emissive maps can use quality 92 WebP when the decoded RGB error has a 99th
  percentile of at most 18 and a root mean square of at most 6 on the 0–255 scale.
  Check lettering and decals in the viewer even if these aggregate numbers look good.
- Normal and packed occlusion, roughness and metal maps use lossless coding after optional
  component rounding. The worst allowed component change is 3. Normal deviations in tangent space
  must stay within 1.65° at the 99th percentile and 2.5° everywhere, both at unit strength
  and at every normal scale that references the map. The alpha channel must be exact in all profiles.
- Compact directions stay within 0.004° at the vertices. Tangent handedness stays exact.
  Opaque or binary-alpha vertex colours in range can use normalized 16-bit channels, with
  a maximum linear error of half a step. Varying alpha stays in its original representation.
  Compact keeps standard glTF attribute types. Flat-shaded edges stay split.

## Verify in the destination

Load the file using a WebP-capable glTF loader. For three.js, provide the mesh decoder if
`EXT_meshopt_compression` is in `required`. When `EXT_texture_webp` is listed, the loader and
browser must support it. Bundling both dependencies locally avoids a third-party network request.

```js
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'

const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
const { scene, animations } = await loader.loadAsync('/models/hero.glb')
```

Compare the same camera and frame. Inspect specular edges, decals and seams at more than one
distance, then sweep the action through floor contacts and maximum bends. Load the original
and web file separately. A validator may report an unsupported extension as informational.
It cannot prove that your game loaded the decoder, drew a texture correctly or played a clip.

Read the numbers with their units. `output_bytes` is file size before transport encoding.
`rgba_mip_bytes` estimates the complete RGBA8 mip chain for unique images. Actual resident
cost also depends on sampler reuse, upload format and caches. `triangles` includes placements.
`draws` counts placed primitives before instancing, culling, shadows and other renderer passes.
Read the actual renderer counters after drawing. To lower a draw count, merge compatible
[material strips](atlas-strips.md) or instance repeated geometry. Keep independent slots and
animated joints separate. For stubborn weight or silhouette errors see [rigging](rigging.md).

## What informed these choices

The December 2026 review used [glTF Transform](https://gltf-transform.dev/cli) and
[meshoptimizer](https://github.com/zeux/meshoptimizer/releases/tag/v1.3) as references for
pruning and compression. Greenware uses its pinned local codec so that it can check each
stream and preserve weight precision. Compare quantized output by decoding it. A smaller
file with fewer effective weight bits can deform differently.

For reducing texture residency, compare [Basis Universal](https://github.com/BinomialLLC/basis_universal/releases/tag/v2_50)
and [KTX2](https://github.khronos.org/KTX-Software/ktxtools/ktx_create.html) on actual target
GPUs. A normal map and a colour map need different settings. For a game with long motion
libraries, [ACL](https://github.com/nfrechette/acl/releases/tag/v2.2.0) is a reference for
measuring animation compression in object space. These are separate runtime decisions.

[NVIDIA RTXNTC](https://github.com/NVIDIA-RTX/RTXNTC/releases/tag/v0.10.1-beta),
[Intel TSNC](https://github.com/intel/tsnc), [NNTC](https://github.com/richgel999/nntc),
[Greybrick](https://github.com/HenryBao912/greybrick) and
[three-ntc](https://github.com/bhouston/three-ntc) are useful comparisons for texture coding
and sampling. None is required here. Before adopting a custom decoder, test how it filters
under motion, what it costs on the least capable target and whether all game helpers can
consume the fallback. Repository examples alone do not establish those results.
