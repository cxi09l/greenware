# Moving a plant between far levels

Try [the signal strips](../tests/fixtures/signal.gw.py) with its `ramp` parameter on. The foot
stays still, the two outside strips bend and the middle strip closes as the next level takes over.

Run from the [checkout root](installation.md#work-from-a-clone). Open the generated sheet and
compare the strips at both distances.

```sh
greenware build --program tests/fixtures/signal.gw.py --params '{"ramp":true}'
greenware measure --bundle out/signal
greenware matrix --bundle out/signal --engines three godot
```

The program declares the slide, wind and colour ramp on the asset. A stripped-down
example follows.

```python
a.levels(count=2, flags="thin")
a.behaviour("wind", reference_height=1.9)
a.behaviour("level_slide")
a.behaviour("colour_ramp", root="#604b28", tip="#e2ffa0",
            root_height=.12, reference_height=1.45)
```

Declare only the effects you want. The gradient multiplies the existing colours across the
whole asset, in linear light. Hex inputs are sRGB. Triples are linear RGB. The bottom and
height of level zero are the defaults. Plain GLB viewers see the rest gradient in `COLOR_0`,
including the original paint and alpha. Wind and sliding use your game's clock. A normal
import leaves the plant at rest.

Advance the slide fraction from zero to one on the **outgoing mesh**. At one, switch to
the next mesh and reset the fraction to zero. Keep the same clock throughout. The slide
moves vertices towards the next surface. Topology and material changes happen at the
switch. For example, a disappearing ribbon narrows to a line. A box replacing many
pieces can still change the outline when the triangles switch.

For a real plant, see the [Frostwater reeds](../examples/frostwater/reed.gw.py).
Both code examples below assume the [asset importer](engines.md) has loaded the original
bundle. Use the individual asset for far levels. A scene import starts at full detail.

## three.js

Use the optional module with a project's `three/webgpu` renderer and `three/tsl`
(tested with r187). The small three.js files in the engine archive cover the ordinary
loader. Use the full three.js package from the game for the node material.

```js
import { uniform } from "three/tsl";
import { behaviourMaterial } from "greenware-three/behaviours.js";

// asset is the root returned by the loader.
const turns = uniform(0), slide = uniform(0);
asset.traverse(mesh => {
  if (mesh.isMesh) {
    const result = behaviourMaterial(asset.userData.greenware, mesh, { turns, slide });
    mesh.material = result.material;
  }
});
turns.value = 0.25;
slide.value = 0.5;
```

The helper takes one ordinary standard material per imported mesh. Updating the placement
rebuilds its inputs for the new geometry. Reuse the controls. For a project's own shader
graph use `greenwareNodes(p, d, c, root, tip)`. Its offset is in author axes. In a glTF
mesh add `(x, z, -y)` to the local position.

## Godot

```gdscript
const Effects = preload("res://addons/greenware/greenware_behaviour.gd")
const Bundle = preload("res://addons/greenware/greenware_bundle.gd")

func set_effects(folder, plant):
    var side = Bundle.read_sidecar(folder)
    for node in plant.find_children("*", "MeshInstance3D", true, false):
        for i in node.mesh.get_surface_count():
            var source = node.get_active_material(i)
            if source is StandardMaterial3D:
                var made = Effects.for_surface(side, node, i)
                if made:
                    var c = made.get_shader_parameter("control")
                    c.z = 0.25
                    c.w = 0.5
                    made.set_shader_parameter("control", c)
                    node.set_surface_override_material(i, made)
```

Use the same folder as `Bundle.import_bundle`. The helper remembers a project's existing
surface override, including its textures. Keep the material references to animate
the control. This shortcut is for opaque surfaces with base colour, metal, roughness and a solid glow.
For alpha, emission textures, normal maps or other custom effects, include
`res://addons/greenware/behaviours.gdshaderinc` in your own shader. In `vertex()`
use `VERTEX += gw_to_godot(gw_offset(p, d, c))` and pass the ramp multiplier on to
`fragment()`. In three.js and Godot, pass the level-zero height in metres to the helper
if the wind declaration left it out. Edits to the generated shader itself may prevent a
refresh. In that case keep the edited material and connect the revision separately.

## Inputs for custom materials

Use **rest** points in one frame with X right, Z up and front towards negative Y.
Positions and heights are in metres. Read named values from the sidecar's `values`
table by UV set and channel. Leave texture UV0 alone. Keep lightmap generation off
the value sets. A slide uses three channels, leaving four author values, two with wind.

| Input | First three components | Fourth |
|---|---|---|
| PointPhase (`p`) | Rest point | `phase` in turns |
| SlideMask (`d`) | `slide.x`, `slide.y`, `slide.z` or zero | 1 for a moving part, 0 for a fixed one |
| Control (`c`) | Anchor Z, positive reference height, elapsed turns | Slide fraction |
| RootTint | Linear root multiplier | Ramp start Z |
| TipTint | Linear tip multiplier | Positive ramp length |

With wind, look up `wind_anchors[part]` when present. A number, **including zero**,
anchors the whole moving family at that height. Null marks a fixed part. Without the
table, use anchor zero and move parts with nonzero `kind`. Without wind use a zero mask
and height one. For joints, transform the stored node-local slide direction into the
same rest frame as the point before evaluating the effect. Transform the result
back as a direction before posing or skinning. The simple material helpers are for
unposed assets with a shared local frame.

Apply the ramp only once. When `vertex_colour` is `tint`, replace the stored vertex RGB
multiplier with the live tint. With `paint_times_tint`, keep the painted rest gradient
and use a white multiplier during motion. This preserves paint even at a black root.

- **Blender** uses `greenware_blender.behaviours.add_nodes(material.node_tree, side)`.
  It wires the UV fields and imported `greenware_wind` attribute. Connect Turns and
  Fraction on the returned node. Convert Offset as an object-space direction for
  true displacement in Cycles. Multiply the base colour by Tint as above. The
  function leaves the existing output sockets alone. Use `group()` for custom inputs.
- **Unity** uses `GreenwareMotion` and `GreenwareTint` under `Runtime/Shaders`
  with Shader Graph (tested on 17.3). Read the imported UV channels in the vertex
  stage. Convert a Unity local point to `(-x, -z, y)` for PointPhase. The motion
  subgraph already returns a Unity object-space offset. Add it to Position in object
  space. Root and Tip on the tint graph take the last two rows of the table.
- **Unreal** uses `from greenware_unreal.behaviours import create_behaviours`
  in the editor's Python console. Call `create_behaviours()` once in a project.
  It creates two editable functions under `/Game/Greenware/Behaviours` and
  refuses to overwrite either. Convert local centimetres to `(x, -y, z) / 100`
  for PointPhase. `MF_GreenwareMotion` returns local centimetres. Apply the
  placement's linear transform, including scale, for World Position Offset.
  `MF_GreenwareTint` supplies the base-colour multiplier.

The [reference shader](../src/greenware/view/behaviours.wgsl) evaluates wind after
sliding, including the change in phase along X. [Native checks](../tests/engines/test_behaviour_strip.py)
measure offsets and tints on a strip. The strip charts plot the shader readbacks.
The three.js and Godot viewport pictures show the moving imported mesh. The separate
plain-import pictures check the stored gradient in all five engines.
