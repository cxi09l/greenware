"""Small cast marks. One silhouette drives the metalwork and the flat icon."""
from math import cos, pi, sin

import numpy as np
from greenware import Asset, declare, mesh
from shapely import Polygon, constrained_delaunay_triangles


PARAMS = {
    "design": declare.whole(1, 1, 3, describe="Choose the leaf, foundry or petals outline."),
    "depth": .19,
}


def arc(r, a, b, n):
    return [(r*cos(t), r*sin(t)) for t in np.linspace(a*pi/180, b*pi/180, n)]


def curve(a, b, c, d, n=28):
    a,b,c,d = map(np.array, (a,b,c,d))
    return [a*(1-t)**3+3*b*t*(1-t)**2+3*c*t*t*(1-t)+d*t**3 for t in np.arange(n)/n]


def leaves():
    # One circular stroke with the open part finished by a folded leaf.
    body = arc(1, 93, 360, 85) + [(1,.10),(.005,.10),(.005,-.217)] + arc(.592,-21.5,-267,76)
    blade = (curve((.07,.30),(.09,.86),(.47,.95),(.966,.982)) +
             curve((.966,.982),(.893,.424),(.62,.212),(.07,.30)))
    return [(body,'fir',.0), (blade,'bay',.063)]


def foundry():
    # Separated strokes keep the small G legible even in a single ink.
    top = [(-.895,.57),(0,1.08),(.895,.57),(.525,.356),(0,.653),(-.525,.356)]
    left = [(-.94,.50),(-.57,.284),(-.57,-.33),(-.043,-.633),(-.043,-1.063),(-.94,-.547)]
    right = [(.043,-1.063),(.94,-.547),(.94,.407),(-.393,-.351),(-.014,-.562),
             (.567,-.231),(.567,-.33),(.043,-.633)]
    return [(top,'celadon',.02),(left,'bay',.0),(right,'fir',.038)]


def petals():
    # Three shards that turn around a triangular opening.
    p = np.array(curve((-.987,.16),(-.762,.88),(-.028,1.23),(.635,.818)) +
                 curve((.635,.818),(.31,.787),(.144,.69),(-.107,.331)) +
                 curve((-.107,.331),(-.34,-.018),(-.46,-.308),(-.435,-.558)) +
                 curve((-.435,-.558),(-.73,-.409),(-.937,-.191),(-.987,.16)))
    p = p*.71+(-.18,.20)
    result = []
    for i,m in enumerate(('celadon','fir','bay')):
        a = i*2*pi/3
        result.append((p @ np.array([[cos(a),sin(a)],[-sin(a),cos(a)]]),m,0.))
    return result


def strokes(design):
    choices = {1:leaves, 2:foundry, 3:petals}
    return choices[design]()


def soften(pts, radius):
    # Round inward and outward corners before cutting a matching rolled edge.
    from shapely.geometry.polygon import orient
    shape = Polygon(pts)
    q = shape.buffer(-radius,join_style="mitre").buffer(2*radius,quad_segs=10).buffer(-radius,join_style="mitre")
    return np.array(orient(q.simplify(.0004),sign=1.).exterior.coords[:-1])


def casting(pts, depth, crowns, radius=.052):
    p = soften(pts, radius)
    n = len(p)
    if not Polygon(p).is_valid:
        raise ValueError("the stroke crosses itself")
    edge = np.roll(p,-1,axis=0)-p
    inward = np.column_stack((-edge[:,1],edge[:,0]))/np.linalg.norm(edge,axis=1,keepdims=True)
    m = inward + np.roll(inward,1,axis=0)
    offsets = m/np.sum(m*inward,axis=1,keepdims=True)
    # A continuous quarter-round on both rims with a lightly domed top.
    width = min(.014, depth*.35)
    rings = []
    for a in np.linspace(-pi/2,0,6):
        rings.append((width*(1-cos(a)), width*(1+sin(a))))
    for a in np.linspace(0,pi/2,7):
        rings.append((width*(1-cos(a)), depth-width*(1-sin(a))))
    contour = p+width*offsets
    poly = Polygon(contour)
    if not poly.is_valid:
        raise ValueError("radius is too large for this outline")
    lookup = {tuple(v):i for i,v in enumerate(contour)}
    faces = []
    last = n*(len(rings)-1)
    for tri in constrained_delaunay_triangles(poly).geoms:
        indices = [lookup[v] for v in tri.exterior.coords[:-1]]
        if not tri.exterior.is_ccw:
            indices.reverse()
        faces.append(indices[::-1])
        faces.append([last+i for i in indices])
    points, normals = [], []
    xy = -m/np.linalg.norm(m,axis=1,keepdims=True)
    for j,(dr,z) in enumerate(rings):
        a = -pi/2+j*pi/10 if j<6 else (j-6)*pi/12
        q = p+dr*offsets
        # Use a single shallow plane for each stroke, like facets on a signet.
        tilt = np.array(crowns)
        points.extend(np.column_stack((q,z+q@tilt)))
        norm = np.column_stack((xy*cos(a)-tilt*sin(a),np.full(n,sin(a))))
        normals.extend(norm/np.linalg.norm(norm,axis=1,keepdims=True))
        if j:
            for i in range(n):
                k,u = (j-1)*n+i, (j-1)*n+(i+1)%n
                faces.extend([(k,u,u+n),(k,u+n,k+n)])
    # Face the camera along -Y in the Greenware frame.
    return mesh(np.array(points)[:,[0,2,1]]*(1,-1,1), faces,
                normals=np.array(normals)[:,[0,2,1]]*(1,-1,1))


def build(p):
    if not np.isfinite(p.depth) or p.depth < .001:
        raise ValueError("Set depth to at least .001 to leave room for the two rounded rims.")
    a = Asset("emblem")
    finishes = {"fir":("#086347",.32,.45), "bay":("#18A56C",.27,.46), "celadon":("#7DD9A0",.24,.38)}
    used = set()
    for i,(contour, role, height) in enumerate(strokes(p.design)):
        if role not in used:
            colour, rough, metal = finishes[role]
            a.material(role,base_color=colour,metallic=metal,roughness=rough)
            used.add(role)
        tilt = ((-.024,.040),(.035,-.02),(-.045,-.035))[i]
        a.part(casting(contour, p.depth+height, tilt),group="cast",material=role,key=f"stroke_{i}")
    return a
