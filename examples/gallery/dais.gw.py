"""Ceremonial stair, marble pavement and the five masonry mounts."""
from math import pi, sin, cos
import numpy as np

from atelier import Atelier, X, Y, Z, unit, outline
from tides import EXHIBITS, RAISED, AXES


def shadow(d, fall=.74):
    """Two penumbras for the broad bounce and the tight joint at the ground."""
    occluded = .41*np.exp(-d/.173)+.24*np.exp(-d/fall)
    return 1.-occluded[..., None]*(.89, .96, 1.)


def shaded_paving(s, x0, x1, y0, y1, z, chart=False):
    """Set the tessellation near the edges of the pedestals and columns.

    The six panels follow a single UV layout. An identical spacing on every
    shared edge keeps both the veining and ambient light continuous.
    """
    xpos = np.array([0., 1.5, 2.61, 3.07, 3.28, 3.58, 3.95, 4.16, 4.4, 4.658,
                     5.07, 5.87, 6.7, 7.32, 7.79, 7.967, 8.242, 9., 9.985,
                     10.18, 10.516, 11.1, 12.48, 13.16, 13.608, 13.82, 14.])
    offsets = np.array([-1.842,-1.404,-1.12,-.947,0.,.947,1.12,1.404,1.842])
    pier = np.array([-20.46,-14.,-7.,0.,7.,14.,20.46])
    edges = [-21.11,-20.97,-20.52,-10.4,-9.68,-9.037,-8.716,-8.47,
             -4.116,-3.849,-3.533,-3.066,-1.6,1.48,1.91,2.21,2.4,
             6.,6.46,6.705,6.99,8.478,8.741,9.12,9.91,10.31,10.61,10.97,
             11.32,12.,12.68,13.54,14.625,15.068,15.34,15.71,16.42,19.,20.68,20.96,21.11]
    xa = np.unique(np.r_[-xpos, xpos])
    ya = np.unique(np.round(np.r_[edges, (pier[:, None]+offsets).ravel()], 4))
    x, y = np.meshgrid(xa[(xa>=x0)&(xa<=x1)], ya[(ya>=y0)&(ya<=y1)])
    assert (x[0,0], x[-1,-1], y[0,0], y[-1,-1]) == (x0, x1, y0, y1)
    d = np.minimum(14.-abs(x), np.where(abs(x)>3.12, 21.11-abs(y), 20.))
    if not z:
        d = np.minimum(d, 2.4-y)
    for py in pier:
        d = np.minimum(d, np.hypot(np.maximum(abs(abs(x)-9)-1.018, 0),
                                   np.maximum(abs(y-py)-1.018, 0)))
    for kind, _, (cx,cy,_), yaw in EXHIBITS:
        dx, dy = x-cx, y-cy
        if kind == "armillary":
            octagon = np.maximum(np.maximum(abs(dx), abs(dy)), (abs(dx)+abs(dy))/np.sqrt(2))
            distance = np.maximum(0., octagon-3.536*cos(pi/8))
        else:
            u, v = cos(yaw*pi/180), sin(yaw*pi/180)
            w, h = (1.625,2.365) if kind=="lion" else (1.885,1.885)
            distance = np.hypot(np.maximum(0., abs(dx*u+dy*v)-w),
                                np.maximum(0., abs(dy*u-dx*v)-h))
        d = np.minimum(d, distance)
    p = np.stack((x, y, 0*x+z), axis=-1)
    uv = ((p[..., :2]-(x0,y1))/(x1-x0,y0-y1)) if chart else p[..., :2]/(4.,-4.)
    s.grid("mosaic" if chart else "paving", p, Z, uv=uv, tone=shadow(d))


def floor(s):
    # Four panels share their edges with the square chart. The inlaid mosaic
    # replaces the marble here, so neither a bias nor an overlay is needed.
    for i, (x0, x1, y0, y1, z) in enumerate((
        (-14, 14, -21.11, -10.4, 0),
        (-14, -4.4, -10.4, -1.6, 0),
        (4.4, 14, -10.4, -1.6, 0),
        (-14, 14, -1.6, 2.4, 0),
        (-14, 14, 6., 21.11, RAISED),
        (-4.4, 4.4, -10.4, -1.6, 0),
    )):
        shaded_paving(s, x0, x1, y0, y1, z, chart=i==5)
    s.box("limestone", (0, 13.555, .564), (28, 15.11, 1.648))
    # Eight comfortable 175 mm risers. A runner of brass marks the leading edge.
    for i in range(8):
        z = (i+1)*RAISED/8
        y = 2.4 + i*.45
        s.box("limestone", (0, y+.225, z*.5-.151), (28, .45, z+.113))
        s.box("carrara", (0, y+.209, z-.048), (28, .482, .096), bevel=.015)
        s.box("gilt", (0, y-.034, z-.064), (27.90, .015, .027))
        for sign in (-1, 1):
            s.box("verde", (sign*4.313, y+.181, z-.115), (.214, .482, .16))
    # The dado of each column continues the pavement up to the base of the order.
    for sign in (-1, 1):
        x = sign*9
        for y in (-20.46, *AXES[1:4]):
            s.box("limestone", (x, y, .125), (2.161, 2.161, .25), clip=.158, bevel=.043)
            s.box("verde", (x, y, .722), (1.815, 1.815, .944), clip=.117)
            s.box("gilt", (x, y, 1.198), (1.948, 1.948, .06), clip=.08)
            s.box("carrara", (x, y, 1.311), (2.035, 2.035, .178), clip=.12, bevel=.035)


def contact_slab(s, lion, w, d, z, corner):
    """The legs, haunches and breast rest on a warm cut of Carrara."""
    # The support points belong to the local sculpt, before the plinth turns.
    if lion:
        spots = ((.54,-1.73,.328,.384,.67), (.98,.44,.358,.57,.56),
                 (0.,.46,.84,1.284,.74), (.71,-.55,.306,.578,.62), (.51,1.52,.59,.44,.51))
    else:
        spots = ((.435,-1.08,.273,.387,.76), (.77,-.1,.406,.62,.69),
                 (0.,.63,.84,.788,.67))
    nx, ny = (29,41) if lion else (33,33)
    yp = np.r_[-d/2, np.linspace(corner-d/2, d/2-corner, ny-2), d/2]
    x, y = np.meshgrid(np.linspace(-1., 1., nx), yp)
    x *= w/2-np.maximum(0., abs(y)+corner-d/2)
    weight = 0*x
    for a,b,r,t,strength in spots:
        q = ((abs(x)-a)/r)**2+((y-b)/t)**2
        weight = np.maximum(weight, strength*(.74*np.exp(-q*.59)+.26*np.exp(-q*.29)))
    p = np.stack((x,y,z+0*x), axis=-1)
    s.grid("carrara", p, Z, uv=p[..., :2]/(2.,-2.),
           tone=1.-weight[..., None]*(.92,.98,1.))


def tide_ribbon(s, length):
    """A rising curve cut with a hollow on either side of its burnished edge."""
    t = np.linspace(0., 1., 27)
    x = .031+length*t
    z = .119*np.sin(2.51*pi*t-1.174)
    width = .026+.027*np.sin(2*pi*t-.615)**2
    d = unit(np.stack((-np.gradient(z), 0*t, np.gradient(x)), axis=1))
    edge = np.column_stack((x, -.112+0*t, z))
    profile = ((-1., 0.), (-.66,.037), (-.21,.028), (0.,.061), (.55,.038), (1.,0.))
    p = np.array([edge+spread*width[:,None]*d-depth*Y for spread,depth in profile])
    tone = (np.array([.34,.81,.49,1.,.88,.4])[:,None,None])*np.ones(p.shape)
    for j in range(len(p)-1):
        s.grid("gilt", p[j:j+2], tone=tone[j:j+2])
    # A pair of little curved leaves at the trough and the rising end.
    for sign, anchor in ((1,.19),(-1,.742)):
        a = np.linspace(0.,1.,12)
        h = .151*np.sin(a*pi*.78)
        x = .031+length*(anchor+.176*a)
        y = -.115-.024*np.sin(pi*a)
        z = (h+.021)*sign
        p = np.column_stack((x,y,z))
        shape = (.075*np.sin(pi*a)**1.2+.002)[:,None]
        s.grid("gilt", [p-shape*Z, p-.7*shape*Y, p+shape*Z])


def rectangular_mount(s, lion):
    start = s.cursor()
    z = 0 if lion else RAISED
    h = 1.5 if lion else 1.65
    w, d = (3.02, 4.5) if lion else (3.54, 3.54)
    for role, rise, end, grow, cut, bevel in (
        ("limestone", 0, .115, .23, .18, .036),
        ("carrara", .115, .18, .117, .16, .018),
        ("gilt", .18, .213, -.03, .123, .013),
        ("verde", .213, .763, -.17, .09, .037),
        ("gilt", .763, .8, -.06, .106, .015),
        ("bronze", .8, .88, .04, .142, .03),
        ("carrara", .88, 1, .18, .186, .031),
    ):
        s.box(role, (0, 0, z+h*(rise+end)/2), (w+grow, d+grow, h*(end-rise)),
              clip=cut, bevel=bevel, caps=end<1.)
        if end==1.:
            # The marble overhang projects past the chamfered bronze below.
            underside = z+h*rise
            inside = outline(w-.02, d-.02, .142)
            outside = outline(w+grow-2*bevel, d+grow-2*bevel, cut)
            s.strip("carrara", np.column_stack((inside, np.full(8, underside))),
                    np.column_stack((outside, np.full(8, underside))))
            contact_slab(s, lion, w+grow-2*bevel, d+grow-2*bevel, z+h, cut)
    for i, (width, depth) in enumerate(((w,d), (d,w), (w,d), (d,w))):
        face = s.local(yaw=i*90).local((0, -(depth-.17)/2, z+h*.488))
        face.box("bronze", (0, -.027, 0), (width-.58, .089, h*.453), bevel=.022)
        rim = face.local(axes=(X,Z,-Y))
        rim.box("gilt", (0, 0, .084), (width-.705, h*.383, .072), bevel=.021, caps=False)
        face.panel("guardian_field", (0,-.120,0), width-.747, h*.383-.042)
        face.fan((0, -.148, -.189), .787, .392, n=10)
        for side in (-1, 1):
            wing = face.local(axes=(side*X, Y, Z))
            tide_ribbon(wing, (width-.974)/2-.031)
            wing.gem("gilt", ((width-.974)/2, -.132, 0), .101, .146, .094, 8, bed=.016)
            wing.gem("verde", ((width-.974)/2, -.209, 0), .047, .063, .039, 7, bed=.034)
    s.contact(since=start, strength=.41)


def tide_dial(s):
    """A cut-in rose of sixteen winds between the foot and the octagon.

    Every boundary is shared. The rays, tick marks, ground and rim are all
    pieces of one table top, so even a nearly horizontal sight line is stable.
    """
    a = np.linspace(0, 2*pi, 257)
    index = np.arange(len(a))
    radial = np.column_stack((np.cos(a), np.sin(a), a*0))
    def ring(r):
        return np.asarray(r)[..., None]*radial

    def inlay(role, inside, outside, mask=None, tone=1.):
        i, o = ring(inside), ring(outside)
        p = np.stack((o[:-1], o[1:], i[1:], i[:-1]), axis=1)
        if mask is not None:
            p = p[mask]
        s.flat(role, p, uv=p[:, :, :2]/(3., -3.), tone=tone)

    hub = ring(1.133)
    s.flat("bronze", np.stack((hub[:-1], hub[1:], 0*hub[1:]), axis=1))
    inlay("gilt", 1.133, 1.224)
    inlay("verde", 1.224, 1.389)
    inlay("gilt", 1.389, 1.426)
    # Long cardinal rays, shorter quarter points and the remaining half winds.
    wind = (index+8)//16
    teeth = np.where(wind % 4 == 0, 2.537,
                     np.where(wind % 2 == 0, 2.331, 2.112))
    phi = np.abs((index+8)%16-8)*pi/128
    tips = teeth*1.57*sin(pi/16)/(teeth*np.sin(phi)+1.57*np.sin(pi/16-phi))
    bright = (index[:-1] % 16) < 8
    inlay("gilt", 1.426, tips, bright)
    inlay("carrara", 1.426, tips, ~bright, .82)
    inlay("lapis", tips, 2.582)
    inlay("gilt", 2.582, 2.645)
    # Sixty-four divisions, grouped in fours, with alternating pearl indices.
    tick = index[:-1] % 4 == 0
    long = index[:-1] % 16 == 0
    inlay("verde", 2.645, 2.974, ~tick)
    inlay("verde", 2.645, 2.815, tick & ~long)
    inlay("gilt", 2.815, 2.974, tick & ~long)
    inlay("carrara", 2.645, 2.974, long)
    inlay("gilt", 2.974, 3.021)
    inlay("bronze", 3.021, 3.084)
    octagon = 3.432*cos(pi/8)/np.cos((a+pi/8)%(pi/4)-pi/8)
    inlay("gilt", 3.084, octagon)


def phase_medallion(face, phase):
    """One of eight moon phases, with the terminator traced on a convex relief."""
    dial = face.local((0, -.141, .037), axes=(X, Z, -Y))
    dial.lathe("bronze", [(.234,-.047),(.272,.002),(.268,.032),(.223,.047)], 36)
    dial.lathe("gilt", [(.27,.009),(.281,.021),(.243,.053),(.203,.053),(.201,.042)],
               36, caps=False)
    theta = np.linspace(-pi/2+.003, pi/2-.003, 13)[:, None]
    lamp = np.linspace(-pi/2, pi/2, 17)
    line = 16-4*min(phase,8-phase)
    for role, span in (("gilt", lamp[:line+1]), ("lapis", lamp[line:])):
        if len(span) < 2:
            continue
        lon = span[None, :] * (1 if phase < 5 else -1)
        rad = np.stack((np.cos(theta)*np.sin(lon), np.sin(theta)+0*lon,
                        np.cos(theta)*np.cos(lon)), axis=-1)
        if phase >= 5:
            rad = rad[:, ::-1]
        p = rad*(.211,.211,.076)+Z*.047
        dial.grid(role, p, unit(rad/(.211,.211,.076)), uv=p[..., :2]/(1.13,-1.13))
    # Paired relief scrolls advance from the moon across the tide plate.
    for hand in (-1, 1):
        wing = face.local(axes=(hand*X, Y, Z))
        a = np.linspace(-.60*pi, 2.15*pi, 43)
        r = np.linspace(.327, .028, len(a))
        x, z = .667+r*np.cos(a), .04+r*np.sin(a)
        arc = np.stack((x, -.144+0*a, z), axis=1)
        lead = np.array([[.186,-.135,-.109],[.264,-.139,-.187],[.368,-.14,-.239],
                         [.476,-.143,-.263]])
        wing.pipe("gilt", np.vstack((lead,arc)), np.linspace(.046,.012,len(a)+4), 8, up=Y)
        wing.gem("gilt", (.667, -.139, .04), .067, .082, .069, 10, bed=.043)
        for k in range(6):
            alpha = -.23*pi + .77*k
            pos = np.array([.667-.362*cos(alpha), -.103, .04+.362*sin(alpha)])
            wing.gem("gilt", pos, .033, .045, .033, 6, bed=.009)


def pedestal(s):
    start = s.cursor()
    # Octagonal porphyry drum. A ring of gilt meridians continues the dial above.
    profile = (
        ("verde", [(3.536, 0.), (3.536, .145), (3.425, .239), (3.425, .335)]),
        ("gilt", [(3.437, .335), (3.423, .429)]),
        ("bronze", [(3.423, .429), (3.323, .51), (3.304, .566)]),
        ("lapis", [(3.246, .566), (3.246, 1.746)]),
        ("gilt", [(3.289, 1.746), (3.358, 1.865)]),
        ("verde", [(3.358, 1.865), (3.458, 1.976), (3.464, 2.093)]),
        ("gilt", [(3.473, 2.093), (3.47, 2.163), (3.432, 2.2)]),
    )
    for role, curve in profile:
        s.lathe(role, curve, 8, faceted=True, phase=pi/8, caps=curve[-1][1] < 2.2)
    s.lathe("gilt", [(3.464,2.093),(3.473,2.093)], 8, faceted=True, phase=pi/8, caps=False)
    tide_dial(s.local((0, 0, 2.2)))
    for i in range(8):
        face = s.local(yaw=45*i).local((0, -3.246*cos(pi/8), 1.156))
        face.box("bronze", (0, -.022, 0), (2.309, .06, 1.076), bevel=.012)
        plate = face.local(axes=(X,Z,-Y))
        plate.box("gilt", (0,0,.066), (2.185,.95,.069), bevel=.015, caps=False)
        face.panel("tablet", (0,-.1005,0), 2.155,.92)
        phase_medallion(face, i)
        for side in (-1, 1):
            wing = face.local(axes=(side*X, Y, Z))
            wing.box("gilt", (1.169, -.065, 0), (.095, .127, 1.171), bevel=.033)
            wing.gem("verde", (1.169, -.13, 0), .046, .249, .034, 4)
    s.contact(since=start, strength=.47)


def geometry():
    s = Atelier()
    floor(s)
    for kind, _, (x, y, z), yaw in EXHIBITS:
        if kind == "armillary":
            pedestal(s.local((x, y, RAISED)))
        else:
            rectangular_mount(s.local((x, y, 0), yaw=yaw), kind=="lion")
    return s


def build(p):
    boxes = [("lower", (0, -9.37, -.13), (28, 23.54, .26)),
             ("upper", (0, 13.55, RAISED/2), (28, 15.1, RAISED))]
    for i in range(8):
        h = (i+1)*RAISED/8
        boxes.append(("step_%02d" % i, (0, 2.625+.45*i, h/2), (28., .45, h)))
    for kind, name, (x, y, z), yaw in EXHIBITS:
        w, d = {"armillary": (6.22, 6.22), "griffin": (3.68, 3.68), "lion": (3.28, 4.69)}[kind]
        boxes.append((name + "_base", (x, y, z*.5), (w, d, z)))
    return geometry().finish("dais", boxes)
