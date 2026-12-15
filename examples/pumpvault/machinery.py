"""Walkway balustrades, lanterns and ironwork for the pumping station."""
from math import cos, pi, sin

import numpy as np

from masonry import catenary
from survey import RADIUS, SIDES, STAGE
from workshop import Works, TAU, X, Y, Z


def revolving(count, radius, offset=0):
    for i in range(count):
        a = TAU*(i+offset)/count
        radial = sin(a)*X + cos(a)*Y
        yield radius*radial, radial, cos(a)*X - sin(a)*Y


def stud(s, at, width=.035, metal="steel"):
    s.lathe(metal, [(width, -.011), (width, .44*width), (.79*width, .74*width)],
            6, at=at, faceted=True)


def collar(s, radius, depth=.065, n=10, shell="iron"):
    """A rolled socket and its circle of bolts. The spindle is local +Z."""
    r = radius
    s.lathe(shell, [(r*.91, -.76*depth), (r*1.21, -.59*depth),
                    (r*1.26, -.38*depth), (r*1.26, depth*.42),
                    (r*1.21, depth*.61), (r*.926, depth*.61)], 24)
    for point, _, _ in revolving(n, 1.1*r, .5):
        stud(s, point+depth*.615*Z, r*.074)


def lantern():
    """The lamp's centre is the light origin. Its back shoe meets the pier at +X."""
    s = Works()
    s.box("iron", (.304, 0, 0), (.103, .266, .657), edge=.019, clip=.023)
    for z in (-.238, .236):
        s.box("iron", (.176, 0, z), (.266, .089, .065), edge=.009)
        for y in (-.085, .085):
            stud(s.spindle((.251, y, z), -X, Y), (0, 0, 0), .025, "brass")
    s.lathe("flame", [(.085, -.222), (.117, -.174), (.12, .152),
                       (.097, .218), (.068, .229)], 24)
    for d in SIDES:
        cap = s.local(axes=(X, Y, d*Z))
        cap.lathe("iron", [(.131, .177), (.164, .185), (.169, .204), (.167, .23),
                           (.136, .24), (.119, .262), (.089, .288)], 24)
        cap.lathe("brass", [(.171, .192), (.172, .211), (.168, .216)], 24)
        cap.lathe("copper", [(.145, .102), (.154, .107), (.154, .118), (.145, .123),
                             (.136, .119), (.136, .107), (.145, .102)], 20, caps=False)
    for _, r, tangent in revolving(8, 1., .5):
        s.tube("iron", [.129*r-.208*Z, .149*r-.155*Z, .152*r,
                        .149*r+.155*Z, .129*r+.208*Z], .0095, up=tangent,
               sides=6, caps=False)
    s.lathe("brass", [(.082, .261), (.07, .305), (.039, .309), (.034, .339)], 16)
    s.lathe("steel", [(.037, -.343), (.046, -.297), (.059, -.28)], 8, faceted=True)
    return s


def post(s, x, y, z):
    p = s.local((x, y, z))
    p.box("iron", (0, 0, .047), (.151, .146, .132), clip=.02, edge=.012)
    p.lathe("enamel", [(.067, .09), (.067, .142), (.042, .164),
                       (.032, .271), (.03, .968), (.046, 1.016), (.046, 1.092)], 10)
    p.lathe("brass", [(.033, .967), (.046, .981), (.047, 1.018)], 10)
    p.lathe("brass", [(.036, 1.083), (.036, 1.104), (.017, 1.12)], 8)


def handrail(s, x, y0, y1, z, count):
    setback = .211 if y0>0 else .082
    for y in np.linspace(y0+setback, y1-.082, count):
        post(s, x, y, z)
    for height, r, mat in ((.473, .021, "iron"), (1.061, .036, "brass")):
        s.tube(mat, [(x, y0, z+height), (x, y1, z+height)], r, sides=10)
    s.box("iron", (x, (y0+y1)/2, z+.063), (.054, y1-y0, .093), .741, edge=.009)


def rails(s, *, crossing=False):
    for x, reach, z in ((3.931, 2.394, 0), (7.467, 2.996, STAGE)):
        if crossing:
            for d in SIDES:
                runs = s.local(axes=(X, d*Y, Z))
                handrail(runs, x, 1.481, reach, z, 2)
        else:
            handrail(s, x, -reach, reach, z, 5)


def bridge():
    """Six iron treads. Keep service pipes off the line of the walk."""
    s = Works()
    rails(s, crossing=True)
    for x0, x1, z in ((3.97, 4.59, 0), (6.84, 7.368, STAGE)):
        s.box("iron", ((x0+x1)/2, 0, z-.093), (x1-x0, 3.039, .186), .818, edge=.014)
        for x in np.linspace(x0+.061, x1-.061, 5):
            s.box("steel", (x, 0, z+.005), (.029, 2.862, .013), .621)
    for i in range(6):
        x, z = 4.59+.375*i, .16*(i+1)
        s.box("iron", (x+.188, 0, z-.087), (.374, 3.039, .174), .836, edge=.011)
        s.box("brass", (x+.038, 0, z-.009), (.083, 3.027, .035), .774, edge=.005)
        for u in (.11, .185, .262):
            s.box("steel", (x+u, 0, z+.005), (.022, 2.86, .012), .637)
        for d in SIDES:
            stud(s, (x+.145, 1.327*d, z+.001), .026, "copper")
    for d in SIDES:
        frame = s.local((0, 1.484*d, 0))
        for x, z in ((3.985, 0), (4.57, 0), (5.702, .48), (6.864, .96), (7.368, .96)):
            post(frame, x, 0, z)
        for height, radius, role in ((.459, .024, "iron"), (1.061, .038, "brass")):
            run = [(3.937, 0, height), (4.53, 0, height), (4.689, 0, height+.031),
                   (6.746, 0, height+.935), (6.89, 0, height+.96), (7.459, 0, height+.96)]
            frame.tube(role, run, radius, up=Y, sides=12)
        for x, z in ((3.935, 0), (7.464, STAGE)):
            frame.lathe("brass", [(.029, 1.009), (.051, 1.029), (.051, 1.086), (.033, 1.111)],
                        10, at=(x, 0, z))
        frame.beam("enamel", (4.32, 0, -.148), (6.99, 0, .946), .268, .113)
        frame.beam("copper", (4.429, d*.063, -.208), (6.919, d*.063, .812), .038, .021)
        for i in range(11):
            x = 4.402+2.522*i/10
            z = -.151+.412*(x-4.32)
            stud(frame.spindle((x, d*.065, z), d*Y), (0, 0, 0), .04)
        frame.beam("iron", (4.054, 0, -.837), (5.209, 0, .122), .171, .142)
        frame.beam("iron", (6.439, 0, .64), (7.411, 0, -.32), .171, .142)
    return s


def wheel(s, r, material="primer", count=8):
    """An open cast wheel. Radius and spindle position set all the tenons."""
    ring = [(1., -.058), (1., .059), (.974, .078), (.905, .078),
            (.866, .052), (.866, -.043), (.889, -.058), (1., -.058)]
    s.lathe(material, np.array(ring)*r, 48, caps=False)
    s.lathe("steel", np.array([(.982, .059), (.977, .081), (.946, .081),
                              (.946, .064), (.982, .059)])*r, 48, caps=False)
    for point, radial, tangent in revolving(count, .207*r):
        s.beam(material, point-.099*r*tangent, .917*r*radial+.081*r*tangent,
               .123*r, .099*r, across=Z)
        s.beam("brass", point-.086*r*tangent+.051*r*Z,
               .889*r*radial+.073*r*tangent+.05*r*Z, .026*r, .015*r, across=Z)
        stud(s, .911*r*radial+.086*r*Z, .033*r, "iron")
    s.lathe("iron", np.array([(.281, -.081), (.282, .073), (.247, .096),
                             (.178, .103), (.152, .149)])*r, 24)
    s.lathe("brass", np.array([(.236, .078), (.249, .098), (.24, .112),
                              (.183, .112), (.18, .095), (.236, .078)])*r, 24, caps=False)
    s.lathe("steel", np.array([(.117, .121), (.117, .171), (.091, .194)])*r, 8, faceted=True)


def gauge(s):
    """An inset pressure dial in a flared brass rim."""
    s.lathe("iron", [(.204, -.18), (.203, -.071), (.244, -.051), (.249, .053)], 32)
    s.lathe("brass", [(.247, .016), (.254, .036), (.254, .079), (.237, .099),
                      (.208, .099), (.198, .081), (.198, .028), (.247, .016)], 32, caps=False)
    s.lathe("steel", [(.214, .039), (.214, .072)], 32)
    for j, angle in enumerate(np.linspace(-2.32, 2.32, 25)):
        radial = sin(angle)*X+cos(angle)*Y
        s.beam("tar" if j<21 else "primer", radial*(.139 if j%4==0 else .16)+Z*.075,
               radial*.186+Z*.075, .011 if j%4==0 else .006, .006, across=Z)
    s.beam("primer", (.04, -.023, .081), (-.134, .079, .081), .017, .008, across=Z)
    stud(s, .084*Z, .029, "iron")


def casing(s):
    s.box("basalt", (9.789, 0, 1.115), (1.442, 3.24, .313), edge=.023, clip=.068)
    s.box("iron", (9.896, 0, 1.29), (1.106, 2.979, .176), edge=.014, clip=.034)
    for d in SIDES:
        s.box("enamel", (9.937, d*1.222, 2.137), (.791, .311, 1.696), clip=.044, edge=.03)
        s.box("iron", (9.916, d*1.225, 2.914), (.824, .392, .261), edge=.032)
        for z in (1.54, 2.289, 2.902):
            stud(s.spindle((9.514, d*1.224, z), -X, Y), (0, 0, 0), .072)
    s.box("enamel", (10.142, 0, 2.267), (.595, 2.451, 1.949), clip=.069, edge=.052)
    s.box("iron", (10.136, 0, 3.211), (.674, 2.463, .229), clip=.065, edge=.036)
    head = s.spindle((9.73, 0, 2.437), -X, Y)
    head.lathe("iron", [(.988, -.419), (.969, .007), (.838, .039), (.727, .056),
                        (.665, .091), (.538, .147), (.371, .188), (.233, .221)], 32)
    for pt, _, _ in revolving(16, .899):
        stud(head, pt+.026*Z, .048)
    head.lathe("copper", [(.149, .179), (.148, .343)], 18)
    wheel(head.local((0, 0, .345)), 1.156, "primer", 8)
    gauge(s.local((9.451, .946, 2.988), axes=(-Y, Z, -X)))
    for y in (-.867, .598):
        feed = s.local((9.872, y, 0))
        feed.lathe("copper", [(.097, 3.134), (.097, 4.266)], 16)
        feed.lathe("iron", [(.119, 3.488), (.157, 3.517), (.157, 3.611), (.119, 3.638)], 16)


def return_bends(s):
    # Tall pipes dip into the receiving channel, leaving the central view
    # of the pump open. Socket straps attach to the outer stonework.
    for d in SIDES:
        x, y = 6.614, d*1.728
        r = .175 if d==1 else .131
        s.lathe("iron", [(r, -1.726), (r, 1.529)], 16, at=(x, y, 0))
        angles = np.linspace(0, pi/2, 10)
        bend = [(x+.415*(1-cos(a)), y, 1.501+.415*sin(a)) for a in angles]
        s.tube("copper", bend+[(7.424, y, 1.916)], r, up=Y, sides=14)
        for z in (-.398, .959):
            collar(s.local((x, y, z)), r, .085, n=6)
        s.beam("iron", (x, y, .698), (7.49, y, .44), .081, .078)
        s.box("iron", (7.373, y, 1.403), (.169, .346, 1.441), edge=.017)


def pump():
    s = Works()
    rails(s)
    casing(s)
    return_bends(s)
    return s


def outlet():
    s = Works()
    rails(s)
    casing(s)
    # Supply over the raised walk, then down behind an armoured spill plate.
    s.box("iron", (7.348, 0, .781), (.411, 1.629, 4.284), clip=.074, edge=.037)
    s.box("enamel", (7.221, 0, 2.191), (.288, 1.482, 1.887), clip=.087, edge=.043)
    for d in SIDES:
        s.box("brass", (7.123, d*.752, .929), (.034, .038, 3.706), .611)
        for z in (.379, 1.173, 2.824):
            stud(s.spindle((7.083, d*.636, z), -X, Y), (0, 0, 0), .053)
    bend = np.linspace(0, pi/2, 12)
    path = [(7.319, 0., 2.936), (7.319, 0., 3.689)]
    path.extend((7.319+.623*(1-cos(a)), 0., 3.783+.623*sin(a)) for a in bend)
    path.extend(((8.391, 0., 4.406), (9.277, 0., 4.406)))
    path.extend((9.337+.519*sin(a), 0., 3.887+.519*cos(a)) for a in bend)
    path.extend(((9.856, 0., 3.796), (9.856, 0., 3.191)))
    s.tube("enamel", path, .248, sides=20, up=Y)
    collar(s.spindle((8.514, 0, 4.406), -X, Y), .248, .131)
    for x in (7.319, 9.856):
        collar(s.local((x, 0, 3.54)), .248, .119)
    head = s.spindle((6.962, 0, 2.273), -X, Y)
    head.lathe("iron", [(.51, -.213), (.526, -.097), (.627, -.086), (.655, -.062),
                        (.651, -.013), (.629, .013), (.528, .013), (.482, -.013),
                        (.468, -.068), (.468, -.215), (.51, -.213)], 40, caps=False)
    head.lathe("copper", [(.531, .006), (.524, .022), (.49, .023), (.474, .008),
                          (.474, -.051), (.501, -.034), (.531, .006)], 40, caps=False)
    head.lathe("tar", [(.48, -.153), (.48, -.096)], 40, tone=.229)
    for point, _, _ in revolving(14, .583, .5):
        stud(head, point+.012*Z, .031)
    # Upper grille. The lower arc remains clear for the moving sheet of water.
    for z in (.078, .198, .318):
        r = (.48**2 - z*z)**.5
        s.box("iron", (7.036, 0, 2.273+z), (.042, 2*r, .03), .713, edge=.005)
    return s


def header():
    """A second discharge line spills a broad curtain from a slotted head tank."""
    s = Works()
    s.box("enamel", (6.062, 0, 3.573), (.707, 2.957, .905), .819, edge=.039, clip=.027)
    s.box("iron", (5.718, 0, 3.634), (.121, 2.951, .713), .734, edge=.012)
    s.box("tar", (5.658, 0, 3.304), (.071, 2.723, .341), .234)
    s.box("iron", (5.637, 0, 3.132), (.274, 2.782, .122), .81, edge=.013)
    s.box("copper", (5.552, 0, 3.16), (.121, 2.737, .068), .847, edge=.009)
    s.box("iron", (5.603, 0, 3.522), (.237, 2.893, .261), .903, edge=.023)
    s.box("brass", (5.486, 0, 3.429), (.044, 2.821, .059), .736, edge=.006)
    s.box("iron", (6.024, 0, 4.037), (.876, 3.043, .113), edge=.016, clip=.041)
    for i, y in enumerate(np.linspace(-1.27, 1.27, 19)):
        z = 3.449+.018*sin(7.41*i)
        s.box("steel", (5.575, y, z), (.047, .043, .196), .749, edge=.006)
        if i % 2 == 0:
            stud(s.spindle((5.481, y, 3.552), -X, Y), (0, 0, 0), .039)
    for d in SIDES:
        s.box("iron", (5.854, 1.397*d, 3.366), (.734, .106, .503), edge=.014)
        s.box("steel", (5.965, 1.445*d, 3.579), (.657, .131, 1.023), .641, edge=.015)
        s.beam("iron", (5.713, 1.37*d, 3.127), (5.114, 1.431*d, 3.774), .103, .107)
        s.lathe("iron", [(.171, 4.062), (.171, 5.691)], sides=14, at=(5.989, d*.926, 0))
        s.lathe("copper", [(.247, 4.081), (.245, 4.197), (.205, 4.235),
                          (.186, 4.461), (.186, 4.547)], sides=14, at=(5.989, d*.926, 0))
        collar(s.local((5.989, d*.926, 4.514)), .191, .094, n=6)
    return s


def floodgate(s):
    """A riveted iron shutter held by radial locking dogs and a central geared spindle."""
    ring = s.spindle((0, -.298, 3.149), -Y)
    ring.lathe("tar", [(3.129, -.389), (3.129, .018)], 64)
    ring.lathe("enamel", [(2.758, -.033), (2.764, .059), (2.639, .144), (2.347, .216)], 64)
    ring.lathe("iron", [(3.196, -.043), (3.197, .137), (3.122, .214),
                        (2.846, .214), (2.796, .174), (2.793, -.022), (3.196, -.043)], 64, caps=False)
    for r, z, role in ((3.171, .188, "steel"), (2.86, .204, "copper"), (2.451, .193, "brass"),
                       (1.369, .229, "iron")):
        ring.lathe(role, [(r, z-.06), (r, z+.039), (r-.026, z+.052),
                          (r-.064, z+.049), (r-.069, z-.04), (r, z-.06)], 64, caps=False)
    for at, _, _ in revolving(48, 2.984, .5):
        stud(ring, at+.215*Z, .063)
    for point, radial, tangent in revolving(14, 2.057):
        girder = ring.local(axes=(tangent, radial, Z))
        girder.box("iron", (0, 1.448, .257), (.144, 1.925, .202), edge=.018)
        girder.box("steel", (0, 1.434, .373), (.222, 1.81, .046), edge=.008)
        girder.box("iron", (0, 2.56, .252), (.313, .393, .304), clip=.051, edge=.029)
        girder.box("copper", (0, 2.56, .385), (.333, .098, .07), .817, edge=.009)
        stud(girder, (0, 2.657, .417), .049)
        girder.beam("iron", (-.033, 1.587, .246), (-.479, 2.217, .246), .096, .087, across=Z)

    ring.lathe("iron", [(.847, .127), (.846, .38), (.779, .451), (.584, .529),
                        (.444, .564), (.367, .69)], 40)
    for point, _, _ in revolving(12, .741, .5):
        stud(ring, point+.459*Z, .067, "brass")
    wheel(ring.local((0, 0, .71)), 1.134, "primer", 6)
    for d in SIDES:
        # Heavy pintles and the vertical turn shaft.
        group = s.local((2.991*d, -.516, 0))
        group.lathe("copper", [(.083, .294), (.083, 5.948)], 18)
        for z in (1.141, 2.57, 4.091, 5.278):
            group.box("iron", (0, .191, z), (.371, .51, .297), edge=.026, clip=.043)
            group.lathe("steel", [(.147, z-.137), (.163, z-.116), (.162, z+.119),
                                  (.129, z+.147)], 16)
    for x in (-3.493, 3.493):
        for z in (.662, 1.161, 1.66, 2.159, 2.658, 3.157, 3.656):
            stud(s.spindle((x, -.168, z), -Y), (0, 0, 0), .07)


def bulkhead():
    """End wall and the two smaller locked penstock tunnels."""
    s = Works()
    s.box("brick", (0, .208, 1.013), (21.376, .601, 6.941), .868)
    s.box("basalt", (0, -.084, 1.94), (7.405, .172, 4.224), .767, edge=.031)
    # Follow the vault sections to terminate the walls at the actual ridges.
    for center, section in ((0, (RADIUS, RADIUS, 3.96)),
                            (7.727, (2.874, 2.509, 3.774)), (-7.727, (2.874, 2.509, 3.774))):
        radius = section[0]
        x = np.linspace(-radius-.012, radius+.012, 53)
        p, _ = catenary(x, *section)
        front = np.column_stack((x, x*0, x*0+3.724))
        wall = s.local((center, .179, 0))
        wall.arc("brick", front, p+.367*Z, .581, .724)
    floodgate(s)
    for d in SIDES:
        gate = s.local((7.912*d, -.21, 0))
        gate.box("pitch", (0, 0, 1.967), (3.334, .195, 3.102))
        gate.spindle((0, -.051, 3.471), -Y).lathe("pitch", [(1.671, -.124), (1.671, .063)], 40)
        gate.arch("basalt", (0, -.107, 3.471), 1.547, 1.919, .299)
        for k in range(13):
            gate.arch("ashlar", (0, -.134, 3.471), 1.564, 1.876, .344, .87+.1*sin(k*4.21),
                      start=-pi/2+pi*k/13+.006, end=-pi/2+pi*(k+1)/13-.006, steps=3)
        for side in SIDES:
            gate.box("ashlar", (side*1.743, -.138, 1.987), (.371, .331, 3.064), edge=.021)
        for x in np.linspace(-1.477, 1.477, 17):
            gate.lathe("iron", [(.039, .391), (.039, 3.543+(1.551**2-x*x)**.5)], 8,
                       at=(x, -.161, 0))
        for z in (1.373, 3.053, 3.559):
            gate.box("iron", (0, -.185, z), (3.373, .068, .128), edge=.009)
            for x in np.linspace(-1.477, 1.477, 9):
                stud(gate.spindle((x, -.221, z), -Y), (0, 0, 0), .034, "brass")
    return s
