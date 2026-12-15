"""Measures of smooth skin weights (M2-01): how far a bone's weight jumps across one edge, how far an edge stretches
when bones turn, and how the left and right halves compare. All in the program's frame, on the stored weights."""
from __future__ import annotations

import numpy as np

from greenware.bundle.frame import from_gltf, to_gltf
from greenware.bundle.pose import turns_at
from greenware.bundle.skin import about, qmul, worlds


def dense(ids, weights, bones: int) -> np.ndarray:
    """(n, bones) weights from the stored four slots."""
    ids = np.asarray(ids, np.int64)
    w = np.asarray(weights, np.float64)
    out = np.zeros((len(ids), bones))
    for k in range(ids.shape[1]):
        np.add.at(out, (np.arange(len(ids)), ids[:, k]), w[:, k])
    return out


def edges(tri) -> np.ndarray:
    tri = np.asarray(tri, np.int64).reshape(-1, 3)
    e = np.sort(np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]]), axis=1)
    return np.unique(e, axis=0)


def largest_jump(rest, tri, full) -> tuple[float, float, int]:
    """The largest change in any one bone's weight across an edge, that edge's length in metres, and the bone."""
    e = edges(tri)
    d = np.abs(full[e[:, 0]] - full[e[:, 1]])
    k, j = np.unravel_index(int(d.argmax()), d.shape)
    return float(d[k, j]), float(np.linalg.norm(rest[e[k, 0]] - rest[e[k, 1]])), int(j)


def posed(skin, rest, full, turns: dict[int, float]) -> np.ndarray:
    """The vertices (program frame) with the bones at rest but for `turns`: bone index -> degrees about its own X."""
    rot = turns_at(skin, 0.0).copy()
    for i, deg in turns.items():
        rot[i] = qmul(rot[i], about((1, 0, 0), deg))
    mats = np.stack([w @ np.asarray(ibm, np.float64) for w, ibm in zip(worlds(skin.bones, rot), skin.ibm)])
    g = to_gltf(rest)
    moved = np.einsum("bij,vj->vbi", mats[:, :3, :3], g) + mats[None, :, :3, 3]
    return from_gltf(np.einsum("vb,vbi->vi", full, moved))


def worst_stretch(rest, tri, at) -> float:
    """The largest ratio of an edge's posed length to its rest length."""
    e = edges(tri)
    a = np.linalg.norm(rest[e[:, 0]] - rest[e[:, 1]], axis=1)
    b = np.linalg.norm(at[e[:, 0]] - at[e[:, 1]], axis=1)
    ok = a > 1e-6
    return float((b[ok] / a[ok]).max())


def partners(rest) -> np.ndarray:
    """Each vertex's mirror across the centre plane (x = 0), which must exist to a micrometre."""
    from scipy.spatial import cKDTree

    tree = cKDTree(rest)
    d, j = tree.query(rest * np.array([-1.0, 1.0, 1.0]))
    assert d.max() < 1e-6, f"not symmetric: a vertex's mirror is {d.max():.2e} m away"
    return j


def paired_bones(names: list[str]) -> np.ndarray:
    swap = {"_L": "_R", "_R": "_L"}
    return np.array([names.index(n[:-2] + swap[n[-2:]]) if n[-2:] in swap else i for i, n in enumerate(names)])
