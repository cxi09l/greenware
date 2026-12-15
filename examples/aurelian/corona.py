"""The split crown and the cold blue apertures at the stern."""
from math import pi

import numpy as np
from shipyard import X, Y, Z, TAU, fair, normalize


def wing(a, along, layer):
    angle = np.deg2rad(a)
    v = np.stack((np.cos(angle), np.zeros_like(angle), np.sin(angle)), -1)
    mass = np.cos((a-1.)/88.*pi*.5).clip(0, 1)
    r = 187 + layer*(.55+13.*mass)
    return (v * r[...,None] + Y*(884.+mass*40+along*(2.7+mass*46))[...,None]
            + Z*2.)


def crown(j):
    j.begin("crown")
    arc = np.linspace(-76.,83.,75)
    rim = [(-1.,.04,"gold"),(-.94,.55,"ivory"),(-.67,.83,"ivory"),
           (-.15,1.,"ivory"),(.58,.94,"ivory"),(.97,.61,"gold"),(1.,.14,"steel"),
           (.94,-.28,"gold"),(.74,-.62,"shade"),(.35,-.72,"glass"),
           (-.26,-.71,"gold"),(-.51,-1.,"cobalt"),(-.87,-.67,"gold"),(-1.,.04,"gold")]
    p = [wing(arc,u,r) for u,r,k in rim]
    for i, (_,_,role) in enumerate(rim[:-1]):
        j.sheet(role, np.stack(p[i:i+2],1))
    for end in (0,-1):
        v = np.stack([c[end] for c in p])
        center = np.broadcast_to(v[:-1].mean(0),v[:-1].shape)
        faces = np.stack((center,v[:-1],v[1:]),1)
        j.flat("gold", faces[:,::-1] if end == 0 else faces)
    for u,h,w,k in [(-.98,.425,1.02,"gold"),(-.73,-.85,1.2,"gold"),(.32,-.82,.87,"flux"),
                    (.95,.69,.75,"gold"),(-.41,.93,.42,"steel")]:
        j.rib(k,wing(arc,u,h),Y,w,6)
    for i,a in enumerate(np.linspace(-66,74,27)):
        # A row of open brackets between the split's two warm inner rails.
        at = np.asarray(a)
        p = np.stack([wing(at,-.8,-.55), wing(at,-.48,-1.16),
                      wing(at,.38,-.94), wing(at,.77,-.59)])
        j.rib("gold" if i%3 else "steel",p,X,.88 if i%3 else 1.3,5)
        if i%3==0:
            q = np.stack([wing(at,u,r+.038) for u,r,k in rim[:7]])
            j.rib("gold",q,normalize([-.1,0,1]),.39,5)
    for a in (-39, -13, 13, 39, 65):
        theta=np.linspace(a-1.7,a+1.7,7)
        j.rib("cabin",wing(theta,-.86,-.673),Y,.68,5)
    # Two trusses continue into the drive cowl. They are visible through the ring.
    for s in (-1,1):
        a = s*13.
        centre = wing(np.asarray(a),-.35,-.9)
        q = np.stack([[145,755,-4.+s*11],[160,813,s*19],[168,858,s*30],centre])
        j.rib("cobalt",q,Z,[15.,10.,7.,9.],9,depth=[8,4,3,8])
        j.rib("gold",q+Z*3.6,Y,[2.9,1.8,1.6,2.8],6)
        j.rib("flux",q+X*5.7,Y,1.,6)
    hinge = wing(np.asarray(0.),-.95,0.)
    j.wheel("ivory",hinge,[(10,-5),(14,0),(17,13)],Y,14)
    j.wheel("gold",hinge,[(8,-7),(11,-5.2),(9,-4)],Y,16)
    j.wheel("flux",hinge,[(5,-7.8),(6,-6.8)],Y,16)


def drive(j, at, r, centreline=False):
    j.begin(f"engine{at[0]}")
    p = np.asarray(at, float)
    n = 20 if centreline else 32

    def revolved(key, profile, caps=False):
        j.wheel(key,p,np.array(profile)*r,Y,n,half=centreline,caps=caps)

    revolved("cobalt",[(.67,-4.87),(1.02,-2.37),(1.,-1.56),
                      (.83,-1.39),(.83,-.28),(.78,.23),(.65,.43)],True)
    revolved("ivory",[(1.03,-2.44),(1.09,-2.32),(1.1,-2.13),(1.03,-1.64),(.98,-1.53)])
    for i,(z,t) in enumerate([(-2.42,1.033),(-1.63,1.),(-1.32,.85),(-.84,.85),
                               (-.52,.87),(-.05,.86),(.21,.85),(.41,.82)]):
        revolved("gold" if i%3==0 else "steel",[(t-.09,z-.065),(t+.034,z-.04),
                                                (t+.034,z+.04),(t-.09,z+.09)])
    revolved("glass",[(.81,.10),(.815,.47),(.73,.56),(.66,.52),(.60,.437)])
    revolved("flux",[(.607,.401),(.65,.525),(.71,.532),(.74,.49)])
    revolved("core",[(.52,.392),(.56,.453),(.402,.51)],True)
    revolved("shade",[(.31,.505),(.33,.58),(.26,.63)],True)
    revolved("flux",[(.17,.62),(.16,.643)],True)
    revolved("flux",[(.819,-.371),(.84,-.352),(.842,-.23),(.80,-.224)])
    # Ceramic rail sleeves, conduit bands and a hollow splined junction.
    for z,t in [(-3.51,.89),(-3.39,.917),(-3.22,.944),(-2.85,.998),(-2.75,1.004)]:
        revolved("steel",[(t-.076,z-.045),(t,z-.022),(t,z+.038),(t-.074,z+.079)])
    count = n//2
    for i in range(count):
        angle = (i+.5)*(pi if centreline else TAU)/count + (-pi/2 if centreline else 0)
        v = np.cos(angle)*X + np.sin(angle)*Z
        u = np.cross(Y,v)
        j.slab("steel" if i%2 else "gold",p+r*(v*.845-Y*1.073),
               r*np.array([.11,.075,.32]),axes=(u,v,Y))
        low = p+r*(v*.785+Y*.42)
        high = p+r*(v*.748+Y*.521)
        j.rib("ivory",[low,high],Y,.027*r,5)


def stern(j):
    crown(j)
    drive(j,(0,876,14),49,True)
    drive(j,(82,854,16),31)
    drive(j,(141,846,-4),25)
    drive(j,(41,827,73),17)
    # The engine room above the crown leads forward into the city.
    j.begin("eaves")
    for s in (0,1):
        arc = np.linspace(0,1,23)
        p = np.stack((40+arc*38,610+arc*186,64+s*6-arc*35+np.sin(arc*pi)*20),1)
        j.rib("ivory" if s==0 else "gold",p,Z,11.3 if s==0 else 1.3,8,
              depth=5.3 if s==0 else 1.1)
