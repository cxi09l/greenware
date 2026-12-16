"""Solids as closed meshes through manifold3d: cut, join and intersect (M0-12, M1-03).

Each shape is welded by position into a closed manifold, carrying its normals, UV0, named values and vertex
colours as properties, in float32 as the GLB stores them. Every face of a result comes from one operand's
surface, so it keeps that operand's properties; where the surfaces meet, manifold3d interpolates them inside the
face they came from. Join and
intersect are taken with credit from Antigravity's bad70d8.

Implementation choices:
- an operand without a named value gives 0 there, and one without colours gives white, as when parts of one
  material are merged; a value or colours that only operands leaving no face named are dropped;
- a cut's opening is lined with the cutting shape's faces, so it carries that shape's values and colours;
- two corners within three ten-millionths of the result's size of each other are one (M2-04: held in 32 bits they
  opened the surface, and a hole through a ball's poles was refused). A join of shapes with values or colours is left
  as it was: join_repair.py decides what to mend there;
- where two operands' surfaces lie in one plane, which of them a face there keeps is manifold3d's choice and
  not defined; a cut that takes nothing away leaves the base exactly as it was drawn;
- an operand wound inside out is refused, as an open one is, and so is a result whose pieces meet only along an
  edge, which Greenware's own measure would call open;
- a normal that cancels where surfaces meet takes the faces around it."""
from __future__ import annotations

import numpy as np

from greenware.draw.mesh import Mesh
from greenware.errors import Fault, inside

OPS = ("cut", "join", "intersect")
NEAR = 3e-7  # two corners of a result nearer than this share of its size are one


def _weld(mesh: Mesh) -> tuple[np.ndarray, np.ndarray]:
    """manifold3d's merge vectors: each split vertex (same position, other normal or UV) to its first."""
    key = np.round(mesh.positions / 1e-9).astype(np.int64)
    _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
    to = first[inverse.ravel()]
    frm = np.nonzero(to != np.arange(len(to)))[0]
    return frm.astype(np.uint32), to[frm].astype(np.uint32)


def _signed_volume(positions: np.ndarray, indices: np.ndarray) -> float:
    p, t = np.asarray(positions, np.float64), np.asarray(indices, np.int64)
    return float(np.einsum("ij,ij->i", p[t[:, 0]], np.cross(p[t[:, 1]], p[t[:, 2]])).sum() / 6.0)


def to_manifold(mesh: Mesh, values: tuple[str, ...] = (), colours: bool = False):
    import manifold3d as m3

    n = len(mesh.positions)
    columns = [mesh.positions, mesh.normals, mesh.uv0]
    columns += [mesh.values[name][:, None] if name in mesh.values else np.zeros((n, 1)) for name in values]
    if colours:
        columns.append(mesh.colors if mesh.colors is not None else np.ones((n, 4)))
    props = np.column_stack(columns).astype(np.float32)
    frm, to = _weld(mesh)
    solid = m3.Manifold(m3.Mesh(vert_properties=np.ascontiguousarray(props),
                                tri_verts=np.ascontiguousarray(mesh.indices, dtype=np.uint32),
                                merge_from_vert=frm, merge_to_vert=to)).as_original()
    if solid.status() != m3.Error.NoError:
        # manifold3d says this of a hole, of an edge three triangles share, and of two neighbours wound opposite ways.
        from greenware.draw.mesh_faults import location
        raise Fault(f"the shape is not closed: {solid.status().name}{location(mesh, frm, to)}",
                    "cut, join and intersect take closed shapes only, never an open sheet. In a mesh(), every edge must "
                    "be the border of exactly two triangles: fill the holes, give triangles that meet the same "
                    "positions, and wind every triangle counter-clockwise seen from outside (one wound the other way "
                    "opens the shape); then build again")
    if _signed_volume(mesh.positions, mesh.indices) < 0.0:
        raise Fault("the shape is wound inside out: seen from outside, its triangles must run counter-clockwise",
                    "swap two of the three corners in every row of the mesh's indices (indices[:, ::-1] does it), "
                    "then build again")
    return solid


def _whole(t: np.ndarray) -> np.ndarray:
    return (t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 2] != t[:, 0])


def _joined(op: str, pos: np.ndarray, tris: np.ndarray, mend: bool) -> tuple[np.ndarray, np.ndarray]:
    """A result's corners, those that all but coincide moved to one place, and which of its triangles stay. Without
    `mend` they move only where the result would be refused."""
    if not len(tris):
        return pos, np.zeros(0, bool)
    at, ids = np.unique(pos.astype(np.float32), axis=0, return_inverse=True)  # as the measure joins them
    ids = ids.ravel()
    t, to = ids[tris], np.arange(len(at))
    a, b = t.ravel(), np.roll(t, -1, axis=1).ravel()
    short = (a != b) & (np.linalg.norm(at[a].astype(np.float64) - at[b], axis=1) < NEAR * np.ptp(at, axis=0).max())
    for x, y in zip(a[short], b[short]):
        while to[x] != x:
            x = to[x]
        while to[y] != y:
            y = to[y]
        to[max(x, y)] = min(x, y)
    while (to[to] != to).any():
        to = to[to]
    if short.any() and (mend or _meets_along_an_edge(t[_whole(t)])):
        near = to[t]
        _, same, count = np.unique(np.sort(near, axis=1), axis=0, return_inverse=True, return_counts=True)
        stays = _whole(near) & (count[same.ravel()] == 1)  # two on one set of corners have nothing between them
        pos, t = np.where((to[ids] != ids)[:, None], at[to[ids]], pos), near
    else:
        stays = _whole(t)
    if _meets_along_an_edge(t[stays]):
        raise Fault(f"{op} leaves pieces that meet only along an edge, which is not a closed solid: "
                    "overlap them a little, or keep them apart",
                    "move one of the shapes that meet there 0.001 m across that edge, then build again")
    return pos, stays


def _meets_along_an_edge(t: np.ndarray) -> bool:
    """Whether an edge of these triangles has more than two faces."""
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    _, counts = np.unique(e, axis=0, return_counts=True)
    return bool((counts > 2).any())


def boolean(op: str, first: Mesh, others: list[Mesh], names: list[str] | None = None) -> Mesh:
    """`names` says what each shape is, for a refusal."""
    meshes = [first, *others]
    names = names or [f"shape {i} of the {op}" for i in range(1, len(meshes) + 1)]
    values = tuple(sorted(set().union(*(m.values for m in meshes))))
    colours = any(m.colors is not None for m in meshes)
    with inside(names[0]):
        a = to_manifold(first, values, colours)
    a_id = a.original_id()
    operands = [a]
    source = {a_id: first}
    a_vol = a.volume() if op == "cut" else 0.0
    result = a
    for o, name in zip(others, names[1:]):
        with inside(name):
            b = to_manifold(o, values, colours)
        operands.append(b)
        source[b.original_id()] = o
        if op == "cut" and (a ^ b).volume() <= 1e-10 * max(a_vol, 1e-9):
            continue  # it takes nothing away: it misses the base or only touches it (keeps CSG tree lazy)
        result = {"cut": result - b, "join": result + b, "intersect": result ^ b}[op]
    if result is a and op == "cut":
        return first  # nothing was taken away: the base exactly as it was drawn
    if op == "join":
        from greenware.draw.join_repair import retry_join

        out = retry_join(result, operands, meshes)
    else:
        out = result.to_mesh()
    props = np.asarray(out.vert_properties, dtype=np.float64)
    tris = np.asarray(out.tri_verts, dtype=np.int64)
    run_ids = np.asarray(out.run_original_id)
    runs = np.asarray(out.run_index)
    mend = op != "join" or not (values or colours)
    props[:, :3], stays = _joined(op, props[:, :3], tris, mend)
    if not stays.all():
        runs = 3 * np.r_[0, np.cumsum(stays)][runs // 3]
        used, tris = np.unique(tris[stays], return_inverse=True)
        props, tris = props[used], tris.reshape(-1, 3)
    size = np.ptp(props[:, :3], axis=0).max() if len(tris) else 0.0
    if not len(tris) or _signed_volume(props[:, :3] - props[0, :3], tris) <= (NEAR * size) ** 3:
        raise Fault(f"{op} left nothing", "make the shapes it takes away smaller, or write its first shape alone in place "
                    "of this cut; then build again" if op == "cut" else
                    f"move the shapes of this {op} until all of them overlap, or leave it out; then build again")
    pos, nrm, uv = props[:, :3], props[:, 3:6].copy(), props[:, 6:8]
    # A cut's openings are lined with the cutting shape's faces, turned inside out: their normals turn too.
    if op == "cut":
        flip = np.zeros(len(pos), bool)
        for r, rid in enumerate(run_ids):
            if rid != a_id:
                flip[np.unique(tris[runs[r] // 3:runs[r + 1] // 3])] = True
        nrm[flip] *= -1
    # Where surfaces meet, normals that pointed apart can cancel: such a corner takes its faces' normal.
    size = np.linalg.norm(nrm, axis=1)
    if (size <= 1e-12).any():
        p = pos[tris]
        face = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        around = np.zeros_like(nrm)
        for c in range(3):
            np.add.at(around, tris[:, c], face)
        nrm[size <= 1e-12] = around[size <= 1e-12]
        size = np.linalg.norm(nrm, axis=1)
    nrm = nrm / np.where(size > 0.0, size, np.nan)[:, None]  # still none: NaN, which the build refuses
    # Only operands that left a face name the result's values and colours (manifold3d can list empty runs).
    with_faces = (int(rid) for r, rid in enumerate(run_ids) if runs[r + 1] > runs[r])
    left = [source[r] for r in dict.fromkeys(with_faces) if r in source]
    kept = set().union(*(m.values for m in left)) if left else set()
    named = {name: props[:, 8 + i].copy() for i, name in enumerate(values) if name in kept}
    rgba = None
    if colours and any(m.colors is not None for m in left):
        rgba = np.clip(props[:, 8 + len(values):12 + len(values)], 0.0, 1.0).astype(np.float32)
    return Mesh(pos, nrm, uv, tris.astype(np.uint32), named, colors=rgba)
