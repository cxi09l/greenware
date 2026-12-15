"""Side arches leave open sky through the ship. No glass fills the bays."""
from math import pi

import numpy as np
from hull import DORSAL, KEEL, OUTRIGGER, chine
from shipyard import X, Y, Z, normalize, span

# Each entry is the foot station, breadth near the hull, thickness and rake.
BAYS = ((323, 42, 3.8, 11), (562, 97, 7.2, 37), (847, 116, 9.3, 34),
        (1130, 115, 10.8, 29), (1388, 92, 12., 21), (1568, 61, 13., 16))


def bend(j, at, radius, half, lean, lower=False):
    # Lobes spread out to meet the deck, with a long convex middle span.
    j.begin(f"web{at}")
    t = (.5-.5*np.cos(np.linspace(0,pi,26)))[:,None]
    if lower:
        t = (.5-.5*np.cos(np.linspace(0,pi,17)))[:,None]
    root = 1.-np.sqrt(np.maximum(0., 1.-np.maximum(1.-2*t,0.)**2))
    crown = 1.-np.sqrt(np.maximum(0., 1.-np.maximum(2*t-1.,0.)**2))
    spread = half*(.96+.55*(2*t-1.)**2) + radius*(root*.89 + crown)
    rise = np.sin(pi*t)
    station = at - lean*t - 1.3*lean*rise

    def body(s):
        if lower:
            a = chine(KEEL,s[:,0],.62,-.75)
            b = chine(OUTRIGGER,s[:,0],-.52,-.60)
            return a*(1.-t) + b*t - 31.*rise*Z
        a = chine(OUTRIGGER,s[:,0],-.29,.68)
        b = chine(DORSAL,s[:,0],.72,-.08)
        # Component substitution lets every foot conform to the ship's local sheer.
        x = a[:,:1]*(1.-t) + b[:,:1]*t + (.40*half+lean*.55)*rise
        z = a[:,2:]*(1.-t) + b[:,2:]*t + .15*lean*np.sin(2*pi*t)
        return np.hstack((x,s-900,z))

    d = np.gradient(body(station), axis=0)
    normal = normalize(np.cross(Y,d))
    thickness = half*(.64 + .49*np.cos(pi*t)**2)

    def strand(x,h):
        return body(station+x*spread) + normal*h*thickness

    perimeter = [(-1.,-.65,"gold"),(-1.,.53,"gold"),(-.94,.83,"ivory"),
                 (-.22,1.04,"ivory"),(.22,1.04,"ivory"),(.94,.83,"gold"),
                 (1.,.53,"gold"),(1.,-.65,"shade"),(.90,-.99,"cobalt"),(0.,-1.08,"cobalt"),
                 (-.90,-.99,"shade"),(-1.,-.65,"gold")]
    points = [strand(x,h) for x,h,k in perimeter]
    for i in range(len(perimeter)-1):
        j.sheet(perimeter[i][2],np.stack(points[i:i+2],axis=1))

    # The tympanum is inlaid on both sides. These paths follow the arch itself.
    for side in (-1,1):
        j.rib("gold", strand(side*.82,.935), normal, min(half*.078,1.), 5)
    if lower:
        return
    j.rib("steel", strand(0.,1.056),Y, half*.096,5)
    # Spines between the larger arches and the transport trunk.
    if at > 400:
        z = np.linspace(0, 1, 12)
        r = 1.4+4.7*((2*z-1)**6)
        a = chine(KEEL,at-lean,.44,.86)
        b = chine(DORSAL,at-lean,.36,-.85)
        p = a + (b-a)*z[:,None] + (np.sin(z*pi)*lean*.29)[:,None]*X
        j.rib("cobalt",p,Y,r,8,depth=r*1.62)
        j.rib("gold",p+r[:,None]*X,Y,r*.18,5)


def gallery(j, count=6):
    """Keep both end stations. Rake and width track the local hull profile."""
    if not 3 <= count <= len(BAYS):
        raise ValueError("Choose three through six arch stations")
    rows = np.asarray(BAYS)
    # Sample the shipwright's full-size template at the new stations.
    # Preserving integer casting names also keeps the end arches addressable.
    for t in np.linspace(0, len(rows)-1, count):
        station, reach, w, rake = [np.interp(t, np.arange(len(rows)), col) for col in rows.T]
        station = round(float(station))
        # Limit the flare at each foot as the bays grow. A wide flange
        # can otherwise fold back on itself where the hull turns aft.
        reach = min(reach*6/count, reach + 14*(len(rows)-count)) if count < len(rows) else reach
        w = w * (6/count)**.45
        bend(j,station,reach,w,rake)
        if station>500:
            bend(j,station-20,reach*.58,w*.62,rake*.56,True)
