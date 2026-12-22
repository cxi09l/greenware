# Humanoid retopology and decimation

## Find the triangles worth replacing

Build a source bundle and a separate game candidate with the same outfit, pose, camera, lighting and export options. Count triangles by Greenware part or GLB material. Record file size, vertices, material primitives and slots separately. A vertex can be duplicated at a hard normal or UV seam. A reduction can cut the index count without saving a single material draw.

Keep a visual baseline for the most demanding views and for each exposed joint, face and garment edge. Fix broken silhouettes, duplicate surfaces and bad weight transfer at source. In layered clothing, check what is consistently covered across the supported poses and outfit swaps. Hide covered body faces per outfit and retain geometry needed by other outfits and the collision rig.

## Rebuild regular bands and joints

Use `greenware.retopology.resample_loop` to preserve landmark vertices in ordered sections. Pass the matching offsets of those pins to `bridge_loops`. Both loops must wind the same way. Use `flip=True` if the bridged surface reverses the source's outward winding. Keep support rings near the joint and at openings where a sleeve, cuff or boot has to meet it.

For a surface already sampled on a chart, choose the geometry rows after evaluating the source fields. The Saltline neck band samples a body and jaw envelope on a dense tilted chart, then assembles a coarser mesh from the chart rows. Its circumferential seam and cardinal vertices stay fixed. The same source vertex selection carries the RGB and alpha fields. Weights are rebuilt from those selected positions using the same weight function. Changing the chart used to fit the original envelope would also change the fade and the surface being compared.

When the new topology uses new vertex positions, use `project_surface` to transfer continuous data across one isolated patch with a distance limit. Project the correct shell and side of a seam. Transfer separate named weight columns, discard all but the four strongest, and normalize the result. Preserve matching values at duplicated seam vertices. Audit fit against adjacent meshes after packing the GLB weights.

## Decimate where the existing flow holds up

Prepare the candidates in a script beside your modeling workflow. For a skinned part, get `positions`, `indices`, `normals`, `uv0`, `colors`, `values`, `joints` and `weights` from `greenware.read(bundle).part(id)`. Pass the available arrays to `greenware.levels.guided.guided_reduce`. The transforms must be bind-to-posed, with one matrix per joint in the part's joint order and the same space as `positions`.

- Start with representative samples of real movement. Include bent elbows and knees, a planting frame, and a material or garment contact. Hold out at least one action or phase. `Skeleton.from_built` can produce controls when you have authored rotations. When collecting an external runtime pose, convert both ends of each matrix into the exported part basis and remove locomotion that only translates or rotates the whole character.
- Pass `pinned` as source vertex IDs around cuffs, seams, facial details, feet and other contacts where you need to keep incident triangles. Pick pins against the cut or exposed patch instead of pinning all vertices of any part that touches it. With `local_retries=4`, Greenware can protect a failed neighbourhood and try again.
- Gather every vertex channel with `result.vertex_ids` and use `result.indices` on those gathered arrays. Use `original_indices` only with the original source indexing. Record `result.fraction` and `result.attempts`. A `retained` result still contains the entire original part. `error_m` is a weighted reduction cost that includes attributes and motion. Measure surface separation with the exported meshes.
- If a candidate fails the rest or pose check, inspect the failing patch in the same pose. A source skin can already fold before reduction. Fix its weights or topology, or split the surface into patches that you can validate separately. Raising the triangle target can be appropriate when narrow loops or an attachment need more resolution.

## Qualify the delivered mesh

- Compare matched front, profile, and three-quarter views close up and at playable distance. Compare eyes, jaw, neck seam, hands, footwear and the hair outline. Check glass, alpha and tint under the same lighting.
- Inspect the support leg and elbow through contact and through a held-out bend. Run `greenware.retopology.audit_motion` for builds with clips. For procedural motion, capture the equivalent samples from the actual player. Sample between pose landmarks, then check outlines, clipping and fold direction in the destination renderer.
- Test wardrobe swaps, cloth paint and collision against the reduced export. Preserve names, slots and all simulation fields. A smaller silhouette error in the neutral view does not establish the fit of a moving sleeve.

## Cut draw calls before triangles

Count draws per character first. Each material in each slot costs one draw, and again in every shadow map. Saltline's figures started at 90 and 93 draws, almost all of them small opaque materials that differed only in colour, roughness, metalness or glow.

- Merge those into one material that reads its values from a small palette texture. Keep separate only what needs another blend mode.
- Keep a separate mesh for each slot the player can take off, and for the hands if the player curls the fingers. Merging a slot into a single mesh can change its parent, and code that finds parts by name then stops working without an error.
- Remove surface that no supported outfit can show, and write down which slots must then never be hidden.
- Merging and removing hidden surface took Redline to 8 draws and 150,361 triangles, and Afterglow to 9 draws and 132,928, with no visible change at close range.
- Judge lower levels at the size they will be seen. Saltline's middle level, about 38,000 triangles, tears visibly at 420 pixels tall and holds up below 200.

## Saltline example

`detail` sets how finely the character is built. Compare two levels with everything else the same.

```sh
greenware examples --copy example:saltline --out programs
greenware build --program programs/saltline/redline.gw.py --params '{"detail":"source"}' --out out/source
greenware build --program programs/saltline/redline.gw.py --params '{"detail":"web"}' --out out/web
```

A triangle budget and a passing rig test do not show that a garment fits. Look at the hips, legs and shoulders of the dressed character in motion before you accept a level.

For an outfit with an established look, select its original garment parts for the source comparison. Preserve the open-front collar profile, overlapping fabric, cuffs, seams and hardware before choosing what to collapse. Rebinding fitted garments to another rig needs another fit check in motion. A styled replacement and a reduction of an existing outfit are different deliverables.
