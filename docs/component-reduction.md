# Keep small shells during reduction

One mesh can contain a large panel and several small, closed fasteners.
A simplifier can remove a whole fastener while leaving the panel's border intact.
Both the ordinary `simplify` rule and [guided reduction](retopology.md#choose-collapses-on-a-moving-surface)
now reject a candidate if a connected component disappears, splits, merges
or changes its Euler characteristic. An ordinary reduction keeps the original
mesh when that happens. Check the actual triangle count.

When an ordinary rule rejects a smaller mesh, the build warnings name the
requested level, part, group, both triangle counts and the failed check.
They flag a last attempt that stopped the chain before that level was written.
The summary shows up to four examples and counts any others. If the first
far level saves nothing, the build error includes the first rejection.
For each missed far-level triangle budget the error names the first
rejection on that level, if any. A part that never produced a smaller
candidate adds no warning. Try a larger
fraction in `simplify()` or give small fittings their own group and rule.
These diagnostics belong to the build report. They do not change the bundle.

When a face turns against its vertex normals, `simplify()` tries up to
two local repairs. It keeps the incident triangles, reduces the rest and
checks the whole mesh again. The result can exceed the requested fraction.
If neither repair is safe, the original mesh and a warning remain.

These checks use vertices referenced by the triangles. They weld exact float32
positions across chart and normal splits to measure connectivity. Two surfaces
meeting at such a point count as connected. The emitted vertex rows stay separate.
The boundary check still requires identical undirected edges at the same positions.
For a manifold triangle mesh with V vertices, F faces and B fixed boundary edges,
twice the Euler characteristic equals `2V - F - B`. The reducer checks this per
component so a change in a second shell cannot cancel a loss in the first.

## Preserve contact and retry locally

In a Python preparation script, pass original row numbers to `pinned`.
The reducer keeps every triangle incident on those positions, including
the corresponding rows on the other side of a chart cut. Use this for attachment
lands, contact patches and features whose triangles must remain unchanged.

```python
from greenware.levels.guided import guided_reduce

def reduce_panel(part, poses, attachment_ids):
    r = guided_reduce(part.positions, part.indices, normals=part.normals,
                      uv0=part.uv0, colors=part.colors, values=part.values,
                      joints=part.joints, weights=part.weights, poses=poses,
                      fraction=.45, pinned=attachment_ids, local_retries=4)
    print(r.attempts, r.fraction, r.error_m)
    return r.vertex_ids, r.indices
```

Supply one-dimensional integer IDs used by the original triangles. Gather every
vertex field in `vertex_ids` order, including weights and joint indices. Use
`r.original_indices` to index the unmodified source arrays. For several meshes
pass one dictionary of these arguments per part to `guided_reduce_many`.

* The target fraction applies to the triangles left free. The returned fraction
  measures **all** output triangles against the whole source. Preserving more
  contact or meeting the error limit can leave more triangles than requested.
* `local_retries=0` keeps the usual global retry policy. It can reduce pose
  weight and then try a gentler triangle target. Explicit pins stay protected.
* An integer from 1 through 8 replaces those retries. A failed candidate can
  preserve more original triangles around a facing or UV error, or the complete
  affected component for a topology error. Each retry uses the original pose
  weight and error limit. Only rejected parts go back to the simplifier.
* The free patch has a locked border. After each attempt the original protected
  faces go back in before checking the whole result. If a failure cannot be
  located, nothing new can be protected, or retries run out, the original returns.

Read `attempts` in order. `rest` records a bind geometry or border rejection,
`topology` a component change, `uv` an invalid chart orientation and `pose N`
a facing failure in the zero-based guide. `unchanged` means no triangles
were saved. The last entry is `accepted` or `retained`.

Inspect the original if it is retained. Returning it preserves any existing
faults. These checks do not prove the absence of self-intersections, collisions
between different parts or distortion within a chart. The scaled cost
`error_m` includes attributes and motion. Measure actual two-way surface
distances and clearance after assembly in a pose outside the guide set.
