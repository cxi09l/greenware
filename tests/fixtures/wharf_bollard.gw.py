"""A painted cast-iron bollard. The heavy base and lip keep a rope on the post."""
import numpy as np

from greenware import Asset, cylinder, draw, mesh, revolve, simplify

PARAMS = {"budget": 820, "reduce": True}


def build(p):
    a = Asset("wharf_bollard")
    a.material("iron", base_color=(.105, .122, .16, 1), roughness=.65)
    a.material("ochre", base_color=(.92, .41, .045, 1), roughness=.53)
    profile = [(.28, 0), (.28, .065), (.27, .075), (.18, .075), (.154, .09),
               (.14, .116), (.14, .39), (.153, .407), (.205, .42),
               (.212, .432), (.212, .48), (.20, .49), (.16, .495)]
    body = draw(revolve(profile, sides=112))
    z = body.positions[:, 2]
    fade = .63 + .37 * z / .495
    color = np.column_stack((fade, fade, fade, np.ones_like(z)))
    shell = mesh(body.positions, body.indices, normals=body.normals, uv0=body.uv0,
                 colors=color, values={"wear": z})
    a.part(shell, group="casting", material="ochre")
    for x in [-.154, .154]:
        for y in [-.154, .154]:
            a.part(cylinder(.022, .018, sides=6), group="bolts", material="iron", at=(x, y, .075))
    a.levels(3, casting=simplify(.48, error=.04) if p.reduce else "keep", bolts="keep")
    a.targets(closed=["casting", "bolts"], triangles={2: p.budget} if p.reduce else None)
    return a
