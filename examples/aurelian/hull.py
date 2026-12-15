"""Ceramic bow, open nave, and a carbon spine under a suspended deck."""
from math import pi
import numpy as np

from shipyard import Press, X, Y, Z, fair, normalize, span

# Longitudinal station, offset from centreline, elevation, half width and
# half thickness. The two sheer lines converge at a single needle bow.
DORSAL = [
    (0,0,-19,.07,.08), (38,0,-13,8,3.7), (130,0,2,20,7.8),
    (280,0,29,25,8), (445,0,57,30,9), (689,0,91,34,11),
    (890,0,112,37,12), (1105,0,121,42,13), (1300,0,117,55,14),
    (1440,0,107,76,17), (1545,0,98,90,21), (1634,0,95,71,22),
    (1691,0,88,47,18), (1720,0,82,18,10),
]
KEEL = [
    (42,0,-16,.6,.5), (134,0,-10,14.6,6.6), (274,0,-3,18,10.1),
    (512,0,7,19,13.6), (834,0,15,23,17), (1065,0,20,29,20),
    (1263,0,22,39,28), (1490,0,20,66,41), (1628,0,15,66,43), (1700,0,12,60,44)
]
OUTRIGGER = [
    (32,2,-15,1,.38), (94,10,-12,7,4.5), (188,24,-8,15,8),
    (317,47,-7,21,12), (575,87,-11,26,17), (781,111,-16,30,21),
    (1010,134,-20,34,24), (1270,151,-24,39,28), (1470,155,-19,40,30),
    (1590,150,-9,38,27), (1656,142,-3,32,22), (1682,140,-1,21,16)
]

# A material on a section vertex finishes the following face.
TOP = [(0,1,"ivory"),(.27,.99,"ivory"),(.62,.86,"ivory"),(.89,.6,"gold"),
       (.923,.55,"ivory"),(1,.36,"gold"),(.985,.22,"shade"),(.853,.12,"glass"),
       (.883,-.29,"gold"),(.94,-.38,"ivory"),(.68,-.80,"cobalt"),(.51,-.92,"shade"),(0,-1,"shade")]
BELLY = [(0,1,"cobalt"),(.53,.97,"steel"),(.68,.84,"cobalt"),(.95,.55,"gold"),
         (1,.41,"shade"),(.9,.25,"glass"),(.9,-.22,"shade"),(.987,-.3,"gold"),
         (.963,-.46,"cobalt"),(.69,-.84,"steel"),(.46,-.97,"shade"),(0,-1,"shade")]
BLADE = [(-1,.0,"gold"),(-.96,.29,"ivory"),(-.66,.71,"ivory"),(-.27,.97,"ivory"),
         (.17,1,"ivory"),(.71,.72,"ivory"),(.96,.33,"gold"),(1,.20,"shade"),
         (.93,.062,"glass"),(.926,-.30,"gold"),(.99,-.37,"ivory"),(.72,-.76,"cobalt"),
         (.26,-1,"steel"),(-.37,-.92,"cobalt"),(-.8,-.53,"gold"),(-.963,-.23,"glass"),
         (-1,.0,"gold")]


def station(table, y):
    return np.moveaxis(fair(table, y), -1, 0)


def chine(table, y, u, v):
    x, z, w, h = station(table, y)
    return np.stack((x + w*u, np.broadcast_to(np.asarray(y)-900., np.shape(x)), z+h*v), axis=-1)


def hull(j, table, section):
    y = span(table[0][0], table[-1][0], 11)
    p = np.stack([chine(table, y, x, z) for x, z, _ in section], axis=1)
    # Consecutive ceramic faces form a single crowned surface.
    a = 0
    for end in range(1, len(section)):
        role = section[end-1][2]
        if end == len(section)-1 or section[end][2] != role:
            surface = p[:, a:end+1]
            across = np.gradient(surface, axis=1)
            if a == 0 and section[0][0] == 0:
                across[:, 0] = X
            normals = normalize(np.cross(across, np.gradient(surface, axis=0)))
            j.sheet(role, surface, normals=normals)
            a = end
    # Close each profile with a fan around its centre, retaining the inset.
    for pts, front in ((p[0], True), (p[-1], False)):
        if table is OUTRIGGER:
            centre = pts[:-1].mean(axis=0)
        else:
            centre = (pts[0]+pts[-1])*.5
        q = np.stack((pts[:-1], pts[1:], np.broadcast_to(centre, pts[1:].shape)), 1)
        j.flat("cobalt", q[:, ::-1] if front else q)


def promenade(j, table, a, b, u, bottom, top, step, seed):
    """Intermittent cabin lights below a shadow line, with bays kept dark."""
    rng = np.random.default_rng(seed)
    s = np.linspace(a, b, int((b-a)/step)+1)
    start = s[:-1]+step*.13
    end = s[1:]-step*rng.uniform(.16,.6,len(start))
    pick = (rng.random(len(start))>.23) & (np.arange(len(start))%15!=0)
    start, end = start[pick], end[pick]
    corners = [chine(table, q, u, v) for q, v in (
        (start, bottom), (end, bottom), (end, top), (start, top))]
    j.flat("cabin", np.stack(corners, 1))


def side_panels(j):
    """Flush hatches curve over the glass between the docking galleries."""
    for i, (a, b) in enumerate([(130,360), (409,556), (673,961),
                               (1045,1290), (1360,1488), (1560,1670)]):
        y = span(a,b,9)
        f = (y-a)/(b-a)
        # Taper beneath the main skin, leaving a crescent-shaped recess each end.
        width = np.clip(np.minimum(f, 1-f)*4.3, 0., 1.)
        p = np.stack((chine(OUTRIGGER,y,1.009,.2),
                      chine(OUTRIGGER,y,1.014,.20-width*.35),
                      chine(OUTRIGGER,y,1.003,.20-width*.59)), 1)
        p[:,1:,2] -= np.array([.18,.36])
        j.sheet("ivory",p)
        j.rib("gold",p[:,2],X,.47,5)
        if i in (2,3):
            v = span(a+27,a+63,9.)
            j.rib("flux",chine(OUTRIGGER,v,1.026,-.18),X,.84,6)
    for a, b in [(361,408), (558,669), (966,1041), (1295,1355), (1492,1554)]:
        y = span(a,b,10.)
        for z, role, radius in [(-.32,"steel",.75), (.044,"gold",.49), (-.21,"flux",.37)]:
            j.rib(role, chine(OUTRIGGER,y,.971,z),X,radius,5)
        for station_y in np.arange(a+3,b-3,10.):
            top = chine(OUTRIGGER,station_y,.97,.065)
            low = chine(OUTRIGGER,station_y,.974,-.36)
            j.rib("steel", [low,top],Y,.59,5)


def relief(j, table, y, x, depth, radius, alloy="gold"):
    path = chine(table, y, x, depth)
    j.rib(alloy, path, Z, radius, 5)


def spars(j):
    j.begin("dorsal")
    hull(j, DORSAL, TOP)
    j.begin("keel")
    hull(j, KEEL, BELLY)
    j.begin("rail")
    hull(j, OUTRIGGER, BLADE)
    j.begin("tracery")
    # A dark line between collars lets the long silhouette read at distance.
    for table, x, h in ((DORSAL,.245,1.0), (OUTRIGGER,-.426,.86)):
        y = span(124,1642,16)
        relief(j,table,y,x,h,.44)
        relief(j,table,y,x+.038,h,.22,"shade")
    for s, (a,b) in enumerate(((162,458),(519,764),(809,1079),(1128,1338),(1404,1586))):
        for k in range(2):
            promenade(j, KEEL, a,b,.916,-.18+k*.2,-.06+k*.2,5.1,23+s*17+k)
        promenade(j, DORSAL, a,b,.897,-.192,-.012,5.4,s+4)
        promenade(j, OUTRIGGER, a,b,.95,-.20,-.042,5.4,s+140)
        for role, x, z, rad in (("gold",.967,.52,.63),("steel",.795,-.72,.70)):
            relief(j, KEEL,span(a-5,b+7),x,z,rad,role)
    j.begin("side")
    side_panels(j)
