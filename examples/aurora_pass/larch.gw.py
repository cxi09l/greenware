"""A peaked alpine crown, with staggered, fluted skirts around a leaning spindle."""
from math import sin, cos, pi
import numpy as np
from greenware import stem, loft, streams
from passwork import Shop, rgb

PARAMS = {"height":3.7}


def build(p):
    w=Shop("larch")
    h=p.height
    w.put("trunk","#624538",stem(h*.98,(h*.035,h*.011),sides=7),(0,0,-.19))
    rng=streams(27)("boughs")
    t=np.arange(14)*2*pi/14
    for i, tint in enumerate(["#163E43","#205652","#246259","#33735F","#46815E"]):
        rad = h*(.226-.033*i)
        angle = t+1.23*i
        vectors = np.column_stack([np.cos(angle),np.sin(angle)])
        r = rad*rng.uniform(.89,1.11,len(t))*np.where(np.arange(14)%2==0,1.,.61)
        bottom = h*(.17+i*.147)
        length = min(.349*h,h-bottom)
        shape = loft([vectors*r[:,None]*k for k in (.51,1.,.42,.028)],
                     path=[(0,0,0),(0,0,length*.11),(.023,0,length*.61),(.037,-.017,length)])
        def needle(xyz, normals, c=rgb(tint), length=length):
            return c*(.77+.44*np.clip(xyz[:,2]/length,0,1))[:,None]
        w.put("needles",needle,shape,(0,0,bottom))
        # Snow settles in the forks, with the green skirt left visible beneath.
        rime = .78*r + .22*np.mean(r)
        shape = loft([vectors*rime[:,None]*k for k in (.655,.913,.517,.037)],
                     path=[(0,0,.164*length),(.011,.003,.257*length),
                           (.03,.009,.683*length),(.037,-.017,1.065*length)],crease_deg=65)
        def ice(xyz,normals,L=length):
            light=np.clip(xyz[:,2]/L,0,1)[:,None]
            return rgb("#99B0D2")*(1-light)+rgb("#F6F7FF")*light
        w.put("snow",ice,shape,(0,0,bottom))
    return w.a
