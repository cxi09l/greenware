"""The blue stone repeats on fins, lanterns and the twin rows of crest lights."""
import numpy as np

from hull import DORSAL, OUTRIGGER, KEEL, chine
from shipyard import X,Y,Z, normalize, span


def crest(j, base, size, heading, rise, dark=False):
    """An enamel clasp folded around a long suspended light."""
    j.begin("beacon")
    across = X
    along = normalize(heading)
    if rise < 0:
        along = -along
    up = normalize(np.cross(across,along))
    axes = np.array((across,along,up))

    def at(p):
        return base + np.asarray(p)*size@axes

    def block(k,p,w,h=1.):
        j.slab(k,at(p),np.array(w)*size,cut=.26,axes=axes,taper=h)

    block("shade",(0,0,.17),(14.,27.,5.99),.92)
    block("gold",(0,0,3.01),(13.5,26.,1.05),.89)
    block("glass",(0,0,4.22),(10.8,26.,2.7),.92)
    block("flux",(0,-12.32*rise,4.2),(5.2,2.8,1.38))
    # Each side breaks into two flared leaves, preserving a band of negative space.
    for s in (-1,1):
        pos = np.stack([at((s*x,y*rise,z)) for x,y,z in
                        [(3.3,-35.,5.),(3.5,-21.,5.),(4.,-11.,5.1),
                         (4.8,-4.8,5.43),(4.2,6.9,5.35),(2.,16.9,4.)]])
        j.rib("gold",pos,up,np.array([.19,.45,1.,2.23,1.97,.23])*size,
              sides=7,caps=True)
        j.rib("steel" if dark else "ivory",pos[2:]+up*size*1.21,
              up,np.array([.55,2.81,2.58,.32])*size,sides=8,caps=True)
    prism=at([(0,-30.*rise,5.28),(0,-18.*rise,5.4),(0,1.,6.4),(0,11.*rise,4.9)])
    j.rib("core",prism,up,np.array([.17,.68,1.2,.21])*size,sides=5,caps=True)
    block("cobalt",(0,3.*rise,7.),(6.89,14.,2.96),.7)
    block("gold",(0,7.*rise,8.32),(4.75,3.4,.85),.85)


def signals(j):
    for k,(table,x,offsets,rise) in enumerate([
            (DORSAL,.382,[(294,.72),(562,.99),(641,.715),(940,1.28),(1025,.95)],1),
            (OUTRIGGER,.053,[(491,.87),(813,.88),(879,.83),(1160,1.24),(1224,1.)],1),
            (KEEL,.35,[(588,.59),(947,.82),(1188,1.1)],-1)]):
        z = .92 if k==0 else 1.02 if k==1 else -.98
        for i,(s,size) in enumerate(offsets):
            top=chine(table,s,x,z)
            d=chine(table,s+10,x,z)-chine(table,s-10,x,z)
            crest(j,top,size,np.array([0.,d[1],d[2]]),rise,dark=i%2)
    # Hairline chevrons break up the broad expanses. Follow the changing
    # camber of both spars rather than lifting them onto flat planes.
    j.begin('inset')
    for table,offset,z1,z2 in ((DORSAL,.35,.964,.847),(OUTRIGGER,-.21,1.012,.816)):
        for i,y in enumerate((188, 244, 369, 538, 662, 738, 806, 997, 1160, 1245, 1315, 1396, 1538)):
            u = np.linspace(0.,1.,8)
            line = y+u*(19. if i%2 else 24.)
            x = offset+.282*u if table is DORSAL else offset+.792*u
            v = z1+(z2-z1)*u if table is DORSAL else 1.021-.192*np.maximum(0.,(u-.49)/.51)
            j.rib("gold" if i in (3,8,10) else "steel",chine(table,line,x,v),Z,.31,4)

    # Paired alignment lights under the upper canopy.
    for table,m,k,z in ((DORSAL,.38,5,-.959),(OUTRIGGER,.12,13,-.982)):
        for r in range(8):
            y=span(385.+149*r,463.+149*r)
            j.rib("cobalt",chine(table,y,m,z),Z,1.22,5)
            j.rib("flux",chine(table,y,m,z)-1.1*Z,Z,.5,5)
