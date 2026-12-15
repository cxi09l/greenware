"""Surface editing before mesh(). Keep native mesh edits on a checked closed shell."""
from __future__ import annotations

import math
import sys
from numbers import Integral, Real
from typing import Any

import numpy as np

from greenware.errors import Fault, GreenwareError
from greenware.geom.ops import _mesh_arrays
from greenware.record.limits import LIMITS


def _solver():
    try:
        import igl
    except ImportError:
        raise GreenwareError(
            "MISSING_PACKAGE", "smooth_mesh and remesh need libigl (the optional extra 'skin').",
            f'Run uv pip install --python "{sys.executable}" "libigl>=2.6" or pass the original arrays to mesh().'
        ) from None
    return igl


def _check(p, f, igl):
    """Check the precision the parts record will actually carry, including after an edit."""
    if len(p) > LIMITS["mesh_vertices"] or len(f) > LIMITS["mesh_triangles"]:
        raise Fault("This mesh exceeds the limit for one part.", "Use fewer faces or a larger target edge.")
    with np.errstate(over="ignore", invalid="ignore"):
        q = p.astype(np.float32).astype(np.float64)
    if not np.isfinite(q).all() or len(np.unique(q, axis=0)) != len(p):
        raise Fault("Vertices coincide or do not fit at mesh precision.",
                    "Weld identical vertices before editing and add UV seams afterwards.")
    a, b, c = q[f].transpose(1, 0, 2)
    cross = np.cross(b - a, c - a)
    if np.any(np.linalg.norm(cross, axis=1) <= 1e-18):
        raise Fault("A mesh triangle has no area.", "Remove flat triangles or reduce the edit.")
    # One edge in each direction. Do this before calling routines that assume a manifold.
    i = f.ravel()
    j = f[:, [1, 2, 0]].ravel()
    edges = np.sort(i * len(p) + j)
    if (np.any(np.diff(edges) == 0) or not np.array_equal(edges, np.sort(j * len(p) + i))
            or len(np.unique(i)) != len(p) or not igl.is_vertex_manifold(f).all()
            or igl.facet_components(f)[0] != 1):
        raise Fault("Edit one closed, consistently wound mesh at a time.",
                    "Use each vertex, share indices across seams and close every edge between two triangles.")
    volumes = np.einsum("ij,ij->i", a - q[0], cross)
    if volumes.sum() <= 16 * np.finfo(float).eps * np.abs(volumes).sum():
        raise Fault("The mesh faces inward or has no enclosed volume.",
                    "Start with an outward solid and reduce the edit if it collapses.")


def _start(name, positions, indices):
    p, f, *_ = _mesh_arrays(name, positions, indices, None, None, None)
    f = f.astype(np.int64)
    igl = _solver()
    _check(p, f, igl)
    return p.copy(), f, igl


def smooth_mesh(positions: Any, indices: Any, *, amount: float = .25, iterations: int = 1):
    """Move each vertex a fraction toward its neighbours' mean per pass. Can shrink the surface.

    Return independent positions and indices for mesh(). Edit one closed shell before UVs and paint.
    """
    if isinstance(amount, bool) or not isinstance(amount, Real) or not 0 <= amount <= 1:
        raise ValueError("smooth_mesh amount must be a fraction from 0 to 1")
    if isinstance(iterations, bool) or not isinstance(iterations, Integral) or iterations < 1:
        raise ValueError("smooth_mesh iterations must be a positive whole number")
    p, f, igl = _start("smooth_mesh", positions, indices)
    for _ in range(iterations):
        if not amount:
            break
        q = p + float(amount) * (igl.per_vertex_attribute_smoothing(p, f) - p)
        a, b, c = p[f].transpose(1, 0, 2)
        u, v, w = q[f].transpose(1, 0, 2)
        if np.any(np.einsum("ij,ij->i", np.cross(b - a, c - a), np.cross(v - u, w - u)) <= 0):
            raise Fault("Smoothing turned a triangle over.", "Try a smaller amount or fewer iterations.")
        p = q
    _check(p, f, igl)
    return p, f


def remesh(positions: Any, indices: Any, *, edge: float):
    """Return a closed mesh with mean edge length within 10% of edge metres.

    Start at the positions' stored precision, split by shared midpoints and collapse
    short edges. Individual lengths vary.
    Recreate UVs, normals and paint after this operation, since vertex indices change.
    """
    if isinstance(edge, bool) or not isinstance(edge, Real) or not math.isfinite(edge) or edge <= 0:
        raise ValueError("remesh edge must be a finite positive length in metres")
    p, f, igl = _start("remesh", positions, indices)
    edge = float(edge)
    euler = len(p) - len(f) // 2

    def check_precision(stored):
        if abs(stored - edge) > .10 * edge:
            raise Fault(f"The stored mean edge of {stored:g} m is outside 10% of {edge:g} m.",
                        "Edit the mesh near the origin, then place the part with at=.")

    # Make the collapse order depend on the actual mesh. Even a one-bit
    # difference between math libraries can break a tie after midpoint splits.
    # Keep the actionable precision error when placement alone loses the target.
    original = igl.avg_edge_length(p, f)
    p = p.astype(np.float32).astype(np.float64)
    length = igl.avg_edge_length(p, f)
    if abs(original - edge) <= .10 * edge:
        check_precision(length)
    # A midpoint split divides every edge in two. The three interior edges of a
    # subdivided triangle have those same lengths. Predict storage before each pass.
    while length > edge * 1.1:
        if 4 * len(f) > LIMITS["mesh_triangles"] or 2 * len(f) + euler > LIMITS["mesh_vertices"]:
            raise Fault(f"An edge of {edge:g} m needs a larger intermediate mesh than one part allows.",
                        f"Use edge={length!r} or coarser, or start with fewer triangles.")
        p, f = igl.upsample(p, f)
        length /= 2

    # Estimate the count from area, then correct it from the measured result. Reuse the
    # same input each time to avoid accumulating drift on narrow and irregular shells.
    count = len(f)
    best = length
    for _ in range(4):
        if abs(length - edge) <= .10 * edge:
            break
        count = max(4, min(len(f), 2 * round(count * (length / edge)**2 / 2)))
        q, g, *_ = igl.decimate(p, f.astype(np.int32), count, True)
        if not len(g):
            break
        length = igl.avg_edge_length(q, g)
        if abs(length - edge) < abs(best - edge):
            best = length
        if abs(length - edge) <= .10 * edge:
            p, f = q, g
            break
        if len(g) != count or count == 4 and length < edge:
            break
    if abs(length - edge) > .10 * edge:
        raise Fault(f"Cannot reach a mean edge of {edge:g} m. Closest measured was {best:g} m.",
                    f"Try edge={best!r} or change the source resolution.")
    _check(p, f, igl)
    if len(p) - len(f) // 2 != euler:
        raise Fault("The target edge removed a hole in the surface.", "Use a smaller edge length.")
    check_precision(igl.avg_edge_length(p.astype(np.float32).astype(np.float64), f))
    return p, f
