# Local s&box models

Build [the bench](../README.md#build-a-bench) with the checkout and export all three levels.
Use a scratch project's `Assets` folder. Close the project in the editor before writing or
revising sources. Greenware does not open the editor, change a scene or upload anything.

```sh
greenware importers --sbox out/bench --out scratch/Assets
```

The Python call is `greenware.importers(sbox="out/bench", out="scratch/Assets")`.
MCP uses the same two arguments on `importers`. Include `sbox` in the workspace's
`greenware targets --use` list to advertise that tool. The default targets stay the same.
Omitting `sbox` exports the Blender and Unreal packages.

Open `models/greenware/bench/bench.vmdl` in the scratch project's
[Model Editor](https://sbox.game/dev/doc/editor/model-editor). Keep the other files with it.
The paths inside the model start at `Assets`. Renaming that folder's children breaks the links.

- The **VMDL** refers to one editable **OBJ** mesh and remaps each material slot to a **VMAT**.
  Keep the accompanying MTL with the OBJ. It declares the names used by the material remaps.
  PNGs supply base color, roughness, and any metalness or opacity maps. A flat material
  uses tiny constant images. Color factors multiply the texture in linear space.
- Each **far level** has a separate model, such as `bench_far1.vmdl` when present.
  Choose the model manually. No automatic switching is set up.
- **greenware.sbox.json** records the source bundle generation, model paths, material slots,
  rest attachments, per-level bounds, surface area, triangle counts, omissions, preserved
  files and hashes. These numbers describe the exported sources. Check native compilation
  and the model in the editor separately. The `matrix` operation has no s&box runner.

The bench produces `bench.vmdl`, `bench_far1.vmdl` and `bench_far2.vmdl` with 972, 204 and
192 triangles. Its sockets have resting frames in the manifest. Check collision and
switching in the game separately. The [editor probe](sbox-editor.md) checks a compiled
full-detail model, including a revision on disk.

## Revising an asset

Rebuild the bundle and run the same command again. The model keeps its path and unchanged
files keep their timestamps. Greenware checks the bundle inventory and all levels first.
Missing files, changes to a generated model, mesh or manifest, conflicting names and
filesystem links stop the update. Keep your edits and choose another scratch folder to
compare the new sources. A failed write rolls back the previous sources.

Editing a generated VMAT **or one of its PNGs** hands that material and all its images to
the project. Later exports leave the whole set in place and list it under `preserved`.
To get freshly generated material files again, export to a clean scratch folder. Keep
compiler output and scene files outside the source inventory. Unrelated files are left alone.

## What to check

Use a lopsided asset first. The OBJ keeps glTF axes and stores positions in inches.
ModelDoc rotates these into s&box coordinates, with X forward, Y left and Z up.
The GLB position `(x, y, z)` becomes `(z, x, y) / 0.0254` in the compiled model.
Normals use the same rotation. The OBJ keeps winding and stores the first UV set with
V measured from the bottom.
Check attachment position and rotation, outward faces, a patterned texture, and material
bindings in the editor. After a revision, reopen the same placed model and check the
changed dimension and retained project material.

Only one static asset is exported. Rigid parts and attachments are baked at rest.
Skins, animations, morph targets and damage states are refused. For a breakable prop,
build just the state you want as its own static asset. Greenware reports skipped data, including
extra UV sets, vertex colors, named values, gameplay and collision, material glow, joints,
behaviors and project material bindings where applicable.

## Local editor results

In s&box 26.12.11, [the Windows editor check](sbox-editor.md) confirmed 48 triangles,
four material bindings, positions, normals, winding and first UVs on the asymmetric
frame. A saved box retained its object ID, transform and material override after a
damaged revision was refused, then after its width changed from 40 to 70 cm.
Each stage opened the saved scene in a separate editor process. Texture appearance,
attachment frames, far models and play mode remain unverified.
