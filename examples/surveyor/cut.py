"""Small section and skinning helpers. Measurements in the design tables are mm."""
import numpy as np
from greenware import geom, mesh

from balance import curve


def tint(hex_code):
    return np.array(geom.srgb_hex(hex_code)[:3])


def belt(z, lower, upper, low, high):
    share = curve((z-low)/(high-low))
    return {lower: 1-share, upper: share}


def section(table, z):
    """Smooth profile without overshooting a cuff or a narrow waist."""
    height, *channels = np.asarray(table, dtype=float).T
    i = np.clip(np.searchsorted(height, z)-1, 0, len(height)-2)
    length = height[i+1]-height[i]
    t = np.clip((z-height[i])/length, 0., 1.)

    def sample(a):
        delta = np.diff(a)/np.diff(height)
        left, right = delta[:-1], delta[1:]
        slope = np.zeros_like(a)
        slope[0], slope[-1] = delta[0], delta[-1]
        np.divide(2*left*right, left+right, where=left*right > 0, out=slope[1:-1])
        return (a[i]+curve(t)*(a[i+1]-a[i])
                +length*t*(1-t)*((1-t)*slope[i]-t*slope[i+1]))
    return tuple(sample(a) for a in channels)


def rows(table, n=28, power=1.):
    """Stations [height, centre x/y, radii x/y], low to high. First column faces forwards."""
    z, x, y, width, depth = np.array(table, dtype=float).T[:, :, None]
    angle = np.arange(n)*(2*np.pi/n)

    def shape(a):
        return np.sign(a)*np.abs(a)**power
    return np.stack(np.broadcast_arrays(x+width*shape(np.sin(angle)),
                                        y-depth*shape(np.cos(angle)), z), axis=2)


def panels(m, n):
    a = np.arange((m-1)*n)
    b = n*(a//n)+(a+1)%n
    return np.vstack([np.c_[a, b, a+n], np.c_[b, b+n, a+n]])


def close(surface, ends=(True, True)):
    m, n, _ = surface.shape
    p = surface.reshape(-1, 3)
    f = panels(m, n)
    for row, take in zip((0, m-1), ends):
        if take:
            i = np.arange(n)+row*n
            if row == 0:
                i = i[::-1]
            f = np.vstack([f, np.c_[i, np.roll(i, -1), np.full(n, len(p))]])
            p = np.vstack([p, surface[row].mean(axis=0)])
    return p, f


class Pattern:
    def __init__(self, asset, root, scale):
        self.a, self.root, self.scale = asset, root, scale
        self.count = {}

    def sew(self, name, group, fabric, colour, skin, points, faces, *, reverse=False, crease=None):
        # A callable evaluates the same weight field for body, overlayer and trim.
        # A bone name alone fixes an accessory to that joint.
        local = points*self.scale
        weights = skin(points) if callable(skin) else {skin: np.ones(len(points))}
        colours = colour(points) if callable(colour) else np.broadcast_to(tint(colour), points.shape)
        shape = mesh(local, faces[:, ::-1] if reverse else faces, weights=weights, weight_bits=16,
                     colors=colours, crease_deg=crease)
        return self.a.part(shape, key=name, group=group, material=fabric, on=self.root)

    def piece(self, group, fabric, colour, skin, surface, **options):
        number = self.count.get(group, 0)+1
        self.count[group] = number
        return self.sew(f"{group}_{number}", group, fabric, colour, skin, *close(surface), **options)

    def cord(self, group, fabric, colour, skin, line, radii, n=8):
        path = np.asarray(line, dtype=float)
        _, u, v = geom.parallel_frames(path)
        a = np.arange(n)[:, None]*(2*np.pi/n)
        offsets = np.cos(a)*u[:, None]+np.sin(a)*v[:, None]
        surface = path[:, None]+np.asarray(radii).reshape(-1, 1, 1)*offsets
        return self.piece(group, fabric, colour, skin, surface)

    def oval(self, group, fabric, colour, skin, centre, extent, n=16):
        x, y, z = centre
        w, t, h = extent
        a = np.linspace(-1.48, 1.48, 10)
        profile = [[z+h*np.sin(q), x, y, w*np.cos(q), t*np.cos(q)] for q in a]
        return self.piece(group, fabric, colour, skin, rows(profile, n))
