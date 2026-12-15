# Edit a closed mesh

Run this study from the [checkout](../README.md#build-a-bench). Compare the mineral
band and the flattened foot in the two sheets before adopting the new mesh.

```sh
greenware build --program tests/fixtures/moraine.gw.py
greenware build --program tests/fixtures/moraine.gw.py --params '{"edge":0.09,"erosion":0.4}' --out studies
greenware check --bundle studies/moraine --against out/moraine
```

Use `geom.smooth_mesh` and `geom.remesh` on one outward, watertight piece before
painting it or splitting UV seams. Both take positions and triangle indices and return
a new pair. Both need the optional `skin` extra for libigl. The development environment includes it.

```python
p, f = geom.smooth_mesh(positions, indices, amount=.25, iterations=2)
p, f = geom.remesh(p, f, edge=.075)
a.part(mesh(p, f), group="stone", material="slate")
```

An amount of .25 moves each vertex a quarter of the way to the average of its
neighbours on each pass. Thin features can shrink. Remeshing splits edges at their
midpoints and collapses short ones until the mean length is within 10% of the
request in metres. Individual lengths vary. Edit near the origin for small details,
then move the part with `at=`. Use shared indices, one per point. Both helpers
check closure and orientation. Check for self-crossings after large edits.

[The boulder example](../tests/fixtures/moraine.gw.py) varies the surface before
smoothing, brings its foot to the ground and paints a mineral band after remeshing.
