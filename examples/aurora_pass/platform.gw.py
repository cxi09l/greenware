"""Walkable platform 3. Zero is the uninterrupted paving plane, track runs east-west."""
from math import pi, sin, cos
from greenware import box, cylinder, geom, sweep, streams, declare
from passwork import Shop, INK, JADE, OCEAN, GOLD, CREAM, rgb

PARAMS = {"seed": declare.seed(19, describe="Variation in limestone, slate and timber")}
FRONT, REAR = -1.42, 2.58
MID = (REAR+FRONT)/2
LENGTH = 12.0
RAIL = -3.02


def build(p):
    work = Shop("platform", metal=True)
    a, rect = work.a, work.rect
    rng = streams(p.seed)("pavers")
    # The structural bed shows through the narrow mortar joints.
    rect("bed", "#525568", (11.97,3.98,.91), (0,MID,-.505))
    a.collider(box(11.99,3.99,.94), name="waiting_area", at=(0,MID,-.47))
    for row in range(7):
        y = FRONT + .5 + .5*row + .25
        cuts = [-6.] + [x+.5*(row%2) for x in range(-6 if row%2 else -5,6)] + [6.]
        for x0,x1 in zip(cuts,cuts[1:]):
            tone = rgb("#C9BBA9" if row%2 else "#C5B5A5")*rng.uniform(.91,1.05)
            rect("paving",tone,(x1-x0-.007,.493,.06),((x0+x1)/2,y,-.03))
    for i in range(24):
        x = -5.75 + i*.5
        rect("nosing",rgb("#F6DCAC")*rng.uniform(.89,1.03),(.494,.249,.153),(x,FRONT+.1245,-.0765))
        rect("safety", "#E79E35",(.494,.126,.069),(x,FRONT+.318,-.0345))
        rect("border", "#44616B",(.494,.109,.067),(x,FRONT+.442,-.0335))
        # Two warm ceramic inserts per marker.
        for dx in (-.119,.119):
            rect("guides",CREAM,(.139,.047,.007),(x+dx,FRONT+.442,.001))
    for row in range(3):
        for i in range(12):
            c = rgb("#7E7781" if row%2 else "#726F7D")*rng.uniform(.85,1.08)
            rect("courses",c,(.986,.077,.248),(-5.5+i,FRONT+.016,-.284-row*.263))
    rect("lip", INK, (12.01,.036,.025), (0,FRONT-.018,-.156),"cast")

    # Standard-gauge running faces. Model the rolled I section in three passes.
    rect("ballast", "#595869", (17.94,2.81,.19),(0,RAIL,-.909))
    for i in range(30):
        x = -8.70+.6*i
        rect("sleepers",rgb("#62453B")*rng.uniform(.83,1.14),(.226,2.415,.122),(x,RAIL,-.801))
    for sign in (-1,1):
        y = RAIL+sign*(1.435/2+.033)
        for name, tint, width, height, z in [
                ("base","#67565B",.149,.018,-.738),("web","#876656",.021,.095,-.684),
                ("head","#B9BDC5",.066,.038,-.621)]:
            rect(name,tint,(17.988 if name=="web" else 18,width,height),(0,y,z),"cast")
        for i in range(30):
            for side in (-1,1):
                x = -8.70+.60*i
                rect("railkeys","#403D4B",(.097,.063,.052),(x,y+side*.09,-.726),"cast")
    a.collider(box(18,2.42,.17),name="track",at=(0,RAIL,-.825))

    # Back railing leaves a gap at the right, aligned with the uphill footpath.
    for i in range(11):
        x = -5.9+1.18*i
        if i == 9:
            continue
        work.rod("fence",INK,.048,-.012,.944,x,2.447)
        work.rod("baseplates",OCEAN,.088,.001,.122,x,2.447)
        work.rod("caps",GOLD,.060,.932,1.004,x,2.447)
    for index,(west,east) in enumerate([(-5.9,3.54)]):
        length = east-west
        x = (west+east)/2
        for h,col in [(.187,INK),(.82,INK),(.956,OCEAN)]:
            rect("rails",col,(length,.068,.046),(x,2.447,h),"cast")
        for j in range(8):
            x = west+1.18*(j+.5)
            for s in (-1,1):
                rect("saltire",JADE,(.039,.034,.69),(x+s*.185,2.447,.507),"cast",turn=(0,s*26,0))
            rect("lozenge",GOLD,(.141,.046,.141),(x,2.44,.306),"cast",turn=(0,45,0))
        a.collider(box(length,.106,.98), name="rail_back",at=((east+west)/2,2.447,.49))

    a.gameplay(surface={"paving":"stone","nosing":"stone","sleepers":"wood","head":"metal"},
               project={"station":{"platform":3,"gauge_m":1.435,"railhead_m":-.602,"track_centre_y":RAIL}})
    a.targets(triangles={0:6600},closed=["paving","bed","head","nosing"])
    return a
