"""Bent spars and station plates. Coordinates in metres, with UVs every 96 m."""
from collections import defaultdict
from functools import wraps
from math import pi
import numpy as np


X, Y, Z = np.eye(3)
TAU = 2*pi
WHITE = (1., 1., 1.)


def unit(a):
    length = np.linalg.norm(a, axis=-1, keepdims=True)
    if np.min(length) < 1e-10:
        raise ValueError("Empty station axis")
    return np.asarray(a) / length


def contour(a, b, clip):
    a, b = .5*a, .5*b
    c = min(clip, .83*a, .83*b)
    if not c:
        return np.array([[-a,-b], [a,-b], [a,b], [-a,b]])
    return np.array([[-a+c,-b], [a-c,-b], [a,-b+c], [a,b-c],
                     [a-c,b], [-a+c,b], [-a,b-c], [-a,-b+c]])


def sections(path, left, up, width, thick, cut=.19):
    """A row of octagons for a ruled skin, measured on moving section planes."""
    profile = contour(1., 1., cut)
    centre = np.asarray(path)[:, None, :]
    across = np.asarray(left) * np.asarray(width)[..., None]
    rise = np.asarray(up) * np.asarray(thick)[..., None]
    return (centre + across[..., None, :]*profile[:, 0, None] +
            rise[..., None, :]*profile[:, 1, None])


def cumlength(p, axis):
    d = np.linalg.norm(np.diff(p, axis=axis), axis=-1)
    return np.r_[0., np.cumsum(np.mean(d, axis=1-axis))]


def stock_piece(operation):
    """Keep touching billets independently editable. A billet may have many faces."""
    @wraps(operation)
    def make(self, role, *args, **kwargs):
        if self.piece:
            return operation(self, role, *args, **kwargs)
        prefix = f"{self.key}_{role}_{operation.__name__}"
        self.count[prefix] += 1
        self.piece = f"{prefix}_{self.count[prefix]:03d}"
        try:
            return operation(self, role, *args, **kwargs)
        finally:
            self.piece = None
    return make


class Forge:
    """Named subassemblies stay independently editable in a Greenware asset."""

    def __init__(self, key="body", origin=(0,0,0), matrix=np.eye(3), parent=None):
        self.key = key
        self.origin = np.asarray(origin)
        self.matrix = np.asarray(matrix)
        self.reverse = np.linalg.det(matrix) < 0
        self.stock = parent.stock if parent else defaultdict(list)
        self.count = parent.count if parent else defaultdict(int)
        self.piece = None

    def local(self, at=(0,0,0), axes=(X, Y, Z), key=None):
        return Forge(key or self.key, self.origin+self.matrix@at,
                     self.matrix@np.column_stack(axes), self)

    def push(self, role, pts, tri, normals, uv, tone=WHITE):
        p = np.asarray(pts).reshape(-1, 3)
        n = np.broadcast_to(np.asarray(normals).reshape(-1, 3), p.shape)
        c = np.broadcast_to(np.asarray(tone).reshape(-1, 3), p.shape)
        f = np.asarray(tri, dtype="i4").reshape(-1, 3)
        if self.reverse:
            f = f[:, ::-1]
        self.stock[(self.key, role, self.piece)].append((p @ self.matrix.T + self.origin, f,
                                           n @ self.matrix.T, uv.reshape(-1, 2), c))

    @stock_piece
    def flat(self, role, panel, tone=WHITE):
        p = np.asarray(panel)
        size = p.shape[-2]
        p = p.reshape(-1, size, 3)
        a = unit(p[:, 1]-p[:, 0])
        z = unit(np.cross(a, p[:, -1]-p[:, 0]))
        uv = p @ np.stack((a, np.cross(a, z)), -1) / 96.
        i = np.arange(1, size-1)
        f = np.column_stack((0*i, i, i+1))[None,:,:] + size*np.arange(len(p))[:,None,None]
        self.push(role, p, f, np.broadcast_to(z[:, None, :], p.shape), uv, tone)

    @stock_piece
    def skin(self, role, shell, tone=WHITE, normals=None):
        p = np.asarray(shell)
        h, w = p.shape[:2]
        if normals is None:
            normals = unit(np.cross(np.gradient(p, axis=1), np.gradient(p, axis=0)))
        uv = np.stack(np.meshgrid(cumlength(p, 1), -cumlength(p, 0)), -1)/96.
        i = np.arange((h-1)*w).reshape(h-1, w)[:, :-1, None]
        f = i + (0, 1, w+1, 0, w+1, w)
        self.push(role, p, f, normals, uv, tone)

    @stock_piece
    def loft(self, role, rows, tone=WHITE, caps=True):
        rows = np.asarray(rows)
        for i in range(rows.shape[1]):
            self.skin(role, rows[:, [i-1, i]], tone)
        if caps:
            self.flat(role, [rows[0, ::-1], rows[-1]], tone)

    @stock_piece
    def block(self, role, p, dims, clip=0., tone=WHITE):
        w, d, h = dims
        perimeter = contour(w, d, clip)
        lo = p + np.column_stack((perimeter, np.full(len(perimeter), -.5*h)))
        hi = lo + Z*h
        self.flat(role, np.stack((lo, np.roll(lo, -1, 0), np.roll(hi, -1, 0), hi), 1), tone)
        self.flat(role, [lo[::-1], hi], tone)

    @stock_piece
    def spar(self, role, a, b, width, depth, cut=.18, tone=WHITE, up=Z):
        u = unit(np.asarray(b)-a)
        v = unit(np.cross(up, u))
        self.loft(role, sections([a,b], v, np.cross(u, v), width, depth, cut), tone)

    @stock_piece
    def spool(self, role, profile, sides=20, at=(0,0,0), caps=True, tone=WHITE):
        """Machine a stepped housing. Each profile pair is radius and height."""
        angle = np.linspace(0, TAU, sides+1)
        angle[-1] = 0
        axis = np.column_stack((np.cos(angle), np.sin(angle), 0*angle))
        table = np.asarray(profile)
        pts = at + table[:,0,None,None]*axis + table[:,1,None,None]*Z
        for j, (dr, dz) in enumerate(np.diff(table, axis=0)):
            normals = unit(axis*dz - dr*Z)
            self.skin(role, pts[j:j+2], tone, np.stack((normals, normals)))
        if caps:
            self.flat(role, [pts[0,:-1][::-1], pts[-1,:-1]], tone)

    @stock_piece
    def bars(self, role, points, dims, tone=WHITE):
        """An array of lights or vent blades sharing one profile."""
        c = np.asarray(points)
        if not c.size:
            return
        a, b, h = np.eye(3) * (.5*np.asarray(dims))
        lo = c[:,None,:] + np.array([-a-b-h, a-b-h, a+b-h, b-a-h])
        hi = lo + 2*h
        sides = np.stack((lo, np.roll(lo, -1, 1), np.roll(hi, -1, 1), hi), 2)
        self.flat(role, np.concatenate((sides, lo[:,None,::-1], hi[:,None]), 1), tone)

    def groups(self):
        for (group, role, key), chunks in self.stock.items():
            pts, faces, norm, uv, colour = zip(*chunks)
            offsets = np.cumsum([0] + [len(p) for p in pts[:-1]])
            f = np.vstack([a+b for a, b in zip(faces, offsets, strict=True)])
            yield group, role, key, np.vstack(pts), f, np.vstack(norm), np.vstack(uv), np.vstack(colour)

    def finish(self, name):
        from greenware import Asset, mesh
        from contact import ambient
        from shipcoat import material
        asset = Asset(name)
        seen = set()
        groups = list(self.groups())
        occlusion = ambient(groups)
        start = 0
        for group, role, key, p, f, n, uv, colour in groups:
            if role not in seen:
                asset.material(role, **material(role))
                seen.add(role)
            if role not in ("signal", "filament", "ruby"):
                colour = colour*occlusion[start:start+len(p)]
            start += len(p)
            asset.part(mesh(p, f, normals=n, uv0=uv, colors=colour),
                       group=group, key=key, material=role)
        return asset
