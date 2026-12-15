"""Pose a bind skeleton without changing its rest frames or importing an engine."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from .ik import _array, _vector


def _rotations(value, label):
    a = _array(value, label, (3, 3))
    if not np.allclose(a @ a.swapaxes(-2, -1), np.eye(3), atol=2e-6, rtol=0.) or (np.linalg.det(a) < 0.).any():
        raise ValueError(f"{label} needs proper orthogonal rotations")
    return a


def _matrices(matrices):
    a = _array(matrices, "matrices", (4, 4))
    if a.ndim != 3 or not np.allclose(a[:, 3, :], [0., 0., 0., 1.], rtol=0., atol=1.e-8):
        raise ValueError("matrices must be an array of affine transforms, shape (bones,4,4)")
    return a


@dataclass(frozen=True, eq=False)
class Skeleton:
    """Parallel bone names, parents (None at a root) and world-space pivot points in metres.

    The order is the index order of joints in the mesh. Every parent must
    precede its children. Use from_built on greenware.read(bundle) after
    export or construct directly from the geometry's joint landmarks.
    """
    names: tuple[str, ...]
    parents: tuple[str | None, ...]
    pivots: np.ndarray

    def __post_init__(self):
        names = tuple(self.names)
        parents = tuple(self.parents)
        pts = _array(self.pivots, "pivots", (3,)).copy()
        if pts.shape != (len(names), 3) or len(parents) != len(names):
            raise ValueError("Give one pivot and one parent per joint")
        known = set()
        for key, parent in zip(names, parents):
            if not isinstance(key, str) or not key or key in known:
                raise ValueError("Bone names must be unique nonempty strings")
            if parent is not None and (not isinstance(parent, str) or parent not in known):
                raise ValueError(f"Put the parent {parent!r} before {key!r}")
            known.add(key)
        pts.flags.writeable = False
        object.__setattr__(self, "names", names)
        object.__setattr__(self, "parents", parents)
        object.__setattr__(self, "pivots", pts)

    @classmethod
    def from_built(cls, asset):
        return cls(tuple(b.name for b in asset.bones), tuple(b.parent for b in asset.bones),
                   [b.rest[:3, 3] for b in asset.bones])

    def pose(self, rotations=None, shifts=None):
        """Bind-to-posed matrices per bone. Relative turns use the asset's rest axes.

        Each turn is a 3x3 matrix around the corresponding pivot. Each
        displacement is measured in metres. Both are inherited by children
        and neither is rotated by the bone's own bind axes.
        """
        rotations = {} if rotations is None else rotations
        shifts = {} if shifts is None else shifts
        for supplied in (rotations, shifts):
            if not isinstance(supplied, Mapping):
                raise ValueError("Supply a mapping from bone name to transform")
            for key in supplied:
                if key not in self.names:
                    raise ValueError(f"Unknown bone {key!r}")
        result = np.tile(np.eye(4), (len(self.names), 1, 1))
        index = {}
        for i, key in enumerate(self.names):
            index[key] = i
            if key in rotations:
                r = _array(rotations[key], key, (3, 3))
                if r.ndim != 2:
                    raise ValueError(f"{key} needs one 3x3 rotation")
                result[i, :3, :3] = r
                result[i, :3, 3] = self.pivots[i] - r @ self.pivots[i]
            if key in shifts:
                result[i, :3, 3] += _vector(shifts[key], key)
        _rotations(result[:, :3, :3], "pose")
        for i, parent in enumerate(self.parents):
            if parent is not None:
                result[i] = result[index[parent]] @ result[i]
        return result

    def joints(self, pose):
        """Coordinates of all joint centres after applying pose."""
        m = _matrices(pose)
        if len(m) != len(self.names):
            raise ValueError("Give one bind-to-posed matrix for each bone")
        return np.einsum("nij,nj->ni", m[:, :3, :3], self.pivots) + m[:, :3, 3]


def deform(positions, joints, weights, pose):
    """Apply the exported linear skinning formula to world bind positions in metres.

    joints indexes the matrices returned by Skeleton.pose. Weights are
    normalized floats, one row for each position, up to four influences.
    The input arrays and the delivered bundle are never modified.
    """
    v = _array(positions, "positions", (3,))
    m = _matrices(pose)
    j = np.asarray(joints)
    w = np.asarray(weights)
    if (v.ndim != 2 or j.ndim != 2 or j.shape != w.shape or len(j) != len(v)
            or not 1 <= j.shape[1] <= 4 or j.dtype.kind not in "iu" or j.min() < 0 or j.max() >= len(m)):
        raise ValueError("Each position needs one to four in-range integer joints and matching weights")
    if w.dtype.kind not in "fiu":
        raise ValueError("Weights must be real numbers")
    # Sum in the same precision used by the gather. Small floating point
    # and unsigned integer dtypes can round or wrap to a spurious one.
    w = w.astype(np.float64, copy=False)
    if (np.any(w < 0.) or np.any(w > 1.) or not np.isfinite(w).all()
            or not np.allclose(w.sum(axis=1), 1., atol=2.e-6, rtol=0.)):
        raise ValueError("Weights must be finite, non-negative and sum to one per vertex")
    # Bound the gather. A full (N,4,4,4) temporary is expensive on large skins.
    out = np.zeros_like(v)
    for start in range(0, len(v), 16384):
        s = slice(start, start + 16384)
        delta = np.einsum("ni,nijk->njk", w[s], m[j[s], :3])
        out[s] = (np.einsum("nij,nj->ni", delta[:, :, :3], v[s]) + delta[:, :, 3])
    return out
