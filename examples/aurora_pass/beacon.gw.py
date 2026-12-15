"""Repeatable fluted lamps, capped in green copper."""
from math import sin, cos, pi
from greenware import revolve, box
from passwork import Shop, INK, JADE, OCEAN, GOLD


def build(p):
    w = Shop("beacon",metal=True,light=True)
    w.put("pillar", OCEAN, revolve([(0,0),(.156,0),(.156,.084),(.129,.095),(.11,.18),
            (.091,.24),(.091,.544),(.068,.61),(.044,2.353),(.081,2.38),(.081,2.4),(0,2.4)],
            sides=12),mat="cast")
    for r,z in [(.136,.092),(.117,.188),(.101,.537),(.07,2.304),(.175,2.448),(.22,2.925)]:
        w.rod("collars",GOLD,r,z,z+.024,n=16)
    w.put("fount", INK, revolve([(0,0),(.084,0),(.169,.066),(.17,.098),(0,.098)],sides=8),
          (0,0,2.387),"cast")
    w.put("pane",None,revolve([(0,0),(.134,0),(.189,.447),(0,.447)],sides=8),
          (0,0,2.478),"milkglass")
    for i in range(8):
        t=i*pi/4
        w.rect("frame",INK,(.022,.022,.47),(.164*cos(t),.164*sin(t),2.703),"cast",
               turn=(0,7,45*i))
    w.put("crown",OCEAN,revolve([(0,0),(.24,0),(.24,.035),(.104,.126),(.044,.153),(.019,.246),
                               (0,.246)],sides=8),(0,0,2.916),"cast")
    w.rod("finial",GOLD,.031,3.132,3.194,n=8)
    w.a.collider(box(.211,.211,2.48),name="lamp_post",at=(0,0,1.24))
    return w.a
