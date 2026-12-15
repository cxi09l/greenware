"""Stone carving and bronze casting tools for the two guardian studies.

Large anatomical masses share a continuous surface. The smaller locks and
feathers have an explicit spine, cut profile and tip, like individual strokes
of a gouge. Distances are in metres. A unit of colour is linear light.
"""
from math import cos, radians, sin

import numpy as np

from atelier import Atelier, X, Y, Z, unit

SIDES = (-1, 1)


def axes(turn):
    x, y, z = map(radians, turn)
    rx = np.array(((1, 0, 0), (0, cos(x), -sin(x)), (0, sin(x), cos(x))))
    ry = np.array(((cos(y), 0, sin(y)), (0, 1, 0), (-sin(y), 0, cos(y))))
    rz = np.array(((cos(z), -sin(z), 0), (sin(z), cos(z), 0), (0, 0, 1)))
    return rz @ ry @ rx


def sums(values, indices, n):
    return np.column_stack([np.bincount(indices, weights=c, minlength=n) for c in values.T])


def faces(q):
    return q[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3)


def normals(p, f):
    a, b, c = p[f].transpose(1, 0, 2)
    outward = unit(np.cross(b - a, c - a))
    return unit(sums(np.repeat(outward, 3, axis=0), f.ravel(), len(p)))


def average(p, q):
    a, b = q.ravel(), np.roll(q, 1, axis=1).ravel()
    weight = np.bincount(a, minlength=len(p))[:, None]
    step = sums(p[b], a, len(p))
    return step / np.maximum(weight, 1)


class Clay:
    """Model one compact field of blended landmarks, raising or hollowing the surface."""

    def __init__(self, low, high, step):
        self.grid = [np.arange(i, j + step, step) for i, j in zip(low, high)]
        self.field = np.full(tuple(map(len, self.grid)), 10.)
        self.step = step

    def _patch(self, center, span):
        region = tuple(slice(*np.searchsorted(axis, (c - r, c + r)))
                       for axis, c, r in zip(self.grid, center, span))
        coords = [axis[ix] - c for axis, ix, c in zip(self.grid, region, center)]
        return self.field[region], np.ix_(*coords)

    @staticmethod
    def _add(f, d, k, cut):
        a = -f if cut else f
        value = np.minimum(a, d)
        if k:
            value -= np.maximum(0, k - abs(a - d)) ** 2 / (4 * k)
        f[:] = -value if cut else value

    def oval(self, center, radii, turn=(0, 0, 0), k=.06, cut=False, exponent=2):
        """Three local radii with optional squaring for a cheekbone or a paw."""
        basis = axes(turn)
        width = min(radii)
        span = abs(basis) @ np.asarray(radii) * (1 + (k + self.step) / width)
        f, q = self._patch(center, span)
        power = 0
        for v, r in zip(basis.T, radii):
            value = sum(a * b for a, b in zip(q, v) if abs(b) > 1e-10) / r
            power = power + abs(value) ** exponent
        self._add(f, (power ** (1 / exponent) - 1) * width, k, cut)

    def limb(self, a, b, start, end, k=.06, cut=False, wide=X):
        """An elliptical, tapering volume between joints with hemispherical ends."""
        a, b = np.asarray(a), np.asarray(b)
        w = unit(b - a)
        length = np.linalg.norm(b - a)
        v = unit(np.cross(w, wide))
        u = np.cross(v, w)
        radius = max(*start, *end)
        span = abs(b - a) / 2 + radius * (1 + (k + self.step) / min(*start, *end))
        f, q = self._patch((a + b) / 2, span)
        x, y, z = [sum(a * c for a, c in zip(q, component)) for component in (u, v, w)]
        t = np.clip(z / length + .5, 0, 1)
        rx = start[0] + (end[0] - start[0]) * t
        ry = start[1] + (end[1] - start[1]) * t
        r = np.minimum(rx, ry)
        d = np.sqrt((x / rx) ** 2 + (y / ry) ** 2 + (np.maximum(abs(z) - length / 2, 0) / r) ** 2)
        self._add(f, (d - 1) * r, k, cut)

    def cast(self, statue, *, ground=False, tone=1., soften=.4):
        """Average zero crossings in each surface cell. Quad edges follow the three grid axes."""
        if ground:
            np.maximum(self.field, -self.grid[2][None, None, :], out=self.field)
        f = self.field
        occupied = f < 0
        # Two opposed hollows meeting on a grid face give a four-way edge.
        # Keep a little material across that face, nearest the original surface.
        for _ in range(10):
            changed = 0
            for d in range(3):
                view = np.moveaxis(occupied, d, -1)
                a, b = view[:-1, :-1], view[1:, :-1]
                c, h = view[1:, 1:], view[:-1, 1:]
                checker = (a == c) & (b == h) & (a != b)
                if checker.any():
                    values = np.moveaxis(f, d, -1)
                    i, j, k = np.nonzero(checker)
                    u, v = i + a[checker], j
                    r, t = i + ~a[checker], j + 1
                    second = values[r, t, k] < values[u, v, k]
                    u[second], v[second] = r[second], t[second]
                    values[u, v, k] = -.17*self.step
                    view[u, v, k] = True
                    changed += len(i)
            # The same pinching can occur at a single cell with two opposed
            # corners on one side of the surface and six on the other.
            starts = np.array(list(np.ndindex(2, 2, 2)))
            corners = [occupied[x:x+f.shape[0]-1, y:y+f.shape[1]-1, z:z+f.shape[2]-1]
                       for x, y, z in starts]
            number = np.sum(corners, axis=0, dtype=np.uint8)
            separated = (number == 2) | (number == 6)
            for i in range(4):
                opposed = separated & (corners[i] == corners[7-i]) & (corners[i] == (number == 2))
                for index in np.argwhere(opposed):
                    ids = starts + index
                    value = f[tuple(ids.T)]
                    point = tuple(ids[np.argmin(np.where(value >= 0, value, np.inf))])
                    occupied[point] = True
                    f[point] = -.17*self.step
                    changed += 1
            if not changed:
                break
        if any(occupied.take([0, -1], axis=i).any() for i in range(3)):
            raise ValueError("Sculpture reaches the edge of its carving block")
        points, cells = [], []
        lookup = np.arange(f.size, dtype=np.int32).reshape(f.shape)
        strides = np.array(lookup.strides) // lookup.itemsize
        for d in range(3):
            edge = np.argwhere(np.diff(occupied, axis=d))
            base = lookup[tuple(edge.T)]
            lo = f.ravel()[base]
            hi = f.ravel()[base + strides[d]]
            xyz = np.column_stack([axis[i] for axis, i in zip(self.grid, edge.T)])
            xyz[:, d] += self.step * lo / (lo - hi)
            points.append(xyz)
            s, t = strides[(d + 1) % 3], strides[(d + 2) % 3]
            adjacent = base[:, None] - np.array((0, s, s+t, t))
            adjacent[lo >= 0] = adjacent[lo >= 0, ::-1]
            cells.append(adjacent)
        _, table = np.unique(np.vstack(cells).ravel(), return_inverse=True)
        q = table.reshape(-1, 4)
        p = sums(np.repeat(np.vstack(points), 4, axis=0), table, table.max()+1)
        p /= np.bincount(table)[:, None]
        for _ in range(2):
            p += soften * (average(p, q) - p)
        # The shorter diagonal follows curved ridges more closely.
        shift = np.linalg.norm(p[q[:, 1]]-p[q[:, 3]], axis=1) < np.linalg.norm(p[q[:, 0]]-p[q[:, 2]], axis=1)
        q[shift] = np.roll(q[shift], 1, axis=1)
        tri = faces(q)
        for _ in range(5):
            normal = normals(p, tri)
            a, b, c = p[tri].transpose(1, 0, 2)
            direction = unit(np.cross(b-a, c-a))
            tight = (np.einsum("ij,ikj->ik", direction, normal[tri]) < .07).any(axis=1)
            if not tight.any():
                break
            ids = np.unique(tri[tight])
            p[ids] += .34 * (average(p, q)[ids] - p[ids])
        normal = normals(p, tri)
        if ground:
            p[:, 2] -= p[:, 2].min()
        hollow = np.maximum(0, ((average(p, q)-p) * normal).sum(axis=1) / self.step)
        shade = (1 - .6 * np.clip(hollow, 0, .65)) * tone
        statue.relief(p, tri, normal, shade)


def spline(path, count, round_over):
    """Round over broad relief with a cubic B-spline, interpolate thin lines exactly."""
    p = np.asarray(path, dtype=float)
    u = np.linspace(0, len(p)-1, count)
    ix = np.minimum(u.astype(int), len(p)-2)
    t = (u - ix)[:, None]
    q = np.vstack((2*p[0]-p[1], p, 2*p[-1]-p[-2]))
    a, b, c, d = (q[ix+i] for i in range(4))
    if round_over:
        return (a*(1-t)**3 + b*(4-6*t*t+3*t**3) + c*(1+3*t+3*t*t-3*t**3) + d*t**3) / 6
    return b + t * .5 * ((c-a) + t * (2*a-5*b+4*c-d + t*(3*(b-c)+d-a)))


def cavity(points, triangles, normals, size=.021):
    """Bake broad and close ambient contact on a group of connected surfaces.

    The grid stores sampled surface coverage. Five successively coarser
    levels stand in for widening cones. The floor is deliberately excluded
    so the caller can turn or re-place a casting and retain its relief.
    """
    p = np.asarray(points, dtype="f4")
    n = np.asarray(normals, dtype="f4")
    f = np.asarray(triangles, dtype="i4")
    low, high = p.min(axis=0), p.max(axis=0)
    pitch = max(float(size), float((high-low).max())/248)
    origin = low-2*pitch
    shape = (np.ceil((high-low)/pitch/16).astype(int)+1)*16
    volume = np.zeros(tuple(shape), dtype="f4")
    grid = (p-origin)/pitch
    volume[tuple(grid.astype("i4").T)] = 1
    # Long and narrow polygons need extra samples so a curved plate blocks
    # a cone just as well as a finely tessellated edge.
    for start in range(0, len(f), 32768):
        a, b, c = grid[f[start:start+32768]].transpose(1, 0, 2)
        volume[tuple(((a+b+c)/3).astype("i4").T)] = 1
        for u, v in ((a,b),(b,c),(c,a)):
            volume[tuple(((u+v)*.5).astype("i4").T)] = 1
        length = np.maximum.reduce([np.max(abs(u-v), axis=1) for u,v in ((a,b),(b,c),(c,a))])
        for k in (2, 4, 8, 16, 32):
            take = (length>k) & (length<=(2*k if k<32 else np.inf))
            if not take.any():
                continue
            u, v, w = a[take], b[take], c[take]
            for i in range(k):
                row = (u + (v-u)*((i+.25)/k))[:, None, :]
                offset = ((np.arange(k-i, dtype="f4")+.25)/k)[None, :, None]
                xyz = (row + offset*(w-u)[:, None, :]).astype("i4")
                volume[tuple(xyz.reshape(-1, 3).T)] = 1

    # Use a local frame at each surface point to share five cones between
    # the open normal and the broad perimeter of its hemisphere.
    t = unit(np.cross(n, np.where((abs(n[:,2])<.8)[:,None], Z, Y))).astype("f4")
    b = np.cross(n, t)
    coverage = np.zeros(len(p), dtype="f4")
    for level, weight in enumerate((.29, .32, .27, .20, .13)):
        # A binomial filter gives coverage between voxel centres.
        blur = volume
        for axis in range(3):
            pad = [(0, 0)]*3
            pad[axis] = (1, 1)
            buf = np.moveaxis(np.pad(blur, pad), axis, 0)
            blur = np.moveaxis((buf[:-2]+2*buf[1:-1]+buf[2:])*.25, 0, axis)
        field = np.pad(blur, 4)
        shade = np.zeros(len(p), dtype="f4")
        for offset in (1.97*n, 1.57*n+1.72*t, 1.57*n-1.72*t, 1.57*n+1.72*b, 1.57*n-1.72*b):
            pos = grid + offset + 3.5
            lo = pos.astype("i4")
            delta = pos-lo
            x, y, z = lo.T
            a, b0, c = delta.T
            left = (1-b0)*((1-c)*field[x,y,z]+c*field[x,y,z+1])
            left += b0*((1-c)*field[x,y+1,z]+c*field[x,y+1,z+1])
            right = (1-b0)*((1-c)*field[x+1,y,z]+c*field[x+1,y,z+1])
            right += b0*((1-c)*field[x+1,y+1,z]+c*field[x+1,y+1,z+1])
            shade += (1-a)*left + a*right
        coverage += weight * np.clip((shade-.505)*.59, 0, 1)
        if level < 4:
            x, y, z = np.array(volume.shape)//2
            volume = volume.reshape(x,2,y,2,z,2).max(axis=(1,3,5))
            grid *= .5

    # Signed normal bend brings out the middle of a fluted lock and the
    # groove between feather ranks. Smooth once over each one-ring.
    i, j = f.ravel(), np.roll(f, 1, axis=1).ravel()
    chord = p[j]-p[i]
    q = (n[i]*chord).sum(axis=1)/np.maximum(np.linalg.norm(chord, axis=1), 1.e-9)
    count = np.maximum(1, np.bincount(i, minlength=len(p)))
    bend = np.bincount(i, q, minlength=len(p))/count
    visibility = np.exp(-1.32*coverage - 1.78*np.clip(bend, 0, .34))
    blend = np.bincount(i, visibility[j], minlength=len(p))/count
    return np.clip(.71*visibility+.29*blend, .13, 1.)


def quill_map():
    """Chased diagonals in a bronze vane. Local U crosses the central shaft."""
    from glazes import lattice, noise, rgb, textured
    u, v = lattice(384)
    x = abs(2*u-1)
    small = noise(u, v, 15, 609)
    grain = noise(u, v, 88, 1019)
    central = np.exp(-1220*x*x)
    incision = np.exp(-1270*(x-.058)**2)
    shaft = np.exp(-750*(x-.105)**2)
    phase = 2*np.pi*(24*v-4.06*x-1.4*x*x+.14*small)
    cut = (.5+.5*np.cos(phase))**4 * np.clip(3.4*x, 0, 1)
    ridge = (.5+.5*np.cos(phase+.88))**3
    worn = np.clip((x-.74)*2.4, 0, .63)
    lustre = 1+.119*central-.194*incision+.11*shaft-.179*cut+.075*ridge+.14*worn
    bronze = rgb("#AD7743") * (lustre+.033*small+.023*grain)[..., None]
    height = .703*central-.174*incision+.193*shaft-.227*cut+.196*ridge+.028*small+.017*grain
    gloss = .333+.049*small-.05*central+.112*cut-.087*worn
    return textured(bronze, gloss, .848-.16*incision, height, 1-.42*incision-.24*cut)


class Statue(Atelier):
    def __init__(self, detail, role):
        super().__init__()
        if detail not in ("master", "runtime", "mid"):
            raise ValueError("Choose master, mid or runtime")
        self.master = detail == "master"
        self.mid = detail == "mid"
        self.role = role
        self.sections = []
        self.quills = set()

    def carve(self, *operations):
        for operation in operations:
            start = len(self.parts[self.role])
            operation(self)
            self.sections.extend((operation.__name__, i) for i in range(len(self.parts[self.role])-start))
        return self

    def detail(self, low, medium, high):
        return high if self.master else medium if self.mid else low

    def relief(self, p, f, n, shade, uv=None):
        x, y, z = p.T
        light = np.broadcast_to(np.asarray(shade, dtype=float), len(x))
        ripple = np.sin(x*9 + 4*z + .8*np.sin(5*y)) + .6*np.sin(15*y + 8*z)
        if self.role == "carrara":
            # Long grey inclusions pass through the whole block, across the carved locks.
            vein = np.sin(2*x + 1.7*y + 4.7*z + .17*ripple + .4*np.sin(7*z + 2*y))
            tone = 1 - .08*np.exp(-90*vein**2) - .02*ripple
            colour = (tone * light)[:, None] * (1., .99, .985)
        else:
            # Thin, warmer polished ridges and a little verdigris in the protected recesses.
            patina = np.clip(.04 + .08*ripple + .65 * (1-light) + .06*np.sin(7*x+2*z), 0, .55)
            colour = light[:, None] * ((1-patina[:, None]) * (1., .83, .68) + patina[:, None]*(.12, .63, .97))
        # Oblique mineral strata stay continuous over a seam between carvings.
        if uv is None:
            uv = np.column_stack((.91*x + .347*y + .219*z, .05*x - .625*y + .788*z)) / 1.72
        else:
            self.quills.add(len(self.parts[self.role]))
        self.surface(self.role, p, f, n, uv, tone=np.clip(colour, .015, 1))

    def boss(self, center, radii, turn=(0, 0, 0), *, tone=1., rings=5, sides=10):
        """A little raised oval accent such as a lid, an iris or a rounded claw."""
        n = self.detail(rings, round(1.45*rings), 2*rings)
        m = self.detail(sides, round(1.45*sides), 2*sides)
        polar = np.linspace(-np.pi/2, np.pi/2, n+2)[1:-1, None]
        angle = np.arange(m)[None] * (2*np.pi/m)
        xyz = np.stack((np.cos(polar)*np.cos(angle), np.cos(polar)*np.sin(angle),
                        np.broadcast_to(np.sin(polar), (n, m))), axis=-1)
        sphere = np.vstack((-Z, xyz.reshape(-1, 3), Z))
        matrix = axes(turn)
        self.relief(center + (sphere * radii) @ matrix.T, rings_closed(n, m),
                    unit(sphere / radii) @ matrix.T, tone)

    def stroke(self, path, out=-Y, *, style="plain", rings=6, sides=8, tone=1., rest=False):
        """A tapered carving. Each knot gives its centre, half-width and relief."""
        n = self.detail(rings, round(1.45*rings), 2*rings)
        m = self.detail(sides, round(1.45*sides), 2*sides)
        if style == "quill":
            # Both halves of a feather share one chased pattern.
            m = 4*round(m/4)
        track = spline(path, n+2, style in ("lock", "feather", "crest", "quill"))
        center = track[:, :3]
        steps = np.diff(center, axis=0)
        length = np.linalg.norm(steps, axis=1)
        along = unit(steps)
        tangent = np.vstack((along[0], unit(along[:-1]+along[1:]), along[-1]))
        # Parallel transport from the broadest section, so the engraved grooves
        # flow over a turning lock without a discontinuity at the vertical.
        side = np.empty_like(tangent)
        projections = np.cross(out, tangent)
        mid = np.argmax(np.linalg.norm(projections, axis=1) * track[:, 3])
        side[mid] = unit(projections[mid])
        for step in (-1, 1):
            for i in range(mid + step, -1 if step < 0 else n+2, step):
                prev = i-step
                bisector = unit(tangent[i]+tangent[prev])
                side[i] = side[prev] - 2 * (side[prev] @ bisector) * bisector
        rise = np.cross(tangent, side)
        # Keep the inside of a tight scroll ordered along the path.
        turn = .5*np.linalg.norm(np.diff(along, axis=0), axis=1)
        radius = np.minimum(length[1:], length[:-1]) / np.maximum(2*turn, 1e-7)
        widths = np.maximum(track[:, 3:], .0006)
        widths[1:-1] *= np.minimum(1., radius * .82 / widths[1:-1].max(axis=1))[:, None]
        if style in ("lock", "crest"):
            # A constrained shoulder tapers into the neighbouring rings.
            for step in (-1, 1):
                for i in range(n-1, 0, -1) if step < 0 else range(2, n+1):
                    widths[i] = np.minimum(widths[i], widths[i-step] + .68*length[min(i, i-step)])
        t = np.linspace(0, 1, n+2)[1:-1, None]
        angle = np.arange(m)[None, :] * (2*np.pi/m)
        if style == "crest":
            angle += .46*np.cos(angle)
        u, v = np.cos(angle), np.sin(angle)
        fade = .78 + .22*np.sin(np.pi*t)**.65
        if style == "lock":
            centre = .21*np.sin(5*t+.77*center[0, 1])
            notch = np.exp(-16*(u-centre)**2)
            v = v*(1.047-.315*notch)
            fade = fade * (.996 - .31*notch)
        elif style == "crest":
            # Two deep flutes with an off-centre arris and a finer rebate.
            # The rills converge on the chisel tip, turning across the lock.
            phase = .9*center[0, 2] + 2.6*center[2, 1] + .7*center[-1, 0]
            twist = .153*np.sin(5.4*t+phase) - .149*(t-.42)
            winding = .94 + .06*np.cos(6.3*t+phase)
            g = (u-twist)/winding
            a = np.exp(-68*(g-.229)**2)
            b = np.exp(-51*(g+.487)**2)
            c = np.exp(-81*(g-.758)**2)
            flute = (.917*a+(.68+.227*np.cos(4*t+phase))*b+.572*c)*np.maximum(v, 0.)
            flute *= np.minimum(1., 8.8*t*(1-t))
            v = v*(1.05-.45*flute) + .053*u
            fade = fade * (.998-.41*flute)
        elif style == "quill":
            shaft = np.maximum(0, 1-5.*abs(u))
            lip = np.maximum(0, 1-7.*abs(abs(u)-.79))
            v = v*(.778+.487*shaft+.081*lip)+.18*u*u+.093*u
            fade = fade * (.847+.149*shaft+.061*np.maximum(0, abs(u)-.4))
        elif style == "feather":
            keel = np.maximum(0, 1-3.4*abs(u))
            v = v*(.76+.72*keel) + .19*u*u
            fade = fade * (.87+.13*keel)
        xyz = (center[1:-1, None, :] +
               side[1:-1, None, :] * (u*widths[1:-1, 0:1])[..., None] +
               rise[1:-1, None, :] * (v*widths[1:-1, 1:2])[..., None])
        p = np.vstack((center[0], xyz.reshape(-1, 3), center[-1]))
        if rest:
            p[:, 2] -= p[:, 2].min()
        tri = rings_closed(n, m)
        shade = tone * np.r_[.74, np.broadcast_to(fade, (n, m)).ravel(), .9]
        normal = normals(p, tri)
        normal[0], normal[-1] = -along[0], along[-1]
        chart = None
        if style == "quill":
            uu = .5+.485*np.broadcast_to(u, (n, m))
            vv = np.broadcast_to(t, (n, m))
            chart = np.vstack(((.5, 0), np.column_stack((uu.ravel(), vv.ravel())), (.5, 1)))
        self.relief(p, tri, normal, shade, chart)

    def finish_casting(self, name):
        from greenware import Asset, mesh

        from glazes import glaze
        statue = Asset(name)
        statue.material(self.role, **glaze("statuary_marble" if self.role == "carrara" else "statuary_bronze"))
        if self.quills:
            statue.material("chased_bronze", **quill_map())
        p, f, n, _, _ = self.combine(self.parts[self.role])
        ambient = cavity(p, f, n)
        ambient *= 1-.59*np.exp(-np.maximum(p[:, 2], 0)/.024)
        start = 0
        # A separate closed part for each casting, checked individually before
        # the drawing pass merges them into one material slot.
        for index, ((group, ordinal), arrays) in enumerate(zip(self.sections, self.parts[self.role], strict=True)):
            p, f, n, uv, colour, _piece = arrays
            visible = ambient[start:start+len(p), None]
            colour = colour * (.29+.71*visible)
            start += len(p)
            statue.part(mesh(p, f, normals=n, uv0=uv, colors=colour),
                        material="chased_bronze" if index in self.quills else self.role, group=group,
                        key=f"{name}_{group}_{ordinal:03d}")
        return statue


def rings_closed(n, m):
    a = np.arange(1, n*m+1).reshape(n, m)
    b = np.roll(a, -1, axis=1)
    q = np.stack((a[:-1], b[:-1], b[1:], a[1:]), axis=-1).reshape(-1, 4)
    caps = np.vstack((np.column_stack((b[0], a[0], np.zeros(m, int))),
                      np.column_stack((a[-1], b[-1], np.full(m, n*m+1)))))
    return np.vstack((faces(q), caps))
