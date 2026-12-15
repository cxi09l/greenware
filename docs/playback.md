# Check an imported bend

A weighted lining can cross its outer panel when a reader rounds bone shares.
A smooth animation and a correct bind pose can hide the problem. Compare
the same corner after bending in the game.

## Repeat the check

[The playback fixture](../tests/test_imported_playback.py) builds two
panels 0.9 mm apart. At the measured edge, 600 mm from the hinge, they
follow the moving bone by 49.98% and 50.02%. The build changes only the
[weight precision](weight-precision.md). The authored tracks rotate the
hinge 90 degrees in `bend` and move it 200 mm in `lift`. Both return to rest.

In a checkout with the [chosen reader](engines.md) installed, run one at a time.

~~~sh
python scripts/one_at_a_time.py python -m pytest -s -q tests/test_imported_playback.py -m three
~~~

Replace `three` with `godot`, `blender`, `unity` or `unreal`. Use the project
Python. The test opens scratch projects and prints a report for each reader.

- `error_mm` is the largest distance between any sampled vertex and its
  corresponding point deformed from the decoded GLB. Both actions are sampled
  at 0.25 seconds, between keys, and 0.5 seconds, at maximum travel.
- `decoded_gap_mm` and `engine_gap_mm` measure separation along the normal
  to the reference bend at the far corner. A negative value means reversed
  layers there. This is a signed clearance at one pair of vertices. It does
  not test continuous collisions across the surface.

Three.js uses AnimationMixer and SkinnedMesh.getVertexPosition. Godot seeks
an AnimationPlayer and bakes the posed mesh. Godot needs a rendering device
for this check, so the probe opens a window offscreen. Blender evaluates named Actions
and the armature modifier. Unity samples the clip and calls BakeMesh. Unreal
reads evaluated component vertices with GreenwareSkinProbe. This exercises
the actual importers independently of the diagnostic `test` sweep in matrix.
Use your own project to check retargeting, game-specific bone limits, scale
changes, compression settings and motion blending.

## What to expect

A right-angle bend leaves +0.297 mm signed clearance with exact shares.
Rounding before export changes the predicted gap to −2.691 mm at 8 bits
and +0.287 mm at 16 bits. The test computes this prediction independently
of animation playback and checks both builds against their decoded values.

On Windows, the three.js, Godot, Blender, Unity and Unreal probes retained those
signs with both formats. The earlier Unreal 5.9 helper lost the extra
precision and gave −2.691 mm even for a 16-bit build. With the updated
[Unreal importer](../importers/greenware-unreal/README.md#inspect-a-placed-skeletal-mesh)
the same pose measures +0.287 mm. Reimport to a new destination before
comparing against an older project. A previously saved sequence may have
different compression settings.

Roblox Studio's editable mesh route uses byte weights. Fit the layers with
the [Studio helper](../importers/greenware-roblox/README.md) before relying on a
gap this small. The s&box exporter supports static meshes only. Neither is
part of this GLB playback test.
