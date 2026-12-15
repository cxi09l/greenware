"""Layout for curved parts supplied as binary meshes. xatlas determines the cuts."""

from __future__ import annotations

import numpy as np


def conformal(points, tri, atlas_uv):
    """Refit the UVs of an explicit mesh on xatlas's chart, in float64.

    Two builds can cut the same chart and get slightly different float32 UVs from
    xatlas. Solve the conformal equations from edge lengths and the cuts alone.
    Keep the atlas layout on a degenerate chart or if the new map would fold.
    """
    # xatlas can join two copies of the same point along a mesh seam.
    span = np.ptp(atlas_uv, axis=0).max()
    if span <= 0:
        return atlas_uv
    key = np.column_stack([points, np.round(atlas_uv / span, 5)])
    _, keep, reindex = np.unique(key, axis=0, return_index=True, return_inverse=True)
    points, tri = points[keep], reindex[tri]
    chart = atlas_uv[keep]
    a, b, c = np.moveaxis(points[tri], 1, 0)
    ab, ac = b - a, c - a
    twice = np.linalg.norm(np.cross(ab, ac), axis=1)
    if not (twice > 1e-15).all():
        return atlas_uv
    x = np.linalg.norm(ab, axis=1)
    y = ((ab * ac).sum(axis=1) + 1j * twice) / x
    # In the triangle's plane the corners are 0, x and y. A complex linear
    # function of those coordinates is a similarity, preserving all angles.
    coeff = np.stack([x - y, y, -x], axis=1) / np.sqrt(twice[:, None])
    n = len(points)

    # Select distant chart corners without giving xatlas's last bits a vote.
    coord = np.round(chart / span, 4)

    def far(i):
        return int(np.argmax(np.sum((coord - coord[i]) ** 2, axis=1)))

    left = far(0)
    right = far(left)
    if left == right:
        return atlas_uv
    pins = [left, right]
    if n <= 256:
        normal = np.zeros((n, n), dtype=np.complex128)
        np.add.at(normal, (tri[:, :, None], tri[:, None, :]), coeff.conj()[:, :, None] * coeff[:, None, :])
        normal[pins] = 0
        normal[pins, pins] = 1
        rhs = np.zeros(n, dtype=np.complex128)
        rhs[right] = 1
        try:
            z = np.linalg.solve(normal, rhs)
        except np.linalg.LinAlgError:
            return atlas_uv
    else:
        # Matrix-free preconditioned conjugate gradients, linear storage.
        def apply(v):
            e = (coeff * v[tri]).sum(axis=1)
            r = (coeff.conj() * e[:, None]).ravel()
            out = np.bincount(tri.ravel(), r.real, minlength=n) + 1j * np.bincount(tri.ravel(), r.imag, minlength=n)
            out[pins] = 0
            return out

        diag = np.bincount(tri.ravel(), (np.abs(coeff) ** 2).ravel(), minlength=n)
        if diag.min() <= 0:
            return atlas_uv
        z = np.zeros(n, dtype=np.complex128)
        z[right] = 1
        r = -apply(z)
        d = r / diag
        delta = np.vdot(r, d).real
        for _ in range(min(2 * n, 512)):
            if delta < 1e-22:
                break
            v = apply(d)
            step = delta / max(np.vdot(d, v).real, 1e-30)
            z += step * d
            r -= step * v
            t = r / diag
            new = np.vdot(r, t).real
            d = t + (new / delta) * d
            delta = new
        if delta > 1e-18:
            return atlas_uv
    if not np.isfinite(z).all():
        return atlas_uv
    f, g, h = z[tri].T
    area = ((g - f).conj() * (h - f)).imag
    if area.min() < 1e-15:
        return atlas_uv
    z *= np.sqrt(twice.sum() / area.sum())
    # Turn the chart's projection of up toward the top of the image.
    for axis in (2, 1, 0):
        vertical = np.sum(z * (points[:, axis] - points[:, axis].mean()))
        if abs(vertical) > 1e-10 * twice.sum():
            z *= 1j * vertical.conjugate() / abs(vertical)
            break
    uv = np.stack([z.real, -z.imag], axis=1)
    return np.round(uv - uv.min(axis=0), 11)[reindex]
