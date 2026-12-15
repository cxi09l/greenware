"""Wind-deposited powder on the uphill side of the railway cutting."""
from math import sin, exp
import numpy as np
from greenware import ellipsoid, streams, terrain
from passwork import Shop, rgb
from passgrade import pass_ground


def build(p):
    w=Shop("moraine")
    old=pass_ground()
    # Use the same bank as the existing rooted trees. Snow cover buries the bases.
    def bank(x,y):
        z=old.at(x,y).z
        if y<=2.5 and abs(x)<=6:
            return z
        if y<-.85:
            return z
        centre=np.interp(y,[2.5,3.5,4.9,5.8,7],[4.72,4.72,5.5,7.6,9])
        width=abs(x-centre)
        if y<7.2 and width<.8:
            return z
        lee=terrain.noise(x,y,seed=334,spacing=1.55)
        dune=.238+.12*lee+.064*sin(x+y*2.13)
        shoulder=exp(-((width-1.2)/.55)**2)*.213 if y<7.2 else 0
        cover=dune+shoulder+.135*exp(-((y-3.26)/.62)**2)
        return z+cover
    hill=terrain.Ground.from_function(bank,cells=(36,36),cell=.5,origin=(-9,-5))
    def paint(xyz,normals):
        x,y,z=xyz.T
        # Blue in the lee, pink above the notch, with a narrower band of exposed rock.
        h=z+.22*np.sin(x*2+y)+.087*np.cos(4*y)
        palette=np.array([rgb(v) for v in ("#6D687E","#C1CEE7","#E4F0FE","#C3D1ED","#92A8D4",
            "#6B7EAE","#585F92","#917FAA","#F6C4C0","#FFE0D2","#FFF0D6")])
        stops=[-1.3,-.69,-.25,.79,1.57,2.46,2.91,3.43,3.98,4.31,6.1]
        col=np.column_stack([np.interp(h,stops,c) for c in palette.T])
        path_x=np.interp(y,[2.5,3.5,4.9,5.8,7],[4.72,4.72,5.5,7.6,9])
        return np.where(((abs(x-path_x)<.7)&(y>=2.5)&(y<=7.35))[:,None],rgb("#A5A6BF"),col)
    w.put("mountains",paint,hill.mesh(),key="bank")
    w.put("cut","#584958",hill.skirt(bottom=-1.42))
    rng=streams(761)("shale")
    for i in range(44):
        x=rng.uniform(-8.6,8.6)
        y=rng.uniform(3.19,7.5)
        if 3.38<x and 3<y<7.3:
            continue
        if abs(x-(2.3-.207*(y+6.7)))<1.41:
            x-=2.17
        z=hill.at(x,y).z
        scale=rng.uniform(.16,.73)
        tint=rgb("#74799C")*rng.uniform(.63,1.12)
        def frost(xyz,normals,c=tint,h=scale):
            v=np.clip(.22+xyz[:,2]/h,0,1)[:,None]
            return c*(1-v)+rgb("#DDE9FF")*v
        w.put("shale",frost,ellipsoid(scale,scale*.65,scale*.81,rings=3,segments=6),
              (x,y,z-.35*scale),turn=(rng.uniform(-22,22),rng.uniform(-23,23),rng.uniform(-90,90)))
    return w.a
