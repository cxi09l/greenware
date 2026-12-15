# Greenware in Godot

Start with a [bench](../../examples/trailstop/README.md). To test a whole scene,
use [Ridge Lake](../../examples/ridge_lake/README.md). Keep the exported folders together.

## Place the first model

1. Copy [addons/greenware](addons/greenware) to `res://addons/greenware` in a Godot 4 project.
   Enable Greenware under **Project → Project Settings → Plugins**.
2. Open a 3D scene with a root. Choose **Project → Tools → Import Greenware bundle...**.
   Select `bench.gw.json` for one asset or `ridge_lake.scene.gw.json` for a keyed layout.
3. Save the scene, close it and reopen it. Check the placement and look at the original
   material in the editor. For a repeatable engine check, see [matrix](../../docs/engines.md).

A refusal leaves the open scene intact. Read **Output**. A renamed failed folder still
returns `FAILED_BUNDLE`. Inspect the target miss with `picture` or `measure` and rebuild.
For `BAD_BUNDLE`, recover the complete matching revision. Even the first placement
checks `bench.files.json` against the sidecar and every level, including levels too
far away to see. A refusal leaves no partial list in `GreenwareBundle.loaded`.

## An individual asset

From a script, supply the folder containing the sidecar. The returned Node3D starts
detached. This example prepares a replacement without changing the live scene.

```gdscript
const Bundle = preload("res://addons/greenware/greenware_bundle.gd")

func prepare_asset(folder: String, placed: Node3D = null) -> Node3D:
    return Bundle.import_bundle(folder, placed)
```

Keep the old node if the result is `null`. On success, put the new node beneath the same
project-owned transform. Keep project children there too. When saving a scripted import,
set the owner of the asset and its descendants to the project scene root after attachment.
The editor menu handles this for the first placement. Reserve `Scenes.own_scene` for layouts.

- Pass the previous asset of the same name to recover matching surface overrides, garment
  visibility, joint poses and damage state. The caller decides when to remove the old node.
- Use `set_surface_override_material` for a local choice, or pass `null` to clear it. If
  an overridden slot disappears, matches more than once, or a mesh material masks a surface override,
  the reader refuses the change. Import a separate copy without `previous` to decide
  how to transfer the paint. Check each far level before removing the placed asset.
- `Bundle.set_slot_visible(asset, "coat", false)` hides that slot on every level.
  Pass `true` to show it. The return value counts matching meshes. All levels use one skeleton.
- `Bundle.set_damage(asset, state)` selects a name from `gameplay.damage`. It checks
  every level before switching pieces. On `false` read **Output** and keep the old state.
  Collision stays on the shared frame.

## Pose a moving part

Use the key under `asset.get_meta("greenware_sidecar").joints`. For the
[Pipit truck](../../examples/pipit/README.md) this lowers the tailgate halfway.

```gdscript
if not Bundle.set_joint(asset, "tailgate", -45):
    return  # Keep the current pose and read the reason in Output.
```

Pass absolute degrees for a hinge and metres for a slide. Zero restores rest.
Calling twice with the same value has no extra effect. All levels must have
the original joint and the value must fit its limits before anything moves.
Sockets and moving colliders follow their joint on the full-detail level.

Save the project scene as above. After reopening, a revision applies the saved value
around the new pivot. A tighter limit that excludes that value, a changed axis on
a posed joint or a manual transform that disagrees with the saved pose stops the
replacement. Keep the original or choose a value on it with `Bundle.set_joint`
before retrying. A placement made before the reader recorded rest poses cannot
recover or detect hand edits to joints. Import alongside it and compare first.
Give moving parents and children explicit keys. Reconnect any socket attachments
after replacing the asset.

## A keyed scene

Give every placement a stable `key` in the Python scene. Repeated copies of one asset need
distinct keys. Name the place by its role so that inserting another lamp leaves both names intact.

```python
lamp = scene.asset("street_lamp.gw.py")
scene.place(lamp, key="west_lamp", at=(-5, 0, 0))
scene.place(lamp, key="east_lamp", at=(5, 0, 0))
```

If `matrix` reports missing keys, add just those keys to the program, rebuild the scene
and retry `greenware matrix --bundle out/market_street --engines godot` with your bundle path.
Keep the scene sidecar, GLB and assets folder together. The returned root starts detached.

```gdscript
const Scenes = preload("res://addons/greenware/greenware_scene.gd")

func add_region(folder: String) -> Node3D:
    var region := Scenes.import_scene(folder)
    if region:
        add_child(region)
        Scenes.own_scene(region, self)
    return region
```

Use your saved project root as owner, so its PackedScene includes the placements.
Each character has a separate Skeleton3D. The body and clothing meshes inside a placement
use that skeleton. Moving parts keep their pivots and sockets. Scenes load at full detail, at rest.
Use the individual asset path for clips, automatic far levels, collision and project role bindings.

Only clothing declared with `asset.slot(...)` can be hidden separately. In the
[depot test](../../tests/engines/test_mixed_scene.py) the jacket has a `coat` slot on
each character. The [Aurora Pass porter](../../examples/aurora_pass/porter.gw.py) has a
painted coat integrated into the body. Check the number of matching meshes before
assuming the outfit changed.

```gdscript
func hide_depot_coat(region: Node3D) -> bool:
    var person := region.get_node_or_null("milo") as Node3D
    return person != null and Bundle.set_slot_visible(person, "coat", false) > 0
```

Call `Scenes.update_scene(region, revised_folder)` on that same root. Success returns true.
The helper keeps the placement nodes, renamed objects, children, transforms you moved, visibility
and surface overrides. It refreshes untouched transforms and shared meshes. On false, keep the
placed root and follow the error in Output. A retired key must first be moved out of the root.
An open hinge follows the revised pivot. A different hierarchy, rest skeleton or clothing layout
requires a fresh key. Move the original placement outside the imported root to keep it separately.
Keep shared geometry and materials as imported. Use surface overrides to customise a copy.
Edits to shared mesh arrays or surface bindings stop the revision. In-place texture pixel edits
are outside this comparison. Keep custom textures in project-owned materials.

For lighting, `Scenes.scene_environment(region)` returns a detached WorldEnvironment and its sun
or null for no suggestion. Keep your own settings, copy selected properties, or add the returned node
to an empty world and set its owner and its sun's owner for saving. Free an unused detached node.
An update leaves any lights you already placed alone. See [Ridge Lake](../../docs/terrain.md).

## Check normal and occlusion maps

Inspect the imported `StandardMaterial3D`. The normal map uses its own
scale. Godot 4.7 has no corresponding slider for glTF occlusion strength.
The helper blends the red channel toward white on a separate copy before
binding project materials. A strength of zero gives white, a strength of
one retains the original. The roughness and metallic channels stay intact.
`ao_light_affect` controls direct lighting and stays unchanged.

The matrix reports the active maps and their sizes. It lists
`occlusion_strength` under `not_read` because the converted image has no
independent strength setting. To adjust it, revise the source or use a
project shader.

## Use your own materials

1. Choose **Project → Tools → Greenware roles...**. Keep the new role list at
   `res://greenware_roles.tres`. In the Inspector, add the exact role name and a
   material saved as its own file under **Materials**.
2. Import the model. For existing assets, choose **Project → Tools → Bind Greenware
   materials by role** after each change. Open the asset's own scene to bind a shared
   instance, then save it. **Output** tells you which file to open.
3. For one placement use **Surface Material Override**. It survives rebinding. Use
   `leaf_TwoSided` for a two-sided leaf and disable **Cull Mode**. Case matters.

An unmapped role keeps the authored material. Move materials with Godot's FileSystem
panel to keep the list current. If a file is missing, open the scene, bind again to
restore the authored material and save. For meshes saved to separate files, import
the bundle again into the scene before binding. See also [behaviours](../../docs/behaviours.md).
