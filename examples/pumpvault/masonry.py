"""Catenary roof sections, limestone piers, wet flags and service galleries."""
from math import pi, sin

import numpy as np

from survey import RADIUS, SIDES, SPRING, STAGE
from workshop import Works, X, Y, Z, unit


def catenary(x, radius=RADIUS, rise=RADIUS, spring=SPRING):
    """Locate an inverted chain by span and rise. Return its outward unit normal too."""
    low, high = .15*radius, 12*radius
    for _ in range(28):
        a = .5*(low+high)
        if a*(np.cosh(radius/a)-1) > rise:
            low = a
        else:
            high = a
    x = np.asarray(x)
    z = spring+rise-a*(np.cosh(x/a)-1)
    points = np.column_stack((x, x*0, z))
    return points, unit(np.column_stack((np.sinh(x/a), x*0, 1+x*0)))


def curve(s, role, x, width, inner, outer, tone=1., *, section=()):
    p, n = catenary(x, *section)
    s.arc(role, p+inner*n, p+outer*n, width, tone, n)


def pier(s):
    """The wet foot and dressed blocks rise to a stepped bearing at the spring."""
    s.box("basalt", (0, 0, -1.137), (1.366, 1.332, 2.074), .54, clip=.085, edge=.041)
    s.box("ashlar", (0, 0, .023), (1.314, 1.284, .418), .711, clip=.044, edge=.029)
    s.box("basalt", (0, 0, .278), (1.271, 1.246, .097), .761, clip=.042, edge=.013)
    s.box("ashlar", (0, 0, .427), (1.196, 1.182, .226), .817, clip=.064, edge=.018)
    s.box("brick", (0, 0, 1.976), (1.054, 1.129, 2.922), .842, clip=.081)
    for j in range(6):
        s.box("ashlar", (-.493, 0, .76+.452*j), (.176, 1.077, .441),
              .81+.055*sin(17*j), clip=.031, edge=.013)
    # A cast downpipe on either arris drains the undercroft to the race.
    for d in SIDES:
        pipe = s.local((-.431, .564*d, .026))
        pipe.lathe("iron", [(.047, 0), (.047, 3.407)], sides=12)
        for z in (.341, 1.432, 2.512, 3.205):
            pipe.lathe("copper", [(.052, z-.026), (.068, z-.018), (.068, z+.017),
                                 (.051, z+.024)], sides=10)
    for z, w, d, h, mat, edge in (
        (3.298, 1.185, 1.212, .124, "basalt", .012),
        (3.414, 1.266, 1.266, .131, "ashlar", .013),
        (3.558, 1.333, 1.312, .184, "ashlar", .027),
        (3.708, 1.427, 1.354, .129, "basalt", .013),
        (3.861, 1.53, 1.389, .226, "chalk", .034),
        (4.03, 1.325, 1.274, .161, "ashlar", .022),
    ):
        s.box(mat, (0, 0, z), (w, d, h), clip=.046, edge=edge)


def rib():
    s = Works()
    for d in SIDES:
        pier(s.local((4.515*d, 0, 0), axes=(d*X, Y, Z)))
    x = np.linspace(-RADIUS, RADIUS, 53)
    curve(s, "basalt", x, .812, -.289, .479, .678)
    # Individual voussoirs sit proud of the mortar. The centre block is
    # longer and deeper, tying the cast-iron flitch plates to the arch.
    cuts = RADIUS*np.sin(np.linspace(-1.081, 1.081, 26))/np.sin(1.081)
    for i, (u, v) in enumerate(zip(cuts, cuts[1:])):
        edge = np.linspace(u+.006, v-.006, 4)
        curve(s, "chalk" if i==12 else "ashlar", edge,
              1.08 if i==12 else .884+.028*sin(4*i),
              -.573 if i==12 else -.42, .099, .863+.084*sin(i*5.619))
    for d in SIDES:
        face = s.local((0, d*.368, 0))
        curve(face, "iron", x, .113, -.497, -.394)
        curve(face, "copper", x*.991, .059, -.512, -.477, .844)
        for point, normal in zip(*catenary((cuts[1:]+cuts[:-1])/2)):
            if abs(point[0]) < .19:
                continue
            face.spindle(point-.487*normal, -normal, Y).lathe(
                "steel", [(.048, 0), (.048, .029), (.039, .039)], 6, faceted=True)
    return s


def barrel(s, radius, rise, spring, low, high, a=-2.998, b=2.998):
    size = round((high-low)*9)+1
    p, n = catenary(np.linspace(low, high, size), radius, rise, spring)
    center = .5*(a+b)*Y
    # Cut vertically to leave straight-edged reveals at each rooflight.
    s.arc("brick", p+center, p+center+.427*Z, b-a, .865, n)


def clerestory(s):
    # The vertical opening admits daylight through a true open grill.
    for d in SIDES:
        s.box("ashlar", (d*1.52, 0, 8.257), (.222, 3.548, .928), .742, edge=.012)
        s.box("ashlar", (0, d*1.68, 8.43), (2.818, .238, .601), .763, edge=.012)
        s.box("iron", (d*1.466, 0, 8.614), (.143, 3.416, .174), edge=.009)
        s.box("iron", (0, d*1.607, 8.632), (2.873, .142, .185), edge=.011)
        s.box("steel", (0, d*.619, 8.572), (2.879, .092, .114), .776, edge=.008)
        s.box("iron", (d*1.497, 0, 7.828), (.232, 3.544, .136), .818, edge=.018)
        curve(s.local((0, d*1.65, 0)), "iron", np.linspace(-1.556, 1.556, 19),
              .217, -.212, .071, .823)
    for x in np.linspace(-1.284, 1.284, 11):
        s.box("steel", (x, 0, 8.644), (.047, 3.248, .081), .787, edge=.006)


def roof(opening):
    s = Works()
    if opening:
        barrel(s, RADIUS, RADIUS, SPRING, -RADIUS, -1.41)
        barrel(s, RADIUS, RADIUS, SPRING, 1.41, RADIUS)
        for a, b in ((-2.998, -1.56), (1.56, 2.998)):
            barrel(s, RADIUS, RADIUS, SPRING, -1.41, 1.41, a, b)
        clerestory(s)
    else:
        barrel(s, RADIUS, RADIUS, SPRING, -RADIUS, RADIUS)
    for d in SIDES:
        face = s.local(axes=(X*d, Y, Z))
        face.box("ashlar", (4.227, 0, 4.017), (.556, 5.982, .231), .779, edge=.025)
        face.box("basalt", (4.291, 0, 4.178), (.448, 5.981, .118), .864, edge=.013)
        # Paired hot and cold mains run to the bulkheads. The cast sockets
        # pass under the ribs, supported by rods at the first and last joint.
        for x, z, radius, finish in ((3.459, 4.462, .116, "copper"), (3.703, 4.31, .079, "iron")):
            pipe = face.spindle((x, 0, z), Y)
            pipe.lathe(finish, [(radius, -2.999), (radius, 2.999)], 16)
            for y in (-1.967, 1.967):
                pipe.lathe("iron", [(radius*1.07, y-.084), (radius*1.293, y-.053),
                                    (radius*1.293, y+.053), (radius*1.07, y+.084)], 16)
                pipe.lathe("brass", [(radius*1.326, y-.018), (radius*1.326, y+.018)], 16)
        for y in (-1.967, 1.967):
            face.beam("iron", (3.298, y, 4.306), (3.886, y, 4.117), .038, .068)
            face.box("steel", (3.341, y, 5.131), (.03, .047, 1.721))
            face.box("iron", (3.864, y, 4.59), (.042, .063, .995))
    return s


def crown():
    return roof(True)


def vault():
    return roof(False)


def pavement(s, x0, x1, lanes, count=7, z=0):
    """Broken ashlar bond over a continuous dark mortar bed."""
    rng = np.random.default_rng(7321)
    w = (x1-x0)/lanes
    s.box("pitch", ((x0+x1)/2, 0, z-.151), (x1-x0, 5.993, .219))
    for i in range(lanes):
        x = x0+(i+.5)*w
        cuts = [-3]+[-3+(j+.5*(i%2))*6/count for j in range(1-i%2, count)]+[3]
        for a, b in zip(cuts, cuts[1:]):
            tone = .628+.37*rng.random()
            s.box("basalt", (x, (a+b)/2, z-.065),
                  (w-.009, b-a-.009, .13), tone, edge=.008, clip=.009)


def causeway():
    s = Works()
    s.box("brick", (0, 0, -1.39), (7.901, 5.995, 2.391), .619)
    pavement(s, -2.802, 2.802, 7)
    for d in SIDES:
        run = s.local(axes=(d*X, Y, Z))
        pavement(run, 3.175, 3.968, 1, 6)
        run.box("ashlar", (3.894, 0, -.436), (.219, 5.986, .662), .573, edge=.017)
        run.box("basalt", (3.868, 0, -.851), (.238, 5.986, .207), .479, edge=.022)
        # A black channel lies below the drain grid. The upper rail is flush
        # with the walking surface and catches a thin line of reflected light.
        run.box("pitch", (2.987, 0, -.177), (.399, 5.986, .102))
        for x in (2.835, 3.147):
            run.box("iron", (x, 0, -.062), (.06, 5.996, .122), edge=.005)
            run.box("copper", (x, 0, -.002), (.013, 5.991, .007), .711)
        run.box("iron", (2.991, 0, -.062), (.026, 5.993, .049))
        for j in range(54):
            y = -3+(j+.5)/9
            run.box("iron", (2.99, y, -.031), (.283, .042, .057), .852+.124*sin(5*j))
        for j in (-2, -1, 0, 1, 2):
            run.box("steel", (2.99, j, -.031), (.344, .073, .068), .635, edge=.006)
        for j in (-2.4, -1.2, 0, 1.2, 2.4):
            run.lathe("steel", [(.047, -.044), (.047, .002), (.036, .009)], 8,
                      at=(3.154, j+.19, 0), tone=.736)
        run.box("pitch", (5.646, 0, -2.273), (3.869, 5.992, .249), .642)
    return s


def arcade(s):
    """The shallow segment above each waterway, with bonded brick spandrels."""
    section = (2.417, 1.32, 2.329)
    x = np.linspace(-2.429, 2.429, 49)
    low, _ = catenary(x, *section)
    high = np.column_stack((x, x*0, x*0+4.139))
    s.arc("brick", low, high, .889, .81)
    curve(s, "basalt", x, .968, -.043, .279, .721, section=section)
    cuts = np.linspace(-2.414, 2.414, 16)
    for i, (u, v) in enumerate(zip(cuts, cuts[1:])):
        key = i == 7
        curve(s, "chalk" if key else "ashlar", np.linspace(u+.006, v-.006, 4),
              1.163 if key else 1.041, -.127 if key else -.088, .319 if key else .254,
              .73+.101*sin(3.6*i), section=section)
    for d in SIDES:
        s.box("brick", (d*2.671, 0, 3.201), (.591, .808, 1.798), .766)
        s.box("ashlar", (d*2.416, 0, 2.267), (.318, 1.175, .25), .881, edge=.025)


def gallery():
    """One raised outer walk from pier to pier, with water below the wall."""
    s = Works()
    arcade(s.local((4.482, 0, 0), axes=(Y, X, Z)))
    barrel(s.local((7.727, 0, 0)), 2.874, 2.509, 3.774, -2.874, 2.874)
    s.box("brick", (10.599, 0, 1.551), (.437, 5.998, 5.311), .891)
    s.box("ashlar", (10.336, 0, 3.761), (.345, 5.989, .291), .743, edge=.029)
    s.box("basalt", (10.249, 0, 1.301), (.316, 5.981, .73), .873, edge=.023)
    s.box("brick", (8.93, 0, -.792), (3.02, 5.996, 3.124), .772)
    s.box("basalt", (7.392, 0, .625), (.278, 5.982, .445), .672, edge=.024)
    s.box("ashlar", (7.39, 0, -.69), (.16, 5.983, .341), .493, edge=.013)
    pavement(s, 7.37, 10.38, 3, z=STAGE)
    for d in SIDES:
        p = s.local((7.727, 2.766*d, 0), axes=(X, d*Y, Z))
        r = np.linspace(-2.874, 2.874, 30)
        curve(p, "ashlar", r, .447, -.258, .182, .796, section=(2.874, 2.509, 3.774))
        curve(p, "iron", r*.989, .244, -.302, -.199, .743, section=(2.874, 2.509, 3.774))
        p.box("ashlar", (2.427, 0, 2.317), (.771, .452, 2.767), .799, edge=.043, clip=.054)
        p.box("basalt", (2.357, 0, 3.61), (.883, .441, .251), .827, edge=.021)
        p.box("basalt", (2.381, 0, 1.217), (.889, .446, .547), .603, edge=.023)
    for i, (x, z, radius) in enumerate(((9.706, 4.217, .149), (9.197, 4.68, .094), (8.916, 4.851, .053))):
        line = s.spindle((x, 0, z), Y)
        line.lathe("copper" if i else "iron", [(radius, -2.999), (radius, 2.999)], 14)
        for y in (-2.044, 2.044):
            line.lathe("steel", [(radius*1.07, y-.084), (radius*1.262, y-.029),
                                 (radius*1.262, y+.036), (radius*1.07, y+.078)], 12, tone=.694)
    for y in (-2.044, 2.044):
        s.beam("iron", (8.737, y, 4.91), (9.964, y, 3.952), .062, .076)
        s.box("steel", (8.769, y, 5.572), (.037, .06, 1.429))
        s.box("iron", (9.921, y, 4.507), (.062, .084, 1.184))
    return s
