"""Shared modelling kit for the Saltline programs.

A `Build` collects small closed pieces, then hands them to Greenware as meshes.
Colour is stored per vertex, so one short list of materials serves the whole
town and a scene can be batched by material name. The colour's alpha marks
whether a piece is substantial enough to walk on or into. Pieces that overlap go into
separate parts, which keeps each part free of self-intersections.

Coordinates are metres, +Z up, front -Y. Turns are degrees.
"""
from contextlib import contextmanager
from math import cos, pi, radians, sin

import numpy as np

from greenware import Asset, mesh

# name: (roughness, metallic, extra material arguments)
MATERIALS = {
    "matte": (.82, 0., {}),
    "satin": (.5, .08, {}),
    "gloss": (.3, .12, {}),
    "iron": (.44, .32, {}),
    "brass": (.32, .5, {}),
    "pane": (.18, .15, {}),
    "stone": (.90, 0., {}),
    "road": (.90, 0., {}),
    "bark": (.90, 0., {}),
    "sail": (.88, 0., dict(double_sided=True)),
    "far": (1., 0., {}),
    "lit": (.90, 0., dict(glow=(.42, .25, .09))),
    "white": (1., 0., dict(glow=(.45, .47, .5))),
    "leaf": (.80, 0., dict(double_sided=True)),
    "canvas": (.86, 0., dict(double_sided=True)),
    "petal": (.7, 0., dict(double_sided=True)),
    "needles": (.86, 0., dict(double_sided=True, alpha_mode="MASK", alpha_cutoff=.36)),
    "vines": (.86, 0., dict(double_sided=True, alpha_mode="MASK", alpha_cutoff=.42)),
    "bloom": (.86, 0., dict(double_sided=True, alpha_mode="MASK", alpha_cutoff=.42)),
    "glazing": (.12, .25, dict(alpha_mode="BLEND", base_color=(1., 1., 1., .19), double_sided=True)),
    "shade": (1., 0., dict(alpha_mode="BLEND", base_color=(1., 1., 1., .62), double_sided=True)),
    "halo": (1., 0., dict(alpha_mode="BLEND", base_color=(1., 1., 1., .24), double_sided=True)),
}
# Materials a walking character passes through.
AIRY = {"leaf", "petal", "needles", "vines", "bloom", "glazing", "shade", "halo", "canvas", "sail"}
TEXTURED = {"needles", "vines", "bloom", "shade", "halo"}
# Vertex alpha below this marks a piece too slight to stand on or bump into. Opaque materials draw it solid.
THIN_ALPHA = .9


def lin(value):
    """An sRGB '#rrggbb' as linear RGB. Arrays pass through."""
    if not isinstance(value, str):
        return np.asarray(value, float)
    v = np.array([int(value[i:i+2], 16) for i in (1, 3, 5)], float)/255.
    return np.where(v <= .04045, v/12.92, ((v+.055)/1.055)**2.4)


def mixed(a, b, t):
    return lin(a)*(1-t)+lin(b)*t


def rot(turn=0., pitch=0., roll=0.):
    """Rotation: roll about Y, then pitch about X, then turn about Z."""
    cz, sz = cos(radians(turn)), sin(radians(turn))
    cx, sx = cos(radians(pitch)), sin(radians(pitch))
    cy, sy = cos(radians(roll)), sin(radians(roll))
    z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1.]])
    x = np.array([[1., 0, 0], [0, cx, -sx], [0, sx, cx]])
    y = np.array([[cy, 0, sy], [0, 1., 0], [-sy, 0, cy]])
    return z @ x @ y


def unit(v):
    v = np.asarray(v, float)
    return v/np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def bezier(points, t):
    """A smooth curve through the points (Catmull-Rom), sampled at t in [0, 1]."""
    p = np.asarray(points, float)
    n = len(p)-1
    s = np.clip(np.asarray(t, float), 0, 1)*n
    i = np.minimum(s.astype(int), n-1)
    u = (s-i)[:, None]
    ext = np.vstack([2*p[0]-p[1], p, 2*p[-1]-p[-2]])
    a, b, c, d = ext[i], ext[i+1], ext[i+2], ext[i+3]
    return .5*(2*b+(c-a)*u+(2*a-5*b+4*c-d)*u*u+(3*b-a-3*c+d)*u**3)


class Build:
    def __init__(self, name):
        self.name = name
        self.pieces = {}
        self.maps = {}
        self.turn = np.eye(3)
        self.origin = np.zeros(3)
        self.walkable = True

    # ---- frames

    @contextmanager
    def at(self, x=0., y=0., z=0., turn=0., pitch=0., roll=0.):
        saved = self.turn, self.origin
        self.origin = self.origin+self.turn @ np.array([x, y, z], float)
        self.turn = self.turn @ rot(turn, pitch, roll)
        try:
            yield self
        finally:
            self.turn, self.origin = saved

    @contextmanager
    def ghost(self):
        """Pieces made inside carry no walking surface."""
        saved, self.walkable = self.walkable, False
        try:
            yield self
        finally:
            self.walkable = saved

    def world(self, points):
        return np.asarray(points, float) @ self.turn.T+self.origin

    # ---- the one way in

    def add(self, mat, pos, nrm, col, idx, uv=None):
        pos = self.world(pos)
        nrm = unit(np.asarray(nrm, float) @ self.turn.T)
        col = np.asarray(col, float)
        if col.ndim == 1:
            col = np.broadcast_to(col, (len(pos), len(col)))
        if uv is None:
            # Planar coordinates in metres, enough for surface grain.
            uv = np.column_stack([pos[:, 0]+pos[:, 1], pos[:, 2]])
        pos, nrm, col, uv, idx = _sound(pos, nrm, np.clip(col, 0, 1), np.asarray(uv, float), np.asarray(idx, np.int64))
        if not len(idx):
            return
        lo, hi = pos.min(0), pos.max(0)
        size = hi-lo
        wide = max(size[0], size[1])
        thin = ((size[0] < .12 and size[1] < .12) or (size[2] < .045 and wide < 1.)
                or (size[2] < .14 and wide < .45))
        solid = self.walkable and mat not in AIRY and not thin
        self.pieces.setdefault(mat, []).append((pos, nrm, uv, col, idx, solid, lo, hi))

    # ---- flat pieces

    def polys(self, col, faces, mat="matte", uv=None):
        """Flat polygons, each a list of corners in counter-clockwise order."""
        pos, nrm, idx, n = [], [], [], 0
        for f in faces:
            f = np.asarray(f, float)
            normal = unit(np.cross(f[1]-f[0], f[-1]-f[0]))
            if not np.any(normal):
                normal = unit(np.cross(f[2]-f[1], f[0]-f[1]))
            pos.append(f)
            nrm.append(np.broadcast_to(normal, f.shape))
            idx += [(n, n+k, n+k+1) for k in range(1, len(f)-1)]
            n += len(f)
        self.add(mat, np.vstack(pos), np.vstack(nrm), lin(col), idx, uv)

    def quad(self, col, a, b, c, d, mat="matte", uv=None):
        self.polys(col, [(a, b, c, d)], mat, uv)

    def hexa(self, col, low, high, mat="matte"):
        """A solid between two quadrilaterals. Give each counter-clockwise seen from above."""
        a, b, c, d = [np.asarray(p, float) for p in low]
        e, f, g, h = [np.asarray(p, float) for p in high]
        self.polys(col, [(d, c, b, a), (e, f, g, h), (a, b, f, e), (b, c, g, f), (c, d, h, g), (d, a, e, h)], mat)

    def box(self, col, centre, size, mat="matte", turn=0., pitch=0., roll=0.):
        h = np.asarray(size, float)/2
        r = rot(turn, pitch, roll)
        def p(x, y, z):
            return r @ (h*(x, y, z))+centre
        low = [p(-1, -1, -1), p(1, -1, -1), p(1, 1, -1), p(-1, 1, -1)]
        high = [p(-1, -1, 1), p(1, -1, 1), p(1, 1, 1), p(-1, 1, 1)]
        self.hexa(col, low, high, mat)

    def span(self, col, lo, hi, mat="matte"):
        """A box from its two corners."""
        lo, hi = np.asarray(lo, float), np.asarray(hi, float)
        self.box(col, (lo+hi)/2, np.abs(hi-lo), mat)

    def prism(self, col, outline, z0, z1, mat="matte"):
        """An outline in plan, counter-clockwise, raised from z0 to z1."""
        low = [(x, y, z0) for x, y in outline]
        high = [(x, y, z1) for x, y in outline]
        n = len(outline)
        faces = [low[::-1], high]
        faces += [(low[i], low[(i+1) % n], high[(i+1) % n], high[i]) for i in range(n)]
        self.polys(col, faces, mat)

    # ---- round pieces

    def rod(self, col, a, b, radius, mat="satin", sides=6, end=None, caps=True):
        """A cylinder or cone frustum from a to b."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        axis = b-a
        if np.linalg.norm(axis) < 1e-5:
            return
        axis = unit(axis)
        side = unit(np.cross(axis, (0, 0, 1) if abs(axis[2]) < .95 else (1, 0, 0)))
        other = np.cross(axis, side)
        end = radius if end is None else end
        t = np.arange(sides)*2*pi/sides
        ring = np.cos(t)[:, None]*side+np.sin(t)[:, None]*other
        low, high = a+ring*radius, b+ring*end
        slope = unit(ring+axis*(radius-end)/np.linalg.norm(b-a))
        pos = np.vstack([low, high])
        nrm = np.vstack([slope, slope])
        j = np.arange(sides)
        k = (j+1) % sides
        idx = np.vstack([np.column_stack([j, k, k+sides]), np.column_stack([j, k+sides, j+sides])])
        if caps:
            n = len(pos)
            pos = np.vstack([pos, low, high])
            nrm = np.vstack([nrm, np.broadcast_to(-axis, low.shape), np.broadcast_to(axis, high.shape)])
            fan = [(n, n+i+1, n+i) for i in range(1, sides-1)]
            fan += [(n+sides, n+sides+i, n+sides+i+1) for i in range(1, sides-1)]
            idx = np.vstack([idx, fan])
        self.add(mat, pos, nrm, lin(col), idx)

    def can(self, col, base, radius, height, mat="satin", sides=10, top=None):
        """An upright cylinder standing on `base`."""
        x, y, z = base
        self.rod(col, (x, y, z), (x, y, z+height), radius, mat, sides, top)

    def orb(self, col, centre, radii, mat="matte", segs=10, rings=6, half=False, shade=None):
        """An ellipsoid, or its upper half with a flat base."""
        radii = np.broadcast_to(np.asarray(radii, float), 3)
        lat = np.linspace(0 if half else -pi/2, pi/2, rings+1)
        lon = np.arange(segs)*2*pi/segs
        grid = np.stack([np.outer(np.cos(lat), np.cos(lon)), np.outer(np.cos(lat), np.sin(lon)),
                         np.outer(np.sin(lat), np.ones(segs))], axis=-1)
        pos = (grid*radii+centre).reshape(-1, 3)
        nrm = unit(grid.reshape(-1, 3)/radii)
        idx = []
        for i in range(rings):
            for j in range(segs):
                a, b = i*segs+j, i*segs+(j+1) % segs
                c, d = b+segs, a+segs
                if i < rings-1:
                    idx.append((a, c, d))
                if i > 0 or half:
                    idx.append((a, b, c))
        # Poles are shared by position, so triangles touching them stay thin and clean.
        if half:
            n = len(pos)
            base = (grid[0]*radii+centre)
            pos = np.vstack([pos, base])
            nrm = np.vstack([nrm, np.broadcast_to((0, 0, -1.), base.shape)])
            idx += [(n, n+i+1, n+i) for i in range(1, segs-1)]
        colour = lin(col)
        if shade is not None:
            w = np.clip((pos[:, 2]-centre[2])/radii[2]*.5+.5, 0, 1)[:, None]
            colour = lin(shade)*(1-w)+colour*w
        tri = np.asarray(idx)
        area = np.linalg.norm(np.cross(pos[tri[:, 1]]-pos[tri[:, 0]], pos[tri[:, 2]]-pos[tri[:, 0]]), axis=1)
        self.add(mat, pos, nrm, colour, tri[area > 1e-12])

    def hoop(self, col, centre, radius, tube, axis=(0, -1, 0), mat="satin", segs=14, sides=5, squash=1.):
        axis = unit(axis)
        side = unit(np.cross(axis, (0, 0, 1) if abs(axis[2]) < .95 else (1, 0, 0)))
        up = np.cross(side, axis)
        t = np.arange(segs)*2*pi/segs
        s = np.arange(sides)*2*pi/sides
        ring = np.cos(t)[:, None]*side+np.sin(t)[:, None]*up*squash
        pos = (np.asarray(centre)+ring[:, None, :]*(radius+tube*np.cos(s))[None, :, None]
               + axis[None, None, :]*(tube*np.sin(s))[None, :, None])
        nrm = unit(ring)[:, None, :]*np.cos(s)[None, :, None]+axis[None, None, :]*np.sin(s)[None, :, None]
        idx = []
        for i in range(segs):
            for j in range(sides):
                a, b = i*sides+j, ((i+1) % segs)*sides+j
                c, d = ((i+1) % segs)*sides+(j+1) % sides, i*sides+(j+1) % sides
                idx += [(a, c, b), (a, d, c)]
        pos, nrm, idx = pos.reshape(-1, 3), nrm.reshape(-1, 3), np.asarray(idx)
        face = np.cross(pos[idx[:, 1]]-pos[idx[:, 0]], pos[idx[:, 2]]-pos[idx[:, 0]])
        flip = np.einsum("ij,ij->i", face, nrm[idx].sum(1)) < 0
        idx[flip] = idx[flip][:, [0, 2, 1]]
        self.add(mat, pos, nrm, lin(col), idx)

    def sweep(self, col, path, radius, mat="satin", sides=6, caps=True, flat=False):
        """A round tube along a polyline, with a radius at each point. Keeps its frame from bend to bend."""
        path = np.asarray(path, float)
        n = len(path)
        radius = np.broadcast_to(np.asarray(radius, float), n)
        tangent = unit(np.gradient(path, axis=0))
        side = np.zeros((n, 3))
        ref = (0, 0, 1.) if abs(tangent[0][2]) < .9 else (1., 0, 0)
        side[0] = unit(np.cross(tangent[0], ref))
        for i in range(1, n):
            v = side[i-1]-tangent[i]*np.dot(side[i-1], tangent[i])
            side[i] = unit(v)
        other = np.cross(tangent, side)
        t = np.arange(sides)*2*pi/sides
        ring = np.cos(t)[None, :, None]*side[:, None, :]+np.sin(t)[None, :, None]*other[:, None, :]
        pos = (path[:, None, :]+ring*radius[:, None, None]).reshape(-1, 3)
        nrm = ring.reshape(-1, 3)
        idx = []
        for i in range(n-1):
            for j in range(sides):
                a, b = i*sides+j, i*sides+(j+1) % sides
                idx += [(a, b, b+sides), (a, b+sides, a+sides)]
        colour = lin(col) if np.ndim(col) < 2 else np.asarray(col)
        if colour.ndim == 3:
            colour = colour.reshape(-1, 3)
        if caps:
            base = len(pos)
            pos = np.vstack([pos, pos[:sides], pos[(n-1)*sides:n*sides]])
            nrm = np.vstack([nrm, np.broadcast_to(-tangent[0], (sides, 3)), np.broadcast_to(tangent[-1], (sides, 3))])
            idx += [(base, base+i+1, base+i) for i in range(1, sides-1)]
            idx += [(base+sides, base+sides+i, base+sides+i+1) for i in range(1, sides-1)]
            if colour.ndim == 2:
                colour = np.vstack([colour, colour[:sides], colour[-sides:]])
        self.add(mat, pos, nrm, colour, idx)

    # ---- surfaces

    def grid(self, col, points, mat="matte", uv=None, smooth=True, cyclic=False):
        """A surface through a (rows, cols, 3) lattice. It faces cross(row step, column step)."""
        p = np.asarray(points, float)
        rows, cols = p.shape[:2]
        last = cols if cyclic else cols-1
        idx = []
        for i in range(rows-1):
            for j in range(last):
                a, b = i*cols+j, i*cols+(j+1) % cols
                idx += [(a, a+cols, b+cols), (a, b+cols, b)]
        colour = np.asarray(lin(col) if isinstance(col, str) else col, float)
        if colour.ndim == 3:
            colour = colour.reshape(-1, colour.shape[-1])
        flat = p.reshape(-1, 3)
        tri = np.asarray(idx)
        face = np.cross(flat[tri[:, 1]]-flat[tri[:, 0]], flat[tri[:, 2]]-flat[tri[:, 0]])
        keep = np.linalg.norm(face, axis=1) > 1e-10
        tri, face = tri[keep], face[keep]
        if smooth:
            nrm = np.zeros_like(flat)
            for k in range(3):
                np.add.at(nrm, tri[:, k], face)
            nrm[np.linalg.norm(nrm, axis=1) < 1e-12] = (0, 0, 1)
            self.add(mat, flat, nrm, colour, tri, uv)
        else:
            colour = colour if colour.ndim == 1 else colour[tri.reshape(-1)]
            self.add(mat, flat[tri.reshape(-1)], np.repeat(unit(face), 3, axis=0), colour,
                     np.arange(len(tri)*3).reshape(-1, 3),
                     None if uv is None else np.asarray(uv)[tri.reshape(-1)])

    def card(self, col, centre, width, height, mat, turn=0., pitch=0., roll=0., spin=0.):
        """A textured rectangle standing in the XZ plane before it is rotated. `spin` turns it in its plane."""
        r = rot(turn, pitch, roll)
        c, s = cos(radians(spin)), sin(radians(spin))
        right = r @ np.array([c, 0, s])*width/2
        up = r @ np.array([-s, 0, c])*height/2
        o = np.asarray(centre, float)
        normal = unit(np.cross(right, up))
        if mat in ("needles", "vines", "bloom"):
            from textures import outline

            ring = outline(mat)
        else:
            ring = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)], float)
        pos = o+right*ring[:, :1]+up*ring[:, 1:]
        uv = np.column_stack([ring[:, 0]*.5+.5, .5-ring[:, 1]*.5])
        fan = [(0, i, i+1) for i in range(1, len(ring)-1)]
        self.add(mat, pos, [normal]*len(ring), lin(col), fan, uv)

    def disc(self, col, centre, rx, ry, mat="shade", turn=0.):
        """A soft round patch lying flat, for contact shading."""
        r = rot(turn)
        o = np.asarray(centre, float)
        x, y = r @ (rx, 0, 0), r @ (0, ry, 0)
        self.add(mat, [o-x-y, o+x-y, o+x+y, o-x+y], [(0, 0, 1)]*4, lin(col), [(0, 1, 2), (0, 2, 3)],
                 [(0, 1), (1, 1), (1, 0), (0, 0)])

    def glow(self, col, centre, size, turn=0.):
        self.card(col, centre, size, size, "halo", turn=turn)

    # ---- out

    def asset(self):
        a = Asset(self.name)
        from textures import png

        for mat in self.pieces:
            rough, metal, extra = MATERIALS[mat]
            args = dict(roughness=rough, metallic=metal, **extra)
            if mat in TEXTURED:
                args["base_map"] = png(mat)
                args.setdefault("base_color", (1., 1., 1.))
            else:
                args.setdefault("base_color", (1., 1., 1.))
            a.material(mat, **args)
        for mat, pieces in self.pieces.items():
            # Cut-outs and see-through materials keep alpha 1, which leaves their texture's alpha alone.
            through = "alpha_mode" in MATERIALS[mat][2]
            for number, group in enumerate(_separate(pieces)):
                pos = np.vstack([g[0] for g in group])
                offsets = np.cumsum([0]+[len(g[0]) for g in group[:-1]])
                idx = np.vstack([g[4]+o for g, o in zip(group, offsets)])
                colour = np.vstack([np.column_stack([g[3][:, :3], np.full(len(g[0]), 1. if g[5] or through else THIN_ALPHA)])
                                    for g in group])
                a.part(mesh(pos, idx, normals=np.vstack([g[1] for g in group]), uv0=np.vstack([g[2] for g in group]),
                            colors=colour), group=mat, material=mat)
        return a


def _sound(pos, nrm, col, uv, idx):
    """Drop slivers. Where a shared normal would face away from its triangle, give that triangle its own."""
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    face = np.cross(b-a, c-a)
    area = np.linalg.norm(face, axis=1)
    longest = np.maximum.reduce([np.linalg.norm(b-a, axis=1), np.linalg.norm(c-b, axis=1),
                                 np.linalg.norm(a-c, axis=1)])
    keep = area > np.maximum(longest**2*1e-4, 1e-11)
    idx, face = idx[keep], unit(face[keep])
    bad = np.einsum("ij,ikj->ik", face, nrm[idx]).min(1) < .08
    if bad.any():
        extra = idx[bad].reshape(-1)
        start = len(pos)
        idx = idx.copy()
        idx[bad] = np.arange(len(extra)).reshape(-1, 3)+start
        pos = np.vstack([pos, pos[extra]])
        nrm = np.vstack([nrm, np.repeat(face[bad], 3, axis=0)])
        col = np.vstack([col, col[extra]])
        uv = np.vstack([uv, uv[extra]])
    used = np.zeros(len(pos), bool)
    used[idx] = True
    if not used.all():
        order = np.cumsum(used)-1
        pos, nrm, col, uv, idx = pos[used], nrm[used], col[used], uv[used], order[idx]
    return pos, nrm, col, uv, idx


def _separate(pieces):
    """Sort pieces into groups whose bounding boxes keep apart."""
    groups = []
    for piece in pieces:
        lo, hi = piece[6]-2e-4, piece[7]+2e-4
        for g in groups:
            n = g["n"]
            if not np.any(np.all((g["lo"][:n] <= hi) & (g["hi"][:n] >= lo), axis=1)):
                break
        else:
            g = dict(items=[], lo=np.empty((64, 3)), hi=np.empty((64, 3)), n=0)
            groups.append(g)
        n = g["n"]
        if n == len(g["lo"]):
            g["lo"] = np.vstack([g["lo"], np.empty_like(g["lo"])])
            g["hi"] = np.vstack([g["hi"], np.empty_like(g["hi"])])
        g["lo"][n], g["hi"][n] = lo, hi
        g["n"] = n+1
        g["items"].append(piece)
    return [g["items"] for g in groups]
