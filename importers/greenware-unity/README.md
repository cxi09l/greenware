# Greenware in Unity

Use this editor package for individual assets. For a generated layout, import the
individual variants from `assets/` and arrange them in your project. Use the ordinary
runtime copy without web compression.

## Import the bench

1. Build and [export the bench](../../README.md#build-a-bench). In a Unity 6 scratch
   project, open **Window → Package Manager → + → Install package from disk**.
   Select [package.json](package.json). Let Unity resolve `com.unity.cloud.gltfast` 6.21.0.
2. With a scene open, choose **Greenware → Import bundle...** and select `bench.gw.json`.
   Place it, assign an override and save. Reopen the scene and check the object and its
   materials before integrating it into a game.
3. Run `greenware matrix --bundle out/bench --engines unity` to check the editor in a
   scratch project. See the [engine setup](../../docs/engines.md) for the executable path.
   If the package is missing, resolve it in Package Manager before retrying.

The editor check uses the file path and GUID for a saved material. For an
in-memory material or a skeleton root it uses an ID valid for that editor
session only. The [Pipit truck](../../examples/pipit/README.md) gave identical
comparison pictures in Unity 6000.3.29f1 and 6000.7.0b6. Use the same editor
version throughout a saved game revision.

Keep `bench.files.json`, `bench.gw.json` and every GLB together. Before creating
anything, Unity checks the sidecar and each level against the file inventory.
Each GLB must also point to that same sidecar. For `BAD_BUNDLE`, restore the whole
folder or rebuild it. A renamed failed build still returns `FAILED_BUNDLE`.
Inspect the missed target with `picture` or `measure`, then rebuild.

## Read a comparison

The front, right, top and far views use the same ambient light and reflection
colours as the Greenware sheet, sampled above, below and at the horizon.
Unity draws the live materials at four positions per pixel. Greenware applies
the neutral display curve to each high dynamic range sample before combining
them. This keeps narrow bars visible and avoids tinting dark surfaces with the
editor skybox. The perspective picture and your game's lighting are separate.

## Check normal and occlusion maps

On glTFast’s built-in metallic and roughness shader, inspect
`normalTexture`, `normalTexture_scale`, `occlusionTexture` and
`occlusionTexture_strength`. The shader reads the red channel for occlusion.
The matrix also checks the shader keywords `_NORMALMAP` and `_OCCLUSION`.
Turning a feature off leaves its texture assigned but the receipt shows
the map as inactive. A custom shader may expose other property names.

## Use your own materials

- Choose **Greenware → Roles**. Keep the list at `Assets/GreenwareRoles.asset`.
  Enter the exact, case-sensitive role name and a material for each entry.
- Import the bundle, or choose **Greenware → Bind materials by role** for existing
  scene objects. Repeat after editing the list. The Console reports unmapped names.
  Unmapped roles use the authored material.
- For a two-sided leaf, supply a material that renders both faces under `leaf_TwoSided`.
  To override just one object, assign its material directly. Rebinding respects the choice.
  A transferred override stays in place even if the role temporarily uses the same
  material. To follow the role again, set the slot to **None** and bind again.
- Moving or renaming a material in Unity preserves the reference. After deleting a
  material, bind again to restore the original.

## Revise a placed model

The menu creates a new object. To pass along compatible overrides, use an editor script
in an `Editor` folder. This method belongs in a class with `using Greenware;`,
`using UnityEngine;` and `using System.Threading.Tasks;`.

```csharp
static async Task<GameObject> PrepareRevision(string folder, GameObject placed)
{
    return await GreenwareBundle.Import(folder, previous: placed);
}
```

Older scripts can still pass a sidecar. Unity always reads the verified copy in
the folder. Use the same asset name. Keep the old object until the new geometry,
active state and material choices check out. Keep the placement, game logic and
attached children on a project-owned parent. Adopt the new child explicitly,
mark the scene dirty and save it.

An override needs one matching slot on both objects, at the same level and on the
same moving part, damage state or clothing item. If a painted slot disappears or
matches more than once, Unity refuses the revision and removes the new object.
Restore the slot in the source and rebuild, or choose **Greenware → Import bundle...**
and assign the material to the new object yourself. Unpainted slots can change.

Older imports without a role record need their personal overrides reapplied.
A removed active damage state requires a separate import.

## Control the model

Call `GreenwareSwapSlot.SetVisible(root, "coat", false)` on an imported character to hide
its coat at every distance. Pass `true` to show it. The return value counts matching meshes.
Each skinned renderer uses the same bones on that character.

For a damage-enabled model use `GreenwareDamage.SetState(root, name)` from the
`Greenware` namespace. Supply a state in `gameplay.damage`. An unknown name throws
before switching. This changes visibility at all distances and leaves frame collision
and attached Greenware props alone.

## Limits

Role binding is supported on objects placed directly in the scene. Prefabs and prefab
instances are unqualified. To use an asset in several scenes, import the bundle in each,
bind the materials and save.
