"""A tide clock for the north dais. All dimensions are metres.

Six rings share a centre but have distinct radii. The two inner guides hang
from opposing pivot pairs. Each of the two largest rings carries twelve
hour divisions in dark enamel, read from either side.
"""
from math import cos, sin, radians

import numpy as np

from atelier import Atelier, TAU, X, Y, Z, unit
from dial import chapter, turned

PARAMS = {}

# A pale face on one facet and a warm face on the other read even in diffuse light.
SUN = (1., .91, .59)
SHADOW = (.63, .46, .32)


def radial(r, a):
    return r * (cos(a) * X + sin(a) * Y)


def bezelled_drum(j, r, half, band, role="gilt", cut=.012, divisions=112, at=(0, 0, 0)):
    """Revolve a closed chamfered section about the local polar axis."""
    o, i = r + band / 2, r - band / 2
    d = min(cut, half * .55, band * .25)
    j.lathe(role, [(i+d, -half), (o-d, -half), (o, d-half), (o, half-d),
                   (o-d, half), (i+d, half), (i, half-d), (i, d-half), (i+d, -half)],
            sides=divisions, caps=False, at=at)


def pearl(j, pos, r, role="gold", n=14):
    """Share normals but split the meridian and fan out the pole UVs."""
    u = np.arange(n+1, dtype=float)/n
    a = u*TAU
    a[-1] = 0.
    t = np.linspace(0., 1., n//2+2)[1:-1]
    z = (t-.5)*(TAU/2)
    v = np.stack(np.broadcast_arrays(np.cos(a)*np.cos(z[:, None]),
                                     np.sin(a)*np.cos(z[:, None]), np.sin(z[:, None])), -1)
    pole = np.tile(Z, (n, 1))
    p = np.vstack((-pole, v.reshape(-1, 3), pole))
    fan = np.column_stack(((u[:-1]+u[1:])*.5, np.zeros(n)))
    chart = np.stack(np.meshgrid(u, t), -1).reshape(-1, 2)
    uv = np.vstack((fan, chart, fan+(0., 1.)))
    i = n + np.arange(len(a)*len(t)).reshape(-1, n+1)[:, :-1]
    k = i + 1
    f = np.concatenate((np.column_stack((i[0], np.arange(n), k[0])),
                        np.stack((i[:-1], k[:-1], k[1:]), -1).reshape(-1, 3),
                        np.stack((i[:-1], k[1:], i[1:]), -1).reshape(-1, 3),
                        np.column_stack((i[-1], k[-1], len(p)-n+np.arange(n)))))
    j = j.local()
    prefix = role + "_pearl"
    j.sequence[prefix] += 1
    j.piece = f"{prefix}_{j.sequence[prefix]:03d}"
    j.surface(role, pos + p*r, f, p, uv)


def compass(j, radius, n, role="gold"):
    """A pair of chased facets on each ray, repeated on the reverse."""
    for i in range(n):
        a = i * TAU / n
        v, u = radial(1, a), radial(1, a + TAU/4)
        tip = radius * v * (1.0 if i % 4 == 0 else (.62 if i % 2 else .80))
        centre = radius * v * .34
        width = radius * (1.15 if i % 2 else 1.42) / n
        left, right = centre + width*u, centre - width*u
        start = radius * v * .18
        for sign in (1, -1):
            top = centre + (sign * .085 * radius) * Z
            a, b = (left, right) if sign == 1 else (right, left)
            j.flat(role, [(start, b, top), (top, b, tip)], SUN)
            j.flat(role, [(start, top, a), (top, tip, a)], SHADOW)


def sun_flare(k, long):
    """Twin ridges crimped into a tapering flame with a hand-rolled edge."""
    # x is outwards from the hub. Each crease runs along a row.
    if long:
        x = (.496, .718, 1.09, 1.355, 1.538)
        w = (.058, .080, .047, .021, .002)
        y = (.0, .006, .019, .012, .0)
    else:
        x = (.502, .706, .79, .88, 1.02, 1.104, 1.192)
        w = (.055, .065, .073, .067, .043, .027, .002)
        y = (.0, -.007, .021, .026, -.022, -.039, -.007)
    tip = np.array(x)[:, None]*X + np.array(y)[:, None]*Y
    a = np.array(w)[:, None]
    left, right = tip+a*Y, tip-a*Y
    ridge = (.93*a+.004)*Z
    for sign in (-1, 1):
        p, q = (left, right) if sign==1 else (right, left)
        k.grid("turned", [tip+sign*ridge, p], tone=SUN)
        k.grid("gold", [q, tip+sign*ridge], tone=(.95, .789, .58))
    k.flat("gilt", [[left[-1], tip[-1]+ridge[-1], right[-1], tip[-1]-ridge[-1]]])


def solar(j):
    """Flame and lance rays around two joined, mirror-polished bosses."""
    k = j.local(axes=(X, Z, -Y))
    for i in range(32):
        turn = k.local(yaw=360*(i+.5)/32)
        sun_flare(turn, i % 2 == 0)
        pearl(turn, X*.555+Z*.054, .034, "gold", 8)
        pearl(turn, X*.555-Z*.054, .034, "gold", 8)
        if i%2==0:
            pearl(turn, X*1.36, .037, "aurum", 8)
    bezelled_drum(k, .54, .059, .151, "turned", divisions=72)
    bezelled_drum(k, .614, .025, .041, "gold", divisions=72)
    pearl(j, 0*Z, .497, "aurum", 42)
    for sign in (-1, 1):
        face = k.local(axes=(X, sign*Y, sign*Z))
        bezelled_drum(face, .501, .034, .059, "lapis", .011, 72, .052*Z)
        bezelled_drum(face, .47, .031, .048, "gold", .010, 72, .101*Z)
        bezelled_drum(face, .45, .021, .037, "turned", .006, 72, .188*Z)
        h = j.local(axes=(X, sign*Y, sign*Z))
        h.lathe("bronze", [(.055, .49), (.039, .73), (.027, 1.55), (.023, 3.86)], 14)
        h.lathe("turned", [(.086, .52), (.074, .66), (.103, .70), (.032, .90)], 20)
        pearl(h, Z*1.69, .101, "lapis", 16)
        pearl(h, Z*2.10, .047, "gold", 10)
        pearl(h, Z*2.80, .084, "gold", 12)
        h.lathe("gold", [(.061, 1.726), (.076, 1.742), (.067, 1.763), (.03, 1.788)], 16)


def enamel_band(j, r, width, depth, count):
    """Keep Roman letters upright for a reader on either side of the ring."""
    for sign in (-1, 1):
        a = np.linspace(0, TAU, count+1)
        ray = np.column_stack((np.cos(a), np.sin(a), a*0.))
        path = (r+sign*(depth/2+.003))*ray
        uv = np.stack(np.meshgrid(sign*a/TAU, [1., 0.]), axis=-1)
        side = Z*(width*.47)
        j.grid("chapter", [path-side, path+side], np.stack([ray]*2),
               uv=uv, reverse=sign==-1)


def pivot(clock, direction, start, end, r=.084):
    """Shouldered axles pin a pair of rings through their shared diameter."""
    for side in (-1,1):
        axis = side*unit(direction)
        u = unit(np.cross(Z if abs(axis[2])<.98 else Y, axis))
        at = clock.local(axes=(u, np.cross(axis,u), axis))
        at.lathe("bronze", [(.59*r, start-.008), (.67*r, end+.006)], 12)
        for length in (start, end):
            at.lathe("turned", [(.45*r, length-r), (.90*r, length-r*.72),
                                (r, length-r*.42), (r, length+r*.43),
                                (.93*r, length+r*.62), (.62*r, length+r*.73)], 16)
        pearl(at, Z*(end+.73*r), .49*r, "lapis", 12)
        pearl(at, Z*(start-.93*r), .45*r, "gold", 10)


def ribbon(j, r, width, depth, marks=0, enamel=False):
    bezelled_drum(j, r, width/2, depth, "bronze" if enamel else "gilt", divisions=144)
    for side in (-1, 1):
        o = Z * side * (.5*width - .012)
        bezelled_drum(j, r, .018, depth + .032, "gold", .007, 144, o)
    if enamel:
        enamel_band(j, r, width, depth, 144)
    for i in range(marks):
        q = j.local(yaw=360*i/marks)
        if enamel and i % 12 == 0:
            t = q.local((r, 0., 0.), axes=(Y, Z, X))
            t.lathe("gilt", [(.145, -.096), (.17, -.068), (.151, -.014),
                             (.151, .014), (.17, .068), (.145, .096)], 20)
            for s in (1, -1):
                face = t.local(axes=(X, s*Y, s*Z))
                face.lathe("lapis", [(.152, .092), (.143, .105)], 16)
                compass(face.local((0, 0, .106), yaw=i*1.25), .137, 8)
                pearl(face, .109*Z, .042, "gold", 8)
        elif enamel:
            continue
        else:
            tall = (i % 3 == 0)
            q.box("gold", (r, 0, 0), (depth+.026, .036 if tall else .017,
                                        width*(.66 if tall else .33)))


def foot(j):
    j.lathe("bronze", [(1.05, 0), (1.09, .055), (1.03, .10), (.93, .119),
                       (.86, .21), (.55, .275), (.52, .305), (.31, .331)], 64)
    j.lathe("gilt", [(1.056, .046), (1.095, .063), (1.087, .08), (1.01, .109)], 64)
    j.lathe("lapis", [(.942, .109), (.895, .19)], 64)
    j.lathe("gold", [(.90, .18), (.912, .201), (.81, .224)], 64)
    for i in range(8):
        p = j.local(yaw=i*45)
        p.lathe("gilt", [(.10, .067), (.14, .115), (.061, .17), (.026, .245)],
                sides=10, at=(.955, 0, 0))
        path = np.array([[.22, 0, .28], [.44, 0, .287], [.70, 0, .30],
                         [.895, 0, .348], [1.12, 0, .45]])
        p.pipe("gilt", path, [.084, .085, .061, .05, .008], sides=8, up=Y, caps=True)


def mounting(j):
    """The crowned meridian and two locking pivots."""
    for sign in (-1, 1):
        s = j.local(axes=(X, sign*Y, sign*Z))
        s.lathe("bronze", [(.075, 3.50), (.122, 3.61), (.172, 3.74), (.29, 3.831),
                           (.295, 3.91), (.25, 3.98), (.13, 4.015)], 36)
        s.lathe("gold", [(.14, 3.62), (.17, 3.658), (.139, 3.69)], 32)
        s.lathe("gilt", [(.26, 3.956), (.305, 3.971), (.283, 3.992), (.142, 4.01)], 36)
    pearl(j, Z*4.045, .077, "gold")
    for i in range(12):
        f = j.local(yaw=360*i/12)
        f.gem("gold", (0, -.238, 3.949), .048, .069, .065, 6)


def instrument():
    shop = Atelier()
    foot(shop)
    clock = shop.local((0, 0, 4.145))
    solar(clock)
    mounting(clock)
    # The outer ring is the ecliptic. Its zero mark rides over the eastern rim.
    a, b = radians(23.44), radians(30)
    east = X*cos(a) + Z*sin(a)
    axis = -X*sin(a) + Z*cos(a)
    north = Y*cos(b) + axis*sin(b)
    ribbon(clock.local(axes=(east, north, np.cross(east, north))), 4.014, .452, .117, 144, True)
    ecliptic = np.cross(east, north)
    for i, angle in enumerate((41, -20, 102)):
        u = radial(1, radians(angle))
        ring = clock.local(axes=(u, Z, np.cross(u, Z)))
        if i == 0:
            ribbon(ring, 3.837, .335, .095, 144, True)
            pivot(clock, np.cross(ecliptic, np.cross(u, Z)), 3.837, 4.014, .112)
        else:
            ribbon(ring, 3.839-i*.155, .129, .070, 64 if i==1 else 0)
    prev = np.cross(u, Z)
    prev_r = 3.529
    # Slim circular guides, tilted independently of the chapter ring.
    for i, angle in enumerate((-30, 59)):
        a = radians(angle)
        normal = unit(.17*X - sin(a)*Y + cos(a)*Z)
        u = unit(np.cross(Y, normal))
        rim = clock.local(axes=(u, np.cross(normal, u), normal))
        bezelled_drum(rim, 3.235-.24*i, .032, .056, "gold")
        pivot(clock, np.cross(prev, normal), 3.235-.24*i, prev_r)
        prev, prev_r = normal, 3.235-.24*i
        for deg in (55 + 76*i, 221 + 33*i):
            moon = rim.local(yaw=deg)
            pearl(moon, X*(3.235-.24*i), (.143 if deg < 170 else .10), "gold", 16)
    shop.contact(strength=.52, pitch=.034)
    return shop


def build(p):
    return instrument().finish("armillary", materials={
        "chapter": chapter(),
        "turned": turned(),
        "aurum": dict(base_color="#FFD784", roughness=.187, metallic=.972,
                      glow="#FFA33E", glow_strength=.11),
    })
