"""Small metric stock shapes, with UV distances and stable editing keys.

A module shares one set of workpieces between all of its local frames. The
local -Y side is the front of a wall, +Z the spindle of a turned fitting.
"""
from collections import defaultdict
from functools import wraps
from math import pi, radians

import numpy as np


X, Y, Z = np.eye(3)
TAU = 2*pi
WHITE = (1., 1., 1.)

# Linear light tints. Shared tools, different surface treatments.
ALLOYS = {
    "iron": (.211, .236, .236), "enamel": (.094, .234, .221),
    "brass": (.997, .587, .211), "copper": (.913, .376, .172),
    "steel": (.539, .538, .46), "primer": (.596, .119, .057),
    "tar": (.042, .048, .047),
}
ROCK = {
    "basalt": (.421, .483, .546), "ashlar": (.892, .865, .771),
    "chalk": (.971, .951, .851), "pitch": (.026, .03, .037),
}


def unit(v):
    length = np.linalg.norm(v, axis=-1, keepdims=True)
    if float(np.min(length)) < 1.e-10:
        raise ValueError("Empty section")
    return np.asarray(v, dtype=float)/length


def distance(p, axis):
    length = np.linalg.norm(np.diff(p, axis=axis), axis=-1)
    zero = np.zeros_like(np.take(length, [0], axis=axis))
    return np.concatenate([zero, np.cumsum(length, axis=axis)], axis=axis)


def path_grid(rows, cols):
    q = np.arange((rows-1)*cols).reshape(-1, cols)[:, :-1, None]
    return (q+(0, 1, cols+1, 0, cols+1, cols)).reshape(-1, 3)


def perimeter(w, d, bevel):
    x, y = w/2, d/2
    if x <= bevel or y <= bevel or bevel < 0:
        raise ValueError("Invalid rectangle")
    if not bevel:
        return np.array([[-x, -y], [x, -y], [x, y], [-x, y]])
    return np.array([[-x+bevel, -y], [x-bevel, -y], [x, -y+bevel], [x, y-bevel],
                     [x-bevel, y], [-x+bevel, y], [-x, y-bevel], [-x, -y+bevel]])


def piece(operation):
    """Keep faces and edge chamfers of the same workpiece under one key."""
    @wraps(operation)
    def place(self, role, *args, **kwargs):
        if self.chunk is not None:
            return operation(self, role, *args, **kwargs)
        name = role+"_"+operation.__name__
        self.count[name] += 1
        self.chunk = []
        try:
            operation(self, role, *args, **kwargs)
            p, f, n, uv, c = zip(*self.chunk, strict=True)
            base = np.cumsum([0]+[len(row) for row in p[:-1]])
            ix = np.concatenate([row+i for row, i in zip(f, base, strict=True)])
            finish = "metal" if role in ALLOYS else "rock" if role in ROCK else role
            tint = np.asarray(ALLOYS.get(role, ROCK.get(role, WHITE)))
            self.parts[finish][f"{name}_{self.count[name]:03d}"] = (
                np.concatenate(p), ix, np.concatenate(n), np.concatenate(uv),
                np.clip(np.concatenate(c)*tint, 0, 1))
        finally:
            self.chunk = None
    return place


class Works:
    def __init__(self, at=(0, 0, 0), axes=(X, Y, Z), parent=None):
        self.origin = np.asarray(at)
        self.matrix = np.column_stack(axes)
        if parent is None:
            self.parts = defaultdict(dict)
            self.count = defaultdict(int)
            self.chunk = None
        else:
            self.origin = parent.origin+parent.matrix@self.origin
            self.matrix = parent.matrix@self.matrix
            self.parts, self.count, self.chunk = parent.parts, parent.count, parent.chunk
        self.mirror = np.linalg.det(self.matrix) < 0

    def local(self, at=(0, 0, 0), *, axes=None, turn=0):
        a = radians(turn)
        return Works(at, axes if axes is not None else (
            np.cos(a)*X+np.sin(a)*Y, -np.sin(a)*X+np.cos(a)*Y, Z), self)

    def spindle(self, at, axis, edge=X):
        z = unit(axis)
        y = unit(np.cross(z, edge))
        return self.local(at, axes=(np.cross(y, z), y, z))

    def surface(self, p, f, n, uv, tone):
        p = np.asarray(p).reshape(-1, 3)
        n = np.broadcast_to(np.asarray(n).reshape(-1, 3), p.shape)
        f = np.asarray(f).reshape(-1, 3)
        c = np.asarray(tone)
        if c.ndim > 1:
            c = c.reshape(-1, 3)
        self.chunk.append((self.origin+p@self.matrix.T, f[:, ::-1] if self.mirror else f,
                           n@self.matrix.T, np.asarray(uv).reshape(-1, 2), np.broadcast_to(c, p.shape)))

    @piece
    def flat(self, role, p, tone=WHITE, uv=None):
        """A convex polygon or set of convex polygons with crisp edges."""
        p = np.asarray(p, dtype=float)
        count = p.shape[-2]
        p = p.reshape(-1, count, 3)
        u = unit(p[:, 1]-p[:, 0])
        normal = unit(np.cross(u, p[:, -1]-p[:, 0]))
        if uv is None:
            uv = p@np.stack((u, np.cross(u, normal)), axis=-1)/3
        fan = np.arange(1, count-1)
        f = np.stack((0*fan, fan, fan+1), axis=1)
        f = f[None] + (np.arange(len(p))*count)[:, None, None]
        self.surface(p, f, np.broadcast_to(normal[:, None], p.shape), uv, tone)

    @piece
    def strip(self, role, a, b, tone=WHITE, closed=True):
        if closed:
            a, b = np.vstack((a, a[0])), np.vstack((b, b[0]))
        self.flat(role, np.stack((a[:-1], a[1:], b[1:], b[:-1]), axis=1), tone)

    @piece
    def grid(self, role, p, normals=None, tone=WHITE, uv=None, reverse=False):
        """An indexed ruled surface. The first row runs along local U."""
        p = np.asarray(p, dtype=float)
        if normals is None:
            normals = unit(np.cross(np.gradient(p, axis=1), np.gradient(p, axis=0)))
        if uv is None:
            u = distance(p, 1).mean(axis=0)
            v = -distance(p, 0).mean(axis=1)
            uv = np.stack(np.meshgrid(u, v), axis=-1)/3
        f = path_grid(*p.shape[:2])
        self.surface(p, f[:, ::-1] if reverse else f, -np.asarray(normals) if reverse else normals,
                     uv, tone)

    @piece
    def box(self, role, at, size, tone=WHITE, *, clip=0, edge=0, caps=True):
        w, d, h = size
        if h <= 2*edge:
            raise ValueError(f"Invalid bevel for {role}")
        foot = perimeter(w, d, clip)
        base = np.asarray(at)+np.column_stack((foot, np.zeros(len(foot))))
        low, high = base - (.5*h-edge)*Z, base + (.5*h-edge)*Z
        self.strip(role, low, high, tone)
        if edge:
            outline = perimeter(w-2*edge, d-2*edge, clip)
            inset = np.asarray(at)+np.column_stack((outline, np.zeros(len(outline))))
            lo, hi = inset-h*.5*Z, inset+h*.5*Z
            self.strip(role, lo, low, tone)
            self.strip(role, high, hi, tone)
            low, high = lo, hi
        if caps:
            self.flat(role, [low[::-1], high], tone)

    @piece
    def beam(self, role, start, end, width, depth, tone=WHITE, *, across=Y):
        v = np.asarray(end)-start
        h = np.linalg.norm(v)
        dx = unit(np.cross(across, v))
        self.spindle(start, v, dx).box(role, .5*h*Z, (width, depth, h), tone)

    @piece
    def lathe(self, role, profile, sides=20, at=(0, 0, 0), tone=WHITE, *, caps=True,
              phase=0., faceted=False):
        """Turn successive radii and heights, with a sharp edge at each break."""
        rings = np.asarray(profile)
        a = np.linspace(phase, phase+TAU, sides+1)
        radial = np.column_stack((np.cos(a), np.sin(a), a*0))
        p = np.asarray(at)+rings[:, 0, None, None]*radial+rings[:, 1, None, None]*Z
        dr = np.diff(rings, axis=0)
        arc = np.r_[0, np.cumsum(np.linalg.norm(dr, axis=1))]
        for i, (dw, dh) in enumerate(dr):
            if faceted:
                self.strip(role, p[i], p[i+1], tone, closed=False)
            else:
                n = unit(dh*radial-dw*Z)
                uv = np.stack(np.meshgrid(rings[:, 0].mean()*(a-phase), -arc[i:i+2]), axis=-1)/3
                self.grid(role, p[i:i+2], [n, n], tone, uv)
        if caps:
            self.flat(role, [p[0, -1:0:-1], p[-1, :-1]], tone)

    @piece
    def tube(self, role, path, radius, tone=WHITE, *, sides=10, up=Z, caps=True):
        """A bent run of round stock. The preferred up vector is normal to the bend."""
        path = np.asarray(path, dtype=float)
        tangent = unit(np.gradient(path, axis=0))
        loop = len(path)>3 and np.linalg.norm(path[0]-path[-1]) < 1.e-8
        if loop:
            tangent[0] = tangent[-1] = unit(path[1]-path[-2])
        across = unit(np.cross(up, tangent))
        a = np.linspace(0, TAU, sides+1)
        n = across[:, None, :]*np.cos(a)[None, :, None]+np.cross(tangent, across)[:, None, :]*np.sin(a)[None, :, None]
        p = path[:, None, :]+radius*n
        self.grid(role, p, n, tone)
        if caps and not loop:
            self.flat(role, [p[0, -1:0:-1], p[-1, :-1]], tone)

    @piece
    def arch(self, role, at, inner, outer, depth, tone=WHITE, *,
             start=-pi/2, end=pi/2, steps=24):
        angle = np.linspace(start, end, steps+1)
        radial = np.column_stack((np.sin(angle), angle*0, np.cos(angle)))
        self.arc(role, np.asarray(at)+inner*radial, np.asarray(at)+outer*radial, depth,
                 tone, radial, caps=end-start<TAU-.0001)

    @piece
    def arc(self, role, inner, outer, depth, tone=WHITE, radial=None, *, caps=True):
        front, back = np.asarray([inner, outer])-.5*depth*Y, np.asarray([inner, outer])+.5*depth*Y
        self.grid(role, front, -Y, tone)
        self.grid(role, back[::-1], Y, tone)
        n = None if radial is None else np.stack((radial, radial))
        self.grid(role, [front[0], back[0]], n, tone, reverse=True)
        self.grid(role, [front[1], back[1]], n, tone)
        if caps:
            self.flat(role, [front[0, 0], front[1, 0], back[1, 0], back[0, 0]], tone)
            self.flat(role, [front[1, -1], front[0, -1], back[0, -1], back[1, -1]], tone)

    def finish(self, name):
        from greenware import Asset, mesh

        from finishes import coating
        output = Asset(name)
        for role, rows in self.parts.items():
            output.material(role, **coating(role))
            for key, (p, f, n, uv, colour) in rows.items():
                output.part(mesh(p, f, normals=n, uv0=uv, colors=colour),
                            material=role, group=key.split("_")[0], key=key)
        return output
