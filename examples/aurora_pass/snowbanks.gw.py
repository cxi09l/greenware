"""Scalloped cut banks. The only snow inside the shovel line is on high ledges."""
from math import cos, pi, sin
import numpy as np
from greenware import mesh
from passwork import Shop, rgb

PALE = rgb("#F1F6FF")
BLUE = rgb("#91AACF")


def drift(w, group, start, end, y, half, base, rise, *, turn=0, n=16, phase=0, cap=False):
    """Along X before rotation. base may be a height profile, e.g. the canopy."""
    verts, triangles, paint = [], [], []
    ring = 12
    for i,x in enumerate(np.linspace(start,end,n+1)):
        t = i/n
        c = sin(pi*t)
        b = base(x) if callable(base) else base
        rim = (.63 + .37*c**.22) if cap else (.065 + .935*c**.44)
        bend = phase+9.5*t
        crest = (.81 + .16*cos(bend) + .074*sin(23*t+phase) + .048*cos(54*t+phase))
        radius = rim*half*(1 + (.008 if cap else .108)*sin(14*t+phase))
        mid = y + (.012 if cap else .136)*radius*cos(bend+1.4)
        for j in range(ring):
            a = j*2*pi/ring
            # One long gentle windward shoulder and a steeper leeward curl.
            bound = cos(a)
            up = sin(a)
            p = .61 if cap else .85
            dy = np.sign(bound)*abs(bound)**p
            under = min(.033,rise*.38)
            if up >= 0:
                z = b + rim*rise*crest*(up**p)*(1+.21*dy)
            else:
                z = b + up*under*rim
            verts.append((x,mid+radius*dy,z))
            paint.append(BLUE+(PALE-BLUE)*max(0,min(1,.35+.65*up)))
            if i:
                A=(i-1)*ring+j
                B=(i-1)*ring+(j+1)%ring
                triangles.extend([(A,B,A+ring),(B,B+ring,A+ring)])
    for j in range(1,ring-1):
        endcap = n*ring
        triangles.extend([(0,j+1,j),(endcap,endcap+j,endcap+j+1)])
    form=mesh(np.array(verts),np.array(triangles),colors=np.array(paint),crease_deg=63)
    w.put(group,None,form,turn=turn)


def build(p):
    w=Shop("snowbanks")
    # The swept walking strip remains bare, including all tactile edge markers.
    # The snow sits against the two short ends and rails and beyond the platform.
    drift(w,"rear",-5.99,3.69,2.405,.286,-.012,.318,n=33)
    drift(w,"windrow",-5.81,-3.93,1.485,.618,-.011,.324,phase=2)
    drift(w,"ends",-1.38,2.59,5.773,.388,-.007,.364,turn=90,n=21)
    drift(w,"ends",-1.42,2.52,-5.788,.327,-.007,.293,turn=90,n=20,phase=2.7)
    drift(w,"nosing",-6.01,-3.02,-1.302,.133,-.006,.088,phase=1.16)
    drift(w,"nosing",3.25,6.01,-1.30,.129,-.005,.128,phase=3.05)
    drift(w,"slush",-5.61,-4.53,-.592,.423,-.009,.155,phase=3,n=9)
    drift(w,"slush",4.97,5.99,-.396,.51,-.008,.176,phase=.23,n=9)
    # Snow below the masonry coping and on the far crib. Leave the rail heads exposed.
    drift(w,"crib",-8.78,8.81,-1.777,.296,-.818,.229,phase=2.85,n=41)
    drift(w,"crib",-8.91,8.95,-4.262,.344,-.825,.201,phase=4,n=46)
    # The old roof rises as a shallow vault. Keep the clock proud of its snow cap.
    vault = lambda x: 2.635-.287*(abs(x+1.84)/2)**2.5
    drift(w,"roof",-3.855,.175,1.393,.661,vault,.132,cap=True,n=44,phase=5.35)
    drift(w,"board",1.507,3.658,1.487,.069,2.133,.099,n=22,cap=True)
    drift(w,"rail",-5.91,3.54,2.447,.036,.971,.052,n=39,cap=True,phase=3.62)
    w.a.targets(triangles={0:9200},closed=["roof","ends","windrow","board","rear","crib"])
    return w.a
