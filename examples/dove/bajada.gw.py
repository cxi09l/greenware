"""Incised sediment fan. Its origin is at the stream bed, not underneath the survey block."""
import numpy as np
from greenware import Asset,mesh,draw,box
from wash_land import E,N,surface
from wash_surfaces import maps,alluvium
from wash_paving import highways
from wash_rock import formations
from wash_plants import foliage

PARAMS={"runoff":0}

def build(p):
    wet=bool(p.runoff)
    a=Asset("bajada")
    g=surface(wet)
    maps(a,wet)
    skin=draw(g.mesh(tile=3.8))
    tint=alluvium(skin.positions,skin.normals,wet)
    a.part(mesh(skin.positions,skin.indices,normals=skin.normals,
                uv0=skin.uv0,colors=tint),group="fans",material="grit")
    skirt=draw(g.skirt(bottom=-1.54))
    x,y,z=skirt.positions.T
    uv=np.column_stack(((x+y)/2.7,(z-.053*x+.068*y)/1.8))
    a.part(mesh(skirt.positions,skirt.indices,uv0=uv,colors=np.tile([.42,.29,.19],(len(x),1)),crease_deg=42),
           group="strata",material="quartz")
    a.material("basalt",base_color="#50372C",roughness=.91)
    a.part(box(2*E,2*N,.22),at=(0.,0.,-1.65),group="section",material="basalt")
    highways(a)
    free=formations(a,g,wet)
    foliage(a,g,free)
    if wet:
        def shade(depth):
            t=min(1.,depth/.18)
            return (1.-.55*t,.71-.17*t,.28+.21*t)
        a.part(g.water_mesh(tile=2.82,color=shade),group="waterline",material="runoff")
    return a
