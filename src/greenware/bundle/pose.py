"""The reference pose (M0-20): where each vertex of a skinned asset is at a moment of its test clip, worked out from
the bundle alone, the way glTF defines skinning. An engine's posed vertices are checked against it.

A bone's turn between two keys is spherical (glTF's LINEAR for rotations); the moments the engines are checked
at fall on keys, so there it is the key itself. A vertex goes where its bones take it, each by its weight:
p' = sum over its bones j of w_j * (world_j(t) @ inverse_bind_j) @ p, in glTF's frame.
"""
from __future__ import annotations

import numpy as np

from greenware.bundle.skin import worlds


def _slerp(a: np.ndarray, b: np.ndarray, u: float) -> np.ndarray:
    a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
    dot = float(a @ b)
    if dot < 0.0:
        b, dot = -b, -dot
    if dot > 0.9995:
        q = a + u * (b - a)
    else:
        theta = np.arccos(dot)
        q = (np.sin((1.0 - u) * theta) * a + np.sin(u * theta) * b) / np.sin(theta)
    return q / np.linalg.norm(q)


def turns_at(skin, t: float) -> np.ndarray:
    """Each bone's local turn at `t` seconds, (n, 4) as (x, y, z, w); held at the clip's ends outside it."""
    times = np.asarray(skin.times, np.float64)
    rot = np.asarray(skin.rotations, np.float64)
    if t <= times[0]:
        return rot[:, 0]
    if t >= times[-1]:
        return rot[:, -1]
    k = int(np.searchsorted(times, t, side="right")) - 1
    if t == times[k]:
        return rot[:, k]
    u = (t - times[k]) / (times[k + 1] - times[k])
    return np.stack([_slerp(rot[i, k], rot[i, k + 1], u) for i in range(len(rot))])


def performance(skin, name: str, t: float) -> np.ndarray:
    """Sample one authored take, holding its end keys. Return bind-to-pose in author axes."""
    from greenware.bundle.frame import TO_GLTF

    from numbers import Real

    if isinstance(t, bool) or not isinstance(t, Real) or not np.isfinite(float(t)):
        raise ValueError("time needs to be a finite number of seconds")
    clip = next((c for c in skin.clips if c.name == name), None) if skin else None
    if clip is None:
        raise ValueError(f"unknown authored clip {name!r}")
    keys = clip.times.astype(np.float64)
    hi = min(max(1, int(np.searchsorted(keys, t))), len(keys) - 1)
    u = np.clip((t - keys[hi - 1]) / (keys[hi] - keys[hi - 1]), 0., 1.)
    turns = np.array([b.rotation for b in skin.bones], dtype=float)
    places = np.array([b.translation for b in skin.bones], dtype=float)
    for track in clip.tracks:
        a, b = track.values[hi - 1:hi + 1].astype(np.float64)
        if track.path == "rotation":
            turns[track.joint] = _slerp(a, b, u)
        else:
            places[track.joint] = a * (1. - u) + b * u
    change = np.eye(4)
    change[:3, :3] = TO_GLTF
    return change.T @ np.stack(worlds(skin.bones, turns, places)) @ skin.ibm @ change


def skinning(skin, t: float) -> np.ndarray:
    """Each bone's skinning matrix at `t`, (n, 4, 4): its place in the asset then, after its inverse bind."""
    posed = worlds(skin.bones, turns_at(skin, t))
    return np.stack([w @ np.asarray(ibm, np.float64) for w, ibm in zip(posed, skin.ibm)])


def posed(primitive, skin, t: float) -> np.ndarray:
    """One skinned primitive's vertices at `t`, in glTF's frame (float64)."""
    mats = skinning(skin, t)
    pos = np.asarray(primitive.positions, np.float64)
    out = np.zeros_like(pos)
    joints = np.asarray(primitive.joints, np.int64)
    weights = np.asarray(primitive.weights, np.float64)
    for k in range(joints.shape[1]):
        m = mats[joints[:, k]]  # (v, 4, 4)
        moved = np.einsum("vij,vj->vi", m[:, :3, :3], pos) + m[:, :3, 3]
        out += weights[:, k:k + 1] * moved
    return out
