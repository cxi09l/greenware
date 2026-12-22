"""A plain waterfront block with rows of windows."""
import palette as P
from greenware import declare
from kit import Build

PARAMS = {"floors": declare.whole(2, 1, 5), "width": declare.number(6.6, 4., 14., unit="m"),
          "depth": declare.number(9., 5., 16., unit="m"), "tint": declare.whole(0, 0, 2)}
WALLS = ("#FBDCBE", "#E2E0D8", "#FBF5E4")


def build(p):
    b = Build("harbor_block")
    w, d = p.width, p.depth
    high = 2.8*p.floors+1.4
    b.box(WALLS[p.tint], (0, 0, high/2), (w, d, high), "far")
    b.box("#FDEAD6", (0, 0, high), (w+.22, d+.25, .44), "far")
    across = max(2, int(w/1.9))
    along = max(2, int(d/2.4))
    for j in range(p.floors):
        z = 2+2.8*j
        for i in range(across):
            x = -w/2+w*(i+.5)/across
            for s in (-1, 1):
                b.box("#3C678E", (x, s*(d/2+.02), z), (w/across*.55, .08, 1.42), "far")
                b.box("#FFF5E2", (x, s*(d/2+.07), z-.78), (w/across*.66, .16, .11), "far")
                b.box("#FFF5E2", (x, s*(d/2+.08), z), (.075, .04, 1.42), "far")
        for i in range(along):
            y = -d/2+d*(i+.5)/along
            for s in (-1, 1):
                b.box("#3C678E", (s*(w/2+.02), y, z), (.08, d/along*.45, 1.28), "far")
    # A plinth, a band over the ground floor and a door on each face that can be walked past.
    b.box("#C4AF9E", (0, 0, .25), (w+.12, d+.12, .5), "far")
    b.box("#FDEAD6", (0, 0, 3.05), (w+.14, d+.14, .14), "far")
    for x, y, along_x in ((0, -d/2-.02, True), (0, d/2+.02, True), (-w/2-.02, -d*.2, False), (w/2+.02, -d*.2, False)):
        b.box("#FFF5E2", (x, y, 1.15), (1.35, .1, 2.3) if along_x else (.1, 1.35, 2.3), "far")
        b.box("#2F4658", (x, y, 1.08), (1.05, .15, 2.16) if along_x else (.15, 1.05, 2.16), "far")
    b.box("#B5A798", (w*.24, d*.16, high+.48), (1.4, 1.6, .68), "far")
    return b.asset()
