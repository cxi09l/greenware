"""Meridian Station. A lit service city stepped around a tapered mast."""
from math import cos, sin
import numpy as np
from pressworks import Forge, X, Y, Z, TAU, sections, unit
from terminal import terrace, aerial

PARAMS = {}


def crown(g):
    """The signal mast rises through a fan of arched antenna supports."""
    g.spool('carbon', [(37,173),(28,219),(13,299),(8,376),(3,454)], 18)
    g.spool('alloy', [(12,323),(11,370),(6,403)], 16)
    g.spool('gilding', [(9,376),(11,385),(6,409)], 16)
    g.spool('filament', [(4,432),(3.1,467)],10)
    g.spool('ruby', [(3,466),(1.45,477)],8)
    for j in range(5):
        a = .09 + TAU*j/5
        u = X*cos(a)+Y*sin(a)
        v = -X*sin(a)+Y*cos(a)
        arch = g.local(axes=(u,v,Z))
        t = np.linspace(0.,1.,20)
        length = 243+26*(j%2)
        # A continuous tangent at the ankle and the narrow, inturned tip.
        r = 16 + 99*(1.-t)**2.45 + 2*np.sin(t*TAU)
        along = t**1.45*length
        rail = np.column_stack((r, 12*np.sin(t*np.pi), 109+along+20*t))
        across = unit(np.cross(Y,np.gradient(rail,axis=0)))
        depth = 5 + 21*(1-t)**2
        width = 6+26*(1-t)**2
        arch.loft('enamel', sections(rail,across,Y,depth,width))
        arch.loft('gilding', sections(rail+.46*across*depth[:,None],across,Y,4,.27*width))
        arch.loft('glacier', sections(rail+.436*Y*width[:,None],across,Y,depth*.67,3.5))
        arch.spar("alloy", (20,0,239), (50,6,133), 3,4, up=Y)
        arch.spar("filament", (22,0,302), (28,4,208), 4,3, up=Y)
    for i,z in enumerate((224,256,288)):
        k = g.local((0,0,z),key=f"lookout_{i+1}")
        r = 56-9*i
        k.spool('gilding',[(r*.55,-5),(r,-1),(r,1),(r*.75,4)],24)
        k.spool('glacier',[(r*.91,.8),(r*.73,14)],24)
        k.spool('ivory',[(r*.81,12),(r*.83,14),(r*.6,18)],24)
        for j in range(24):
            a = j*TAU/24
            u = X*cos(a)+Y*sin(a)
            v = -X*sin(a)+Y*cos(a)
            k.local(axes=(u,v,Z)).block('filament',(r*.821,0,7),(2,4.6,3.7),.6)


def geometry():
    g = Forge("tower")
    g.spool("carbon",[(12,-393),(44,-262),(99,-149),(125,-20),(83,58),
                      (45,127),(16,291)], 32)
    g.spool('gilding', [(11,-425),(14,-390),(28,-334)], 16)
    g.spool('signal', [(5,-442),(14,-434),(11,-422)], 12)
    for j,(z,r) in enumerate(((-246,94),(-124,219),(-13,175),(73,145),(151,72))):
        terrace(g.local((0,0,z),key=f"gallery_{j+1}"), r, 32 if r>100 else 18, 3, j)
    crown(g.local(key="crown"))
    # Slender expression of the spine above and below the galleries.
    for j in range(7):
        angle = TAU*j/7+.2
        u = X*cos(angle)+Y*sin(angle)
        v = -X*sin(angle)+Y*cos(angle)
        k = g.local(axes=(u,v,Z),key=f"fin_{j+1}")
        table = [(24,-336,11,14),(64,-242,31,39),(162,-147,43,51),
                 (162,-96,29,36),(141,-15,19,19),(118,91,21,26)]
        k.loft("enamel",sections([(x,0,z) for x,z,_,_ in table], X,Y,
                                 [w for _,_,w,_ in table],[d for *_,d in table]))
        k.spar('gilding',(163,0,-90),(128,0,73),8,11,up=Y)
        # Offset masts on the lower decks intercept uplinks from the quay.
        k.spool("alloy", [(7,-17),(4,6),(2.2,33),(1,55)],10, at=(142,0,26))
        k.spool("filament", [(2.4,34),(1.7,42)],10, at=(142,0,26))
        if j%2:
            s = k.local((177,0,-62))
            s.spool('alloy',[(11,-14),(7,37)],12)
            aerial(s.local((0,0,42),(X*cos(.78)-Z*sin(.78),Y,X*sin(.78)+Z*cos(.78))), 39)
    # Passenger bridge to the port edge of the quay.
    for j,y in enumerate((-43,43)):
        k = g.local((0,y,-104),key=f"jetty_{j+1}")
        k.block('carbon',(195,0,0),(169,46,55),14)
        k.block('glacier',(194,0,14),(152,53,21),7)
        k.block('enamel',(190,0,26),(140,59,8),14)
        for side in (-1,1):
            k.bars('filament', [(x,26*side,14) for x in range(135,255,8)], (5,4,7))
            k.spar('gilding',(155,26*side,-5),(227,24*side,-56),5,6)
    return g


def build(p):
    return geometry().finish("port")
