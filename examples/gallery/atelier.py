"""Small, explicit surface vocabulary for carved masonry in Gallery of Tides.

Coordinates stay in metres until attachment to a Greenware part. Each workpiece
has an editing key. A frame inherits the same stock, including when it is
reflected, so paired ornament is edited just once. Finishes batch at export.
"""
from collections import defaultdict
from functools import wraps
from math import cos, sin, pi, radians

import numpy as np

TAU = 2 * pi
AXIS = np.eye(3)
X, Y, Z = AXIS
WHITE = (1., 1., 1.)


def unit(v):
    v = np.asarray(v, dtype=float)
    length = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.min(length) < 1e-10:
        raise ValueError("Zero-length carving axis")
    return v / length


def turn(deg):
    a = radians(deg)
    return np.array(((cos(a), -sin(a), 0), (sin(a), cos(a), 0), (0, 0, 1)))


def outline(width, depth, c=0):
    """A rectangle in plan, optionally clipping the four corners."""
    x, y = width / 2, depth / 2
    if width <= 0 or depth <= 0 or not 0 <= c < min(x, y):
        raise ValueError(f"Invalid plan {width} by {depth} chamfer {c}")
    if not c:
        return np.array([(-x, -y), (x, -y), (x, y), (-x, y)])
    return np.array([(-x+c, -y), (x-c, -y), (x, -y+c), (x, y-c),
                     (x-c, y), (-x+c, y), (-x, y-c), (-x, -y+c)])


def disk_angles(n, start=0):
    return np.linspace(start, start + TAU, n + 1)


def grid_indices(rows, cols):
    i = np.arange((rows - 1) * cols).reshape(rows - 1, cols)[:, :-1, None]
    return (i + (0, 1, cols + 1, 0, cols + 1, cols)).reshape(-1, 3)


def strip_distance(a, axis):
    step = np.linalg.norm(np.diff(a, axis=axis), axis=-1)
    zeros = np.zeros_like(np.take(step, [0], axis=axis))
    return np.concatenate((zeros, np.cumsum(step, axis=axis)), axis=axis)


def carving(operation):
    """One stock piece per outermost cutting operation.

    A carved arch has a front, a back and an inner reveal. They form one part.
    The adjoining relief and fasteners remain separate editable parts even if
    they happen to use the same material as the arch.
    """
    @wraps(operation)
    def make(self, role, *args, **kwargs):
        if self.piece is not None:
            return operation(self, role, *args, **kwargs)
        prefix = f"{role}_{operation.__name__}"
        self.sequence[prefix] += 1
        self.piece = f"{prefix}_{self.sequence[prefix]:03d}"
        try:
            return operation(self, role, *args, **kwargs)
        finally:
            self.piece = None
    return make


class Atelier:
    """An orthonormal frame on the workbench. A child writes to the parent module."""

    def __init__(self, origin=(0, 0, 0), matrix=AXIS, shared=None):
        self.origin = np.asarray(origin, dtype=float)
        self.matrix = np.asarray(matrix, dtype=float)
        self.mirror = np.linalg.det(self.matrix) < 0
        if shared is None:
            self.parts, self.sequence, self.piece = defaultdict(list), defaultdict(int), None
        else:
            self.parts, self.sequence, self.piece = shared.parts, shared.sequence, shared.piece

    def local(self, at=(0, 0, 0), yaw=0, axes=None):
        basis = np.column_stack(axes) if axes is not None else turn(yaw)
        return Atelier(self.place(at), self.matrix @ basis, self)

    def place(self, p):
        return np.asarray(p) @ self.matrix.T + self.origin

    def surface(self, role, p, f, normals, uv, tone=WHITE):
        """Append indexed triangles with authored corner normals and linear light tints."""
        p = np.asarray(p).reshape(-1, 3)
        n = np.broadcast_to(np.asarray(normals).reshape(-1, 3), p.shape)
        f = np.asarray(f, dtype=np.int32).reshape(-1, 3)
        if self.mirror:
            f = f[:, ::-1]
        colour = np.asarray(tone, dtype=float)
        if colour.ndim > 1:
            colour = colour.reshape(-1, 3)
        self.parts[role].append((self.place(p), f, n @ self.matrix.T,
                                 np.asarray(uv).reshape(-1, 2), np.broadcast_to(colour, p.shape), self.piece))

    def join_plane(self, axis, *positions, direction=0):
        """Omit burial caps at exact module joints, e.g. two identical bays.

        Both modules contribute the same section here. Their end caps would be
        internal to the assembled wall. Keep all faces entering the next bay.
        """
        for role, chunks in self.parts.items():
            keep = []
            for p, f, n, uv, colour, piece in chunks:
                at = p[f, axis]
                interior = np.zeros(len(f), dtype=bool)
                for value in positions:
                    interior |= np.max(np.abs(at-value), axis=1) < 1.e-7
                if direction:
                    interior &= direction*n[f[:, 0], axis] > .99
                if not np.any(interior):
                    keep.append((p, f, n, uv, colour, piece))
                elif not np.all(interior):
                    take, remap = np.unique(f[~interior], return_inverse=True)
                    keep.append((p[take], remap.reshape(-1, 3), n[take], uv[take], colour[take], piece))
            self.parts[role] = keep

    @staticmethod
    def combine(chunks):
        pts, faces, normals, uv, colours, _ = zip(*chunks, strict=True)
        starts = np.cumsum([0] + [len(ps) for ps in pts[:-1]])
        idx = np.concatenate([f + i for f, i in zip(faces, starts, strict=True)])
        return (np.concatenate(pts), idx, np.concatenate(normals),
                np.concatenate(uv), np.concatenate(colours))

    def groups(self):
        """Surfaces per material for the independent geometry checks."""
        for role, chunks in self.parts.items():
            yield (role, *self.combine(chunks))

    def cursor(self):
        """Mark the beginning of an assembly that should cast shadow on itself."""
        return {role: len(chunks) for role, chunks in self.parts.items()}

    def contact(self, strength=.57, pitch=.024, since=None):
        """Add local relief from this working set of carvings, once before assembly.

        Limit the falloff on long unbroken blocks, whose sparse corners cannot
        hold the detail. Floor and plinth contact use their own physical survey.
        """
        from statuary import cavity

        pieces = [(role, i, chunk) for role, chunks in self.parts.items()
                  for i, chunk in enumerate(chunks) if i >= (since or {}).get(role, 0)]
        p, f, n, _, _ = self.combine([chunk for _, _, chunk in pieces])
        visibility = cavity(p, f, n, size=pitch)
        i, j = f.ravel(), np.roll(f, 1, axis=1).ravel()
        edges = np.linalg.norm(p[i]-p[j], axis=1)
        span = np.zeros(len(p))
        np.maximum.at(span, i, edges)
        np.maximum.at(span, j, edges)
        # A little warm reflected light stays in the relief.
        amount = (1.-visibility)*strength/(1.+(span/1.7)**2)
        tone = 1. - amount[:, None] * (.89, .95, 1.)
        start = 0
        for role, row, (p, f, n, uv, colour, key) in pieces:
            end = start + len(p)
            self.parts[role][row] = (p, f, n, uv, colour*tone[start:end], key)
            start = end

    def finish(self, name, collisions=(), textures=True, materials=None):
        from greenware import Asset, box, mesh
        from glazes import glaze

        a = Asset(name)
        for role, chunks in self.parts.items():
            coat = (materials or {}).get(role)
            a.material(role, **(coat if coat else glaze(role, textures)))
            pieces = defaultdict(list)
            for part in chunks:
                pieces[part[-1]].append(part)
            for key, rows in pieces.items():
                p, f, n, uv, colour = self.combine(rows)
                a.part(mesh(p, f, normals=n, uv0=uv, colors=colour),
                       material=role, group=role, key=key)
        for key, at, size in collisions:
            a.collider(box(*size), name=key, at=at)
        return a

    @carving
    def flat(self, role, points, tone=WHITE, uv=None, tile=3.0):
        """One or several convex polygons in CCW order, each with its own face normal."""
        p = np.asarray(points, dtype=float)
        count = p.shape[-2]
        p = p.reshape(-1, count, 3)
        u = unit(p[:, 1] - p[:, 0])
        n = unit(np.cross(u, p[:, -1] - p[:, 0]))
        if uv is None:
            v = np.cross(n, u)
            uv = p @ np.stack((u, -v), axis=-1) / tile
        else:
            uv = np.broadcast_to(uv, (*p.shape[:-1], 2))
        a = np.arange(1, count - 1)
        fan = np.stack((0 * a, a, a + 1), axis=1)
        f = fan[None, :, :] + (np.arange(len(p)) * count)[:, None, None]
        self.surface(role, p, f, np.broadcast_to(n[:, None, :], p.shape), uv, tone)

    @carving
    def strip(self, role, a, b, tone=WHITE, closed=True, tile=3.0):
        """Faceted trim from one contour to another."""
        a, b = np.asarray(a), np.asarray(b)
        if closed:
            a, b = np.concatenate((a, a[:1])), np.concatenate((b, b[:1]))
        self.flat(role, np.stack((a[:-1], a[1:], b[1:], b[:-1]), axis=1), tone, tile=tile)

    @carving
    def grid(self, role, p, normals=None, uv=None, tone=WHITE, reverse=False, tile=3.0):
        """Rows follow V and columns follow U. U cross V gives the face normal."""
        p = np.asarray(p, dtype=float)
        rows, cols = p.shape[:2]
        if normals is None:
            normals = unit(np.cross(np.gradient(p, axis=1), np.gradient(p, axis=0)))
        if uv is None:
            u = strip_distance(p, 1).mean(axis=0)
            v = -strip_distance(p, 0).mean(axis=1)
            uv = np.stack(np.meshgrid(u, v), axis=-1) / tile
        f = grid_indices(rows, cols)
        self.surface(role, p, f[:, ::-1] if reverse else f,
                     -np.asarray(normals) if reverse else normals, uv, tone)

    @carving
    def panel(self, role, at, width, height, tone=WHITE):
        """Image fills a vertical panel. Local front is -Y and image origin is upper left."""
        p = np.asarray(at) + np.array([(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)]) * (
            width * .5, 1, height * .5)
        self.flat(role, p, tone, uv=[(0, 1), (1, 1), (1, 0), (0, 0)])

    @carving
    def box(self, role, at, size, tone=WHITE, clip=0, bevel=0, caps=True):
        """Masonry or metal billet, with optional corner cuts and top and bottom chamfers."""
        w, d, h = size
        if h <= 0 or (bevel and bevel * 2 >= min(size)):
            raise ValueError(f"Invalid billet {size}, bevel {bevel}")
        p = outline(w, d, clip)
        x, y, z = at
        base = np.column_stack((p, np.zeros(len(p)))) + (x, y, z)
        if not bevel:
            lo, hi = base - .5*h*Z, base + .5*h*Z
        else:
            ring = outline(w - 2*bevel, d - 2*bevel, clip)
            q = np.column_stack((ring, np.zeros(len(ring)))) + (x, y, z)
            lo, hi = q - .5*h*Z, q + .5*h*Z
            self.strip(role, lo, base - (.5*h-bevel)*Z, tone)
            self.strip(role, base + (.5*h-bevel)*Z, hi, tone)
        self.strip(role, base - (.5*h-bevel)*Z, base + (.5*h-bevel)*Z, tone)
        if caps:
            self.flat(role, [lo[::-1], hi], tone)

    @carving
    def lathe(self, role, profile, sides=32, at=(0, 0, 0), tone=WHITE,
              caps=True, phase=0., faceted=False):
        """Radius and elevation pairs. Each break in the profile keeps its crisp arris."""
        ring = np.asarray(profile, dtype=float)
        angle = disk_angles(sides, phase)
        axis = np.column_stack((np.cos(angle), np.sin(angle), np.zeros_like(angle)))
        points = np.asarray(at) + ring[:, 0, None, None]*axis + ring[:, 1, None, None]*Z
        if faceted:
            for i in range(len(points)-1):
                self.strip(role, points[i], points[i+1], tone, closed=False)
        else:
            v = np.cumsum(np.r_[0., np.linalg.norm(np.diff(ring, axis=0), axis=1)])
            u = (angle - phase) * np.mean(ring[:, 0])
            for i, (dr, dz) in enumerate(np.diff(ring, axis=0)):
                n = unit(axis * dz - dr * Z)
                uv = np.stack(np.meshgrid(u, -v[i:i+2]), axis=-1) / 3.
                self.grid(role, points[i:i+2], np.stack([n, n]), uv=uv, tone=tone)
        if caps:
            self.flat(role, points[0, -1:0:-1], tone)
            self.flat(role, points[-1, :-1], tone)

    @carving
    def band(self, role, at, inner, outer, depth, tone=WHITE, a0=-pi/2, a1=pi/2, div=24):
        """Extruded round arch, centred in Y. Arguments are angles from the crown."""
        a = np.linspace(a0, a1, div+1)
        pose = np.column_stack((np.sin(a), a * 0., np.cos(a)))
        p = np.asarray(at) + np.array([inner, outer])[:, None, None] * pose
        front, back = p - depth * .5 * Y, p + depth * .5 * Y
        self.grid(role, front, normals=-Y, tone=tone)
        self.grid(role, back[::-1], normals=Y, tone=tone)
        for j in (0, 1):
            self.grid(role, [front[j], back[j]], np.stack((pose, pose)), reverse=j == 0, tone=tone)
        if abs(a1 - a0) < TAU - .0001:
            self.flat(role, [front[0, 0], front[1, 0], back[1, 0], back[0, 0]], tone)
            self.flat(role, [front[1, -1], front[0, -1], back[0, -1], back[1, -1]], tone)


    @carving
    def pipe(self, role, path, radius, sides=7, tone=WHITE, up=Z, caps=False):
        """Plane curve with circular section, including a variable radius or rolled edge."""
        path = np.asarray(path, dtype=float)
        tangent = unit(np.gradient(path, axis=0))
        loop = len(path)>3 and np.linalg.norm(path[0]-path[-1]) < 1.e-8
        if loop:
            # A path can arrive at the first control point from a different
            # angle. Average across that joint so the two tool rings coincide.
            path[-1] = path[0]
            tangent[[0, -1]] = unit(path[1]-path[-2])
        side = unit(np.cross(up, tangent))
        other = np.cross(tangent, side)
        a = disk_angles(sides)
        outward = side[:, None, :] * np.cos(a)[None, :, None] + other[:, None, :] * np.sin(a)[None, :, None]
        radii = np.broadcast_to(radius, (len(path),))
        p = path[:, None, :] + radii[:, None, None] * outward
        length = np.cumsum(np.r_[0., np.linalg.norm(np.diff(path, axis=0), axis=1)])
        dr = np.gradient(radii, length)
        if loop:
            dr[[0, -1]] = (radii[1]-radii[-2])/(length[1]+length[-1]-length[-2])
        normals = unit(outward - (dr[:, None]*tangent)[:, None, :])
        uv = np.stack(np.meshgrid(a * np.mean(radii), -length), axis=-1) / 3
        self.grid(role, p, normals, uv=uv, tone=tone)
        if caps:
            self.flat(role, [p[0, -1:0:-1], p[-1, :-1]], tone)

    @carving
    def beam(self, role, a, b, width, depth, tone=WHITE, along=Y):
        """A square-cut length from end to end. The second dimension follows along."""
        d = np.asarray(b) - a
        z = unit(d)
        x = unit(np.cross(along, z))
        self.local(a, axes=(x, np.cross(z, x), z)).box(
            role, (0, 0, np.linalg.norm(d)/2), (width, depth, np.linalg.norm(d)), tone)

    @carving
    def gem(self, role, at, w, h, thickness, sides=8, tone=WHITE, bed=0.):
        """Cabochon on a front face, its high point towards -Y."""
        angles = np.arange(sides)*TAU/sides
        contour = np.array(at) + np.column_stack((w*np.cos(angles), 0*angles, h*np.sin(angles)))
        tip = np.asarray(at) - Y*thickness
        self.flat(role, np.stack((contour, np.roll(contour, -1, axis=0),
                                  np.broadcast_to(tip, contour.shape)), axis=1), tone)
        if bed:
            self.strip(role, contour+bed*Y, contour, tone)

    def corona(self, at, radius, rays=12, role="gilt", tone=WHITE):
        """Worked sun, with a high spine alternating with recessed short rays."""
        a = np.arange(rays)*TAU/rays
        radial = np.column_stack((np.sin(a), np.zeros(rays), np.cos(a)))
        across = np.column_stack((np.cos(a), np.zeros(rays), -np.sin(a)))
        outer = radius*(.89 + .11*np.cos(a*rays/2))
        root = np.asarray(at) + radius*.17*radial
        tip = np.asarray(at) + radial*outer[:, None]
        lobe = np.asarray(at) + radius*.40*radial
        width = radius * 1.12 / rays
        left, right = lobe - width*across, lobe + width*across
        spine = lobe - radius*.17*Y
        faces = [(root, right, spine), (spine, right, tip), (spine, tip, left), (root, spine, left)]
        self.flat(role, np.concatenate([np.stack(f, axis=1) for f in faces]), tone)
        self.gem(role, np.asarray(at)-.035*radius*Y, .245*radius, .245*radius,
                 .23*radius, max(8, rays), tone)

    def fan(self, at, width, height, role="gilt", n=9, bed=None):
        """Scallop-shell overdoor, carved into the face of a front-facing block."""
        # Convex hinges alternate with valleys. The shell ripples out at the lip.
        a = np.linspace(-1.15, 1.15, 2*n + 1)
        fold = np.sin(np.arange(2*n + 1) * pi/2)**2
        p = np.empty((4, len(a), 3))
        for j, t in enumerate((.08, .38, .79, 1.)):
            p[j, :, 0] = .5 * width * (t**1.2) * np.sin(a)
            p[j, :, 1] = -height * (.1 + .12*fold) * np.sin(t * 2.6)
            p[j, :, 2] = height * t * (.34 + .66*np.cos(a)) * (.95 + .05*fold)
        p += np.asarray(at)
        for j in range(3):
            self.strip(role, p[j], p[j+1], closed=False)
        # Follow every fold back into the backing block. Oblique views from
        # the nave can otherwise see the wall through the edge of the relief.
        lip = np.vstack((p[0], p[1:-1,-1], p[-1,::-1], p[-2:0:-1,0]))
        back = lip.copy()
        bed = max(.038,.073*height) if bed is None else bed
        back[:,1] = at[1]+bed
        self.strip(role, back, lip, tone=.74)
        self.gem(role, at, .09*width, .13*height, .15*height, 8, bed=bed)
