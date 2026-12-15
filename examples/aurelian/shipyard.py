"""Half tooling for Aurelian and her berth. Coordinates in metres, bow at -Y.

Press the two sides from the same pattern. Reflect *finished* indexed
geometry and its normals together, then reverse the triangle winding. A
motif, rib, or even a porthole therefore needs only one set of dimensions.
"""
from collections import defaultdict
from math import pi
import numpy as np

X, Y, Z = np.eye(3)
ONE = (1., 1., 1.)
TAU = 2*pi


def normalize(v):
    scale = np.linalg.norm(v, axis=-1, keepdims=True)
    if not (scale > 1.e-12).all():
        raise ValueError("degenerate station or direction")
    return v / scale


def fair(table, at):
    """Monotone cubic Hermite station curves. No overshoot at a chine."""
    a = np.asarray(table, float)
    x, y = a[:, 0], a[:, 1:]
    dx = np.diff(x)
    if np.any(dx <= 0):
        raise ValueError("stations must be ordered")
    slope = np.diff(y, axis=0)/dx[:, None]
    m = np.zeros_like(y)
    m[0], m[-1] = slope[0], slope[-1]
    w, v = (2*dx[1:]+dx[:-1])[:, None], (dx[1:]+2*dx[:-1])[:, None]
    p, q = slope[:-1], slope[1:]
    np.divide((w+v)*p*q, w*q+v*p, out=m[1:-1], where=p*q>0)
    at = np.clip(np.asarray(at, float), x[0], x[-1])
    i = np.searchsorted(x, at, side="right").clip(1, len(x)-1) - 1
    h = dx[i, None]
    t = (at[..., None]-x[i, None])/h
    return (y[i] + (y[i+1]-y[i])*t*t*(3-2*t)
            + h*t*(1-t)*((1-t)*m[i]-t*m[i+1]))


def span(a, b, step=14.):
    return np.linspace(a, b, max(3, int(np.ceil((b-a)/step))+1))


def cell(a, axis):
    line = np.linalg.norm(np.diff(a, axis=axis), axis=-1).mean(axis=1-axis)
    return np.r_[0., np.cumsum(line)]


def bevel(w, d, c):
    a, b = w*.5, d*.5
    c = min(c, a*.875, b*.875)
    return np.array([[-a+c, -b], [a-c, -b], [a, -b+c], [a, b-c],
                     [a-c, b], [-a+c, b], [-a, b-c], [-a, -b+c]])


class Press:
    def __init__(self):
        self.alloy = defaultdict(list)
        self.cast = defaultdict(list)
        self.zone = "shell"
        self.number = defaultdict(int)
        self.casting = None

    def begin(self, region):
        """Start a named section. Feed a continuous skin to one part per finish."""
        self.zone = region

    def key(self, metal, kind):
        stem = f"{self.zone}_{kind}_{metal}"
        self.number[stem] += 1
        return f"{stem}_{self.number[stem]:03d}"

    def feed(self, metal, p, f, n, uv, tint=ONE):
        v = np.ascontiguousarray(p, dtype=float).reshape(-1, 3)
        n = np.broadcast_to(np.asarray(n).reshape(-1, 3), v.shape)
        c = np.broadcast_to(np.asarray(tint).reshape(-1, 3), v.shape)
        self.cast[metal].append(self.casting or self.zone+"_"+metal)
        self.alloy[metal].append((v, np.asarray(f).reshape(-1, 3), n,
                                  np.asarray(uv).reshape(-1, 2), c))

    def sheet(self, metal, p, *, reverse=False, tint=ONE, uv=None, normals=None, pitch=112):
        """An uncreased sheet. U across and V along the rows of the array."""
        p = np.asarray(p, float)
        r, c = p.shape[:2]
        if normals is None:
            normals = normalize(np.cross(np.gradient(p, axis=1), np.gradient(p, axis=0)))
        if uv is None:
            uv = np.stack(np.meshgrid(cell(p, 1), -cell(p, 0)), -1)/pitch
        idx = np.arange((r-1)*c).reshape(r-1, c)[:, :-1, None]
        faces = (idx + [0, 1, c+1, 0, c+1, c]).reshape(-1, 3)
        if reverse:
            faces, normals = faces[:, ::-1], -normals
        self.feed(metal, p, faces, normals, uv, tint)

    def flat(self, metal, polygon, tint=ONE):
        """One or several convex faces with a sharp edge to the next face."""
        p = np.asarray(polygon, float)
        n = p.shape[-2]
        p = p.reshape(-1, n, 3)
        u = normalize(p[:, 1]-p[:, 0])
        w = normalize(np.cross(u, p[:, -1]-p[:, 0]))
        uv = p @ np.stack((u, np.cross(u, w)), -1)/112
        a = np.arange(1, n-1)
        f = np.stack((a*0, a, a+1), axis=1) + np.arange(len(p))[:, None, None]*n
        self.feed(metal, p, f, np.broadcast_to(w[:, None, :], p.shape), uv, tint)

    def stack(self, metal, lo, hi, tint=ONE, lids=False):
        lo, hi = np.asarray(lo), np.asarray(hi)
        self.flat(metal, np.stack((lo, np.roll(lo, -1, 0),
                                   np.roll(hi, -1, 0), hi), 1), tint)
        if lids:
            self.flat(metal, [lo[::-1], hi], tint)

    def rib(self, metal, path, up, r, sides=6, *, depth=None, caps=False, tint=ONE):
        self.casting = self.key(metal, 'rib')
        p = np.asarray(path, float)
        d = normalize(np.gradient(p, axis=0))
        u = normalize(np.cross(up, d))
        v = np.cross(d, u)
        angle = np.linspace(0, TAU, sides+1)
        radial = np.broadcast_to(np.asarray(r), (len(p),))[:, None, None]
        high = radial if depth is None else np.broadcast_to(depth, (len(p),))[:, None, None]
        rings = (p[:, None] + u[:, None]*np.cos(angle)[None, :, None]*radial
                 + v[:, None]*np.sin(angle)[None, :, None]*high)
        self.sheet(metal, rings, tint=tint)
        if caps:
            self.flat(metal, [rings[0, -1:0:-1], rings[-1, :-1]], tint)

        self.casting = None

    def wheel(self, metal, at, profile, axis=Z, sides=20, tint=ONE, caps=True, half=False):
        """Turn a (radius, length) profile with independent hard corners."""
        self.casting = self.key(metal, 'ring')
        w = normalize(axis)
        u = normalize(np.cross(Y if abs(w[1]) < .9 else -Z, w))
        v = np.cross(w, u)
        a = np.linspace(-pi/2, pi/2, sides+1) if half else np.linspace(0, TAU, sides+1)
        plane = u*np.cos(a[:, None]) + v*np.sin(a[:, None])
        if half:
            plane[[0, -1], 0] = 0.
        shape = np.asarray(profile, float)
        rings = np.asarray(at) + plane*shape[:, 0, None, None] + w*shape[:, 1, None, None]
        for i, (dr, dz) in enumerate(np.diff(shape, axis=0)):
            n = normalize(plane*dz - w*dr)
            self.sheet(metal, rings[i:i+2], normals=np.stack((n, n)), tint=tint)
        if caps:
            for section, direction in ((rings[0], -1), (rings[-1], 1)):
                face = section if half else section[:-1]
                self.flat(metal, face[::direction], tint)

        self.casting = None

    def slab(self, metal, at, size, cut=.15, tint=ONE, axes=None, taper=1.):
        self.casting = self.key(metal, 'plate')
        w, d, h = size
        outline = bevel(w, d, cut*min(w, d))
        base = np.column_stack((outline, np.full(8, -h/2)))
        top = np.column_stack((outline*taper, np.full(8, h/2)))
        if axes is not None:
            basis = np.asarray(axes)
            base, top = base @ basis, top @ basis
        self.stack(metal, base+at, top+at, tint=tint, lids=True)

        self.casting = None

    def parts(self):
        """One paired part per casting. Independent tangency and edit checks."""
        for k, packets in self.alloy.items():
            assembled = defaultdict(list)
            for key, packet in zip(self.cast[k], packets, strict=True):
                assembled[key].append(packet)
            for key, rows in assembled.items():
                yield (key, k, *self.pair(rows))

    def pairs(self):
        for metal, packets in self.alloy.items():
            yield (metal, *self.pair(packets))

    @staticmethod
    def pair(packets):
        mirror = np.array([-1., 1., 1.])
        p, f, n, uv, c = zip(*packets)
        starts = np.cumsum([0]+[len(v) for v in p[:-1]])
        f = np.concatenate([g+i for g, i in zip(f, starts)])
        p, n, uv, c = map(np.concatenate, (p, n, uv, c))
        return (np.vstack((p, p*mirror)), np.vstack((f, f[:, ::-1]+len(p))),
               np.vstack((n, n*mirror)), np.vstack((uv, uv)), np.vstack((c, c)))

    def asset(self, name, materials):
        from greenware import Asset, mesh
        a = Asset(name)
        for metal in self.alloy:
            a.material(metal, **materials[metal])
        for key, metal, p, t, n, uv, c in self.parts():
            a.part(mesh(p, t, normals=n, uv0=uv, colors=c),
                   key=key, group=metal, material=metal)
        return a
