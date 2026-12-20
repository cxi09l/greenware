# Deliver a model and verify the import

Work in a scratch project first. Use the [bench](../README.md#build-a-bench) for one prop and
[Ridge Lake](../examples/ridge_lake/README.md) for a scene. Keep the last working delivery
until the revised object has been saved and reopened in the game.

## Configure the installed tools

Use the [installed wheel or checkout](installation.md). The matrix runs the actual readers. It needs the editor
or browser executable and permission to create disposable projects. `init` can record target
names even when the corresponding software is missing.

| Matrix name | Executable setting | Key in `engines.local.json` | Integration guide |
|---|---|---|---|
| `three` | `GREENWARE_CHROME` | `chrome` | [three.js and local or in-memory loading](../importers/greenware-three/README.md) |
| `godot` | `GREENWARE_GODOT` | `godot` | [Godot add-on and scripts](../importers/greenware-godot/README.md) |
| `blender` | `GREENWARE_BLENDER` | `blender` | [Blender add-on and saved edits](../importers/greenware-blender/README.md) |
| `unity` | `GREENWARE_UNITY` | `unity` | [Unity editor package and role bindings](../importers/greenware-unity/README.md) |
| `unreal` | `GREENWARE_UNREAL` | `unreal` | [Unreal editor Python and saved maps](../importers/greenware-unreal/README.md) |
| `roblox` | `GREENWARE_ROBLOX` | `roblox` | [Roblox Studio model, restoration and mesh checks (verified on Windows)](../importers/greenware-roblox/README.md) |

An environment variable overrides the file. Put the JSON file in
the directory you run from or the workspace root. Use forward slashes and paths to
executables (on macOS, the program inside each `.app/Contents/MacOS/` bundle). Omit tools you do not have. See [point Greenware at your editors](installation.md#point-greenware-at-your-editors) for Windows, macOS and Linux examples and [editors on each system](installation.md#editors-on-each-system) for platform availability. This Linux example assumes the executables are in `/usr/bin`.

```json
{
  "chrome": "/usr/bin/google-chrome-stable",
  "godot": "/usr/bin/godot",
  "blender": "/usr/bin/blender"
}
```

Run `greenware discover --capabilities` to check the active workspace. For three.js install
Chrome and the Python Playwright dependency. The checkout setup includes
Playwright. For a wheel, install [the `three` extra](installation.md#add-only-what-your-task-needs). Godot needs a graphical session for pictures. For Unity, point to the editor
executable. For Unreal, use `UnrealEditor-Cmd` on Windows and macOS, or `UnrealEditor` on Linux, with rendering available.

## Read a bundle in the game

```sh
greenware export --bundle out/bench --out delivery/bench --runtime
greenware matrix --bundle delivery/bench --engines three godot blender
```

`export` uses the exact destination. `stamp` adds an outer folder with a receipt. Select
the folder containing `bench.gw.json`, `bench.files.json` and the GLBs. A plain GLB is useful
for inspection but does not carry the whole integration contract.

For a revision, export to a fresh folder. Import from that folder after the copy
finishes. A near model from this morning and a far level from yesterday can look
the same up close. The reader checks the file inventory and each GLB’s link to
the sidecar even on first placement. If the files disagree, keep the working model
and export again. Editing a hash in the inventory cannot repair the link.

A new workspace starts with no external readers. Choose one for a single check with
`--engines godot` or save a choice in the workspace with `greenware targets --use godot`.
Without `--engines`, the matrix checks the declared GLB readers. If the workspace also
targets Studio or s&box, `separate_targets` lists the extra checks. A passing comparison
covers only the engines listed in `engines`.

- Inspect the model from the front, top and side. Open each reader’s picture named in the result.
  For two or more readers, look at the comparison sheet in `matrix/matrix.png`. Read every mismatch even when the model looks plausible.
- When a three.js asset fails only measured picture comparisons, Greenware repeats the
  comparison once at 1024 pixels on the same GLB. Both readings stay visible.
  A [sparse outline or hue sample](sampling.md) can pass with a warning if the
  larger view reliably resolves it. Other failures still stop the check. See `checks.sampling_recheck` on
  the engine report for the second reading. If only the smaller view fails, inspect
  thin edges, shared pixel counts and neighbouring colours before changing geometry
  or paint. Scenes already use 1024 pixels. Missing files and structural errors get no retry.
- Check the receipt for each loaded GLB's SHA-256 and size. Missing comparison views count as a
  failed picture requirement. Small areas or metallic finishes can have individual measures
  left out. Read those exclusions separately.
- Use `--engines roblox` explicitly. Studio's local comparison samples the loaded editable
  mesh with rays. It checks geometry at rest and [opaque base colour maps](../importers/greenware-roblox/README.md#bring-lettering-and-painted-surfaces-into-studio).
  It cannot certify viewport shading, alpha
  ordering or animation. Reopen an unpublished place and run the documented restore step.
- For [s&box](sbox.md), use `greenware importers --sbox out/bench --out scratch/Assets` with a
  closed, local scratch project. It has a separate [compiled-model check](sbox-editor.md).
  It accepts static assets and reports what was left out. Keep animated work on another path.

## Copy the project helpers

Run `greenware importers --all-helpers --out out/importers`. Add `--json` for the exact
paths. Existing identical files are reused. If a project file differs,
choose a fresh directory and review the local edits before replacing it.
Use `importers(all_helpers=True, out="out/importers")` in the SDK or set
`all_helpers` to `true` in the MCP tool. Omitting that option writes only
the Blender add-on and the Unreal Python package.

| Result key | Use the returned path |
|---|---|
| `blender` | Install the zip from Blender's add-on preferences. |
| `unreal` | Copy the Python package to the project's `Content/Python` directory. |
| `unreal_probe` | For native skin checks, compile the supplied source with your editor's [RunUAT](../importers/greenware-unreal/README.md#inspect-a-placed-skeletal-mesh) and set `GREENWARE_UNREAL_PROBE` to the build output. |
| `godot` | Copy the add-on directory to `res://addons/greenware` and enable it. |
| `unity` | Select the folder's `package.json` in Package Manager. The manifest declares glTFast. |
| `three` | Install the package by local directory in a project with a compatible `three` peer dependency. |
| `roblox` | Use `capture.py` and its companion scripts with Studio. Generate the model script with `greenware roblox`. |

For a standalone [s&box export](sbox.md), use the separate `--sbox` option
above. That call writes only the ModelDoc sources and their manifest.

## Moving parts

Try the [Pipit truck](../examples/pipit/README.md) to check a moving part through a revision.
Use [three.js setJoint](../importers/greenware-three/README.md#pose-a-moving-part) or
[Godot set_joint](../importers/greenware-godot/README.md#pose-a-moving-part) on the asset root.
Use the key from the sidecar and an absolute angle in degrees or distance in metres.
Inspect the nearest and farthest versions, a socket and its collider. Save the placement,
reopen it and load the longer truck with the previous asset. Keep the game holder and
attach the replacement only after it succeeds.

## Scenes

A scene folder has a `.scene.gw.json` sidecar and one subfolder per asset variant under
`assets/`. Repeated placements share the underlying asset. A scene comparison inspects
full-detail placement at rest. Use an individual asset folder to test its other levels,
mechanical movement and deformation.

| Destination | Whole scene | How to approach a revision |
|---|---|---|
| three.js | Static and mixed layouts | Update a static layout by key. Load a separate root for a mixed revision. |
| Godot | Give every placement a key | Keep compatible hierarchy, skin and rest skeleton. Save the scene with owners assigned. |
| Blender | One collection and independent [Actions](../importers/greenware-blender/README.md#play-an-authored-animation) per rig | Revise geometry against the original motion. Keep project paint, edited Actions and controls. |
| Unreal | Instanced static meshes | Check the saved map. Use separate imports for a moving assembly or a character. |
| Unity, Studio or s&box | Use individual supported assets | Use the placement data in the game. Check the target's limits before moving a layout. |

For the static scene in the [terrain guide](terrain.md), use the following with the named tools installed.

```sh
greenware matrix --bundle out/ridge_lake --engines three godot blender unreal
```

Keep game lighting unless you deliberately apply the detached [environment suggestion](terrain.md#give-the-game-a-choice-of-light).
The fixed comparison light is useful for spotting surface changes across revisions.

## Rehearse an update

1. Place a model away from the origin and rotate it. Give one material role a project-owned
   override. Add a local child or marker if the importer supports it. Save and reopen.
2. Record the object identity, transform, attachments and override. Try an incomplete copy
   in the scratch project. A refusal should leave the good model intact.
3. Build a dimension change under the same asset name. Run
   `greenware check --bundle studies/bench --against out/bench`. For the Blender and
   Unreal `greenware update` commands, supply the **full original and revised author
   bundles**. A runtime export lacks the author records and gives `RUNTIME_ONLY`.
   For a game that consumes runtime folders, export the revision to a fresh destination.
   Follow the target guide to apply the change or adopt a replacement object.
4. Save and reopen again. Check the changed dimension on the live geometry, then verify the
   recorded project edits. A transform alone cannot prove that the new mesh arrived.
5. If the helper refuses a project edit it cannot preserve, keep that file. Open the new
   version beside it and transfer only the changes you intend.

For Blender's in-place geometry update, use the [width-only bench](../importers/greenware-blender/README.md#revise-an-installed-asset).
The blue study changes the authored paint too. Blender keeps that change separate from
material overrides made inside the project.

`FAILED_BUNDLE` means a target was missed. Look at the failed build with `picture` or
`measure` and correct the asset. `BAD_BUNDLE` can mean mixed files, changed geometry or
damaged metadata. Recover an entire matching folder from the [collection](collections.md).
Renaming a failed folder cannot make it importable.
