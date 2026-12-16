# Verification and Engine Importers

## What `check()` compares

- The bundle's exact file inventory (`<asset>.files.json`) and the sidecar link digest inside every GLB.
- A deterministic rebuild: rounded positions (0.1 mm), normals, UV0, `COLOR_0`, named values (`TEXCOORD_1..3`),
  indices, nodes, joints, bones, inverse bind matrices and test clip keys.
- Emitted glTF material definitions and the SHA-256 of each embedded PNG texture (`MaterialChange`).

## What `matrix()` compares in each engine

The five GLB readers write `receipt.json` and `picture.png` for comparison with the bundle.

- **Blender:** the `greenware-blender` GLB importer, keeping UV0..UV3, `COLOR_0`, embedded PBR textures, double-sided
  materials, moving nodes, sockets, armature and skin, the test clip, and wire collision proxies.
- **three.js:** Chrome's WebGL `GLTFLoader`: geometry, materials and textures, `COLOR_0`, UVs and skinning.
- **Godot:** the native `GLTFDocument`: UV sets (TEXCOORD_3 through `CUSTOM0`), materials, nodes, sockets, skeleton
  and collision.
- **Unity:** `glTFast` and `GreenwareBundle.cs`: geometry, materials, joints, sockets, humanoid or generic rig, and
  colliders.
- **Unreal:** the Interchange/GeometryScript importer and `greenware_unreal`: full-precision UVs, role material
  instances, skeletal meshes, sockets and collision.

The matrix also compares these results from the GLB readers.

- **Names,** as the engine reports them after import: the asset's node and each moving part's, each material slot,
  each attachment point and each collider, with what each hangs from. A name missing, extra, renamed, under the wrong
  parent or held twice is a mismatch that names the thing and the engine.
- **Pictures:** each engine draws the sheet's front, right and top views with the sheet's camera and light
  (`sheet-front.png` and the others beside its receipt). The outline, each part's cover, a see-through part's
  coverage, each part's mean colour and hue, and the view's overall light are compared with the sheet's; a
  difference past the allowed one names the view and the part. The answer says what each engine compared and which
  parts were left out and why (a metal part's colour, a part too small to measure). The allowed differences are outline 15%, cover 90%, colour 60 of 255, hue 20 degrees, brightness 0.55 to 1.9, light gain 0.70 to
  1.6, see-through level 5%. Each engine draws the views in look-1's own light, so a colour difference means
  the part is drawn otherwise. The check finds a part missing from the outline, a view lit far off, a part painted
  much darker or lighter, or a part whose colour or clear hue is plainly another. It does not find a part in the
  wrong place inside the silhouette, or missing in front of another, where the colours are alike; anything seen only
  from behind, the left or below; a metal part's colour; pieces under about 120 px; or glass of alpha 0.95 or more
  drawn solid.
- **Missing comparison pictures** leave the result unverified and fail the engine. If an older importer
  omits `sheet_views`, use the importer packaged with this version and rerun `matrix`. The engine also
  fails if Greenware cannot prepare the comparison. Unreported names are listed separately.

## Common mismatches

- **Roles or bones that differ only by case:** Unreal ignores case, so they collide; make their lowercase forms
  unique.
- **Gray fallback:** an undeclared material name; declare it with `asset.material(...)`.
- **`flush_faces`:** coplanar faces of distinct parts facing the same way; move one 2 mm or more, or `join()` them.
- **A part's colour or outline differs from the sheet in one engine:** that engine draws the part otherwise than
  the sheet shows it (a see-through material drawn solid, a material on the wrong part); compare its
  `sheet-<view>.png` with the sheet before trusting either.
- **Saved work.** Load the revision beside the placed asset. Keep placement and joint keys, socket
  names and material slots stable. Two slots can share a role. In three.js and Godot, assign a
  separate material to the intended mesh or surface. Recheck that surface at each distance,
  including on moving parts, garments and damage states. If the reader refuses a replacement,
  keep the old object and compare a separate import. Save and reopen before retiring the original.
- **Blank Studio lettering.** Use the editable model and an opaque base colour map up to
  2,048 pixels per side. Restore the model after reopening. Compare the front and side
  views of the latest build. Check `base_map_source` for a project texture or a cleared
  map before changing an atlas. A single-level preview uses only the tint.
