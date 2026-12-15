"""Southern propylaeum. The gable carries a gilded shell between paired breakers."""
from math import pi
import numpy as np

from atelier import Atelier, X, Y, Z


def inscription(s):
    # Small integral capitals with a square-chiselled cut at each end.
    strokes = {
        "A": [[(0,0), (.5,1), (1,0)], [(.22,.4),(.78,.4)]],
        "D": [[(0,0), (0,1), (.56,1), (.86,.87), (1,.59), (1,.41), (.86,.13), (.56,0), (0,0)]],
        "E": [[(1,1), (0,1), (0,0), (1,0)], [(0,.5),(.75,.5)]],
        "F": [[(1,1), (0,1), (0,0)], [(0,.5),(.75,.5)]],
        "G": [[(.93,.82), (.73,.975), (.45,1), (.127,.87), (0,.6), (0,.4), (.127,.13),
               (.45,0), (.764,.033), (.982,.18), (.982,.449), (.568,.449)]],
        "I": [[(.5,0), (.5,1)], [(.2,0),(.8,0)], [(.2,1),(.8,1)]],
        "L": [[(0,1), (0,0), (1,0)]],
        "O": [[(.33,0), (.67,0), (.871,.099), (1,.319), (1,.681), (.871,.901), (.67,1),
               (.33,1), (.129,.901), (0,.681), (0,.319), (.129,.099), (.33,0)]],
        "R": [[(0,0), (0,1), (.67,1), (.91,.908), (.91,.636), (.67,.536), (.0195/.338,.536)],
              [(.45,.536), (1,0)]],
        "S": [[(.953,.869), (.711,1), (.283,1), (0,.827), (.028,.676), (.906,.34),
               (1,.154), (.736,0), (.261,0), (0,.115)]],
        "T": [[(0,1), (1,1)], [(.5,1), (.5,0)]],
        "Y": [[(0,1), (.5,.529), (1,1)], [(.5,.529), (.5,0)]],
    }
    phrase = "GALLERY OF TIDES"
    for i, ch in enumerate(phrase):
        x = (i - (len(phrase)-1)/2)*.664
        for index, line in enumerate(strokes.get(ch, ())):
            p = np.array([(x+.338*(u-.5), 0, v*.448) for u,v in line])
            letters(s, p, index, join_stem=ch == "R" and index == 0)


def letters(s, p, index, join_stem):
    """Cut mitres at each bend so consecutive strokes meet along a shared edge."""
    delta = np.diff(p, axis=0)
    normals = np.cross(delta, Y)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    loop = np.allclose(p[0], p[-1])
    d0 = np.vstack((normals[-1] if loop else normals[0], normals))
    d1 = np.vstack((normals, normals[0] if loop else normals[-1]))
    width = .0195*(d0+d1)/(1+np.sum(d0*d1, axis=1))[:, None]
    lower, upper = p-width, p+width
    f, b = -(.017+.004*index)*Y, (.017+.004*index)*Y
    s.strip("gilt", lower+f, upper+f, closed=False)
    s.strip("gilt", upper+b, lower+b, closed=False)
    s.strip("gilt", lower+b, lower+f, closed=False)
    s.strip("gilt", upper+f, upper+b, closed=False)
    if not loop:
        s.flat("gilt", [lower[0]+f, upper[0]+f, upper[0]+b, lower[0]+b])
    if not loop and not join_stem:
        s.flat("gilt", [upper[-1]+f, lower[-1]+f, lower[-1]+b, upper[-1]+b])


def rake(s, role, a, b, height, depth):
    """The paired roof trims meet vertically at the centre of the gable."""
    p = np.array([a, b, b, a]) + np.array([-1., -1., 1., 1.])[:, None]*height*Z/2
    f, r = p-.5*depth*Y, p+.5*depth*Y
    s.flat(role, [f, r[::-1]])
    s.strip(role, r, f, closed=False)


def coffer(s, width, depth):
    """Mitred frame let into the underside of the canopy. Local up faces down."""
    loop = np.array([(-1.,-1.,0.), (1.,-1.,0.), (1.,1.,0.), (-1.,1.,0.)])
    last = loop*(width/2,depth/2,0.)-.032*Z
    for role, cut, drop in (
        ("bronze", .031, .043), ("gilt", .091, .079), ("gilt", .146, .085),
        ("verde", .186, .072), ("carrara", .261, .024), ("gilt", .294, .044)
    ):
        ring = loop*(width/2-cut,depth/2-cut,0.) + drop*Z
        s.strip(role, last, ring)
        last = ring
    s.flat("verde", last)


def soffit(roof):
    """A compass under the portico announces the one let into the nave pavement."""
    center = roof.local((0, 2.98, 8.971), axes=(X,-Y,-Z))
    coffer(center, 6.81, 5.573)
    for hand in (-1, 1):
        # Two smaller fields lie behind each pair of capitals.
        for x in (4.906, 7.759):
            plaque = center.local((x*hand, -1.281, 0))
            coffer(plaque, 2.711, 2.957)
            flower = plaque.local((0, 0, .089), axes=(X,-Z,Y))
            flower.fan((0, 0, -.657), 1.798, 1.294, n=9)
            for side in (-1,1):
                flower.gem("gilt", (side*.781, -.006, -.659), .113, .167, .108, 6)
    center.lathe("bronze", [(2.386,.031),(2.383,.107),(2.214,.16)], 48)
    center.lathe("gilt", [(2.334,.117),(2.308,.183),(2.239,.188),
                          (2.151,.168),(2.124,.144)], 48, caps=False)
    center.lathe("lapis", [(2.113,.149),(2.088,.174)], 48)
    for i in range(16):
        cell = center.local(yaw=i*22.5)
        radius = 1.974 if i%4==0 else 1.736 if i%2==0 else 1.187
        blade = np.array([(.318,.0,.167),(.792,-.137,.167),(radius,0.,.167),
                          (.792,.137,.167)])
        peak = np.array([.814,.0,.364])
        cell.flat("gilt", np.stack((blade,np.roll(blade,-1,axis=0),
                                   np.broadcast_to(peak,blade.shape)),axis=1))
        star = cell.local((1.799,.347,.169),axes=(X,-Z,Y))
        star.gem("gilt",(0,0,0),.078,.087,.079,6)
    center.lathe("gilt", [(.499,.17),(.492,.239),(.384,.339),(.244,.426),
                          (.142,.447),(.094,.576),(.01,.607)], 24)


def geometry():
    s = Atelier()
    for x in (-7.806, -4.572, 4.572, 7.806):
        base = s.local((x, -26.531, 0))
        base.box("limestone", (0, 0, .173), (2.189, 2.189, .346), clip=.166, bevel=.04)
        base.box("verde", (0, 0, .523), (1.956, 1.956, .354), clip=.113)
        base.box("gilt", (0, 0, .775), (2., 2., .15), clip=.142, bevel=.026)
    front = -27.876
    roof = s.local((0, front, 0))
    roof.box("limestone", (0, 2.98, 9.111), (18.768, 5.96, .262), bevel=.058)
    soffit(roof)
    roof.box("verde", (0, 2.898, 9.564), (18.622, 5.92, .653))
    inscription(roof.local((0, -.073, 9.34)))
    for x in (-7.38, 7.38):
        roof.corona((x, -.076, 9.562), .302, rays=11)
    roof.box("gilt", (0, 2.853, 9.951), (18.982, 6.114, .124))
    roof.box("limestone", (0, 2.783, 10.103), (19.183, 6.194, .18))
    # The tympanum and both slates share the ridge and eaves.
    tri = np.array([[-9.45, -.224, 10.193], [9.45, -.224, 10.193], [0., -.224, 11.879]])
    roof.flat("carrara", tri)
    roof.strip("patina", tri[[1,2,0]]+6.112*Y, tri[[1,2,0]], closed=False)
    roof.flat("patina", (tri+6.112*Y)[::-1])
    for side in (-1, 1):
        wing = roof.local(axes=(side*X, Y, Z))
        rake(wing, "bronze", (0, -.277, 11.894), (9.711, -.277, 10.172), .235, .33)
        rake(wing, "gilt", (0, -.448, 11.846), (9.677, -.448, 10.126), .073, .077)
        t = np.linspace(0, 1, 35)
        wave = np.stack((1.063+5.426*t, -.325+0*t,
                         10.671+.264*(1-t)*np.sin(6*pi*t)-.233*t), axis=-1)
        wing.pipe("bronze", wave, .094-.066*t, 6, up=Y)
        wing.pipe("gilt", wave-.075*Y+.082*Z, .048-.025*t, 5, up=Y)
        for x in (1.69, 3.47, 5.26):
            wing.gem("gilt", (x, -.295, 11.409-x*.171), .187, .108, .116, 6)
        for i in range(12):
            x = .387+i*.789
            z = 11.887-x*.1784
            wing.beam("patina", (x, -.138, z), (x, 5.858, z), .059, .055, along=X)
    roof.fan((0, -.284, 10.264), 2.65, 1.168, n=13)
    s.join_plane(2, 0., direction=-1)
    s.contact(strength=.49)
    return s


def build(p):
    return geometry().finish("portico")
