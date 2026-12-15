"""Observatory crown, floodlit terraces and city lights at four different scales."""
from math import pi
import numpy as np
from hull import DORSAL, KEEL, OUTRIGGER, chine
from shipyard import TAU, X, Y, Z, normalize


def deck(j, y, z, beam, reach, height, seed, roof="ivory"):
    """Half of a raked oval terrace. All the bridge wings face the bow."""
    j.begin("terrace"+str(seed))
    n = 44 if reach > 95 else 30
    a = np.linspace(-pi/2, pi/2, n+1)
    pattern = np.stack((beam*np.cos(a)*(1 + .26*np.sin(a)), reach*np.sin(a), a*0), 1)
    pattern[[0,-1],0] = 0.
    loc = np.array([0.,y,z])

    def ring(rad,h):
        return (loc + pattern*rad + h*height*Z + np.sin(a)[:,None]*(.056*h*height)*Z
                + Y*(max(0.,h-.2)*reach*.034))

    # Silhouette comes from projecting the thin bright ledges well beyond the glass.
    profile = [(.64,-.26,"cobalt"),(1.005,.05,"gold"),(1.01,.135,"cobalt"),
               (.9,.19,"glass"),(.94,.74,"gold"),(1.03,.80,roof),
               (1.01,.928,roof),(.88,1.0,roof)]
    for (r,h,material),(r1,h1,_) in zip(profile, profile[1:]):
        j.sheet(material, np.stack([ring(r,h),ring(r1,h1)]))
    j.flat(roof,ring(.88,1.))
    j.flat("shade",ring(.64,-.26)[::-1])
    # Separate lights from glazing, following the *polygonal* window line.
    rng = np.random.default_rng(seed)
    for t in (.26,.53):
        frames=[]
        for i in range(n):
            x = ring(.91+(t-.19)*.072,t)[i:i+2]
            count = max(1, round(np.linalg.norm(x[0]-x[1])/3.85))
            for k in range(count):
                if rng.uniform()>.74:continue
                frame=[]
                edge = rng.uniform(.41,.88)
                for dy,h in ((.09,t),(edge,t),(edge,t+.135),(.09,t+.135)):
                    a0,b0=ring(.91+(h-.19)*.072,h)[i:i+2]
                    frame.append(a0+(b0-a0)*((k+dy)/count))
                frames.append(frame)
        if frames:
            j.flat("cabin",frames,tint=(1.,.90,.78) if t>.4 else (.67,.63,.60))


def pin(j, foot, r, h, centre=False, colour="ivory"):
    def turn(k,p,caps=False):
        j.wheel(k,foot,np.asarray(p)*(r,h),Z,8,half=centre,caps=caps)
    turn(colour,[(1.17,-.04),(.83,.12),(.43,.26),(.255,.77),(.148,.895)],True)
    turn("gold",[(.76,.107),(.886,.135),(.80,.149),(.657,.158)])
    turn("cobalt",[(.316,.48),(.399,.526),(.389,.546),(.251,.56)])
    turn("gold",[(.285,.765),(.199,.876),(.105,.976),(.037,1.)],True)
    turn("cabin",[(.125,.87),(.188,.889),(.163,.916),(.097,.934)])


def capital(j):
    # A long window line leading into the crown of spires.
    for seed, dims in enumerate([
            (557.,114., 72.,212.,19.), (595.,130., 61.,169.,13.),
            (607.,142., 49.,127.,11.), (609.,152., 37., 98., 8.6)]):
        deck(j,*dims,40+seed,roof="ivory" if seed!=1 else "cobalt")
    j.begin("needle")
    root = np.array([0.,617.,158.])
    pin(j,root,11.6,150.,True)
    # Swept buttresses holding the needle, with a deep slot between each one.
    for slot, (x0,dy,reach) in enumerate([(20,-76,111.), (24.,13.,87.), (16.,50.,64.)]):
        t=np.linspace(0.,1.,19)
        k=(1-t)**3
        pos=root+np.stack((2.5+x0*(.25*(1.-t)+.75*k),dy*(.24*(1.-t)+.76*k),
                          reach*t-10.2),1)
        r=(.38+1.89*(1.-t)+2.2*k)
        j.rib("ivory",pos,Y,r,9,depth=r*1.56,caps=True)
        j.rib("gold",pos+X*(r*.982)[:,None],Y,r*.158,5,caps=True)
        j.rib("glass",pos+Y*(r*1.51)[:,None],X,r*.174,5)
    for x,y,z,h,r in ((24.,626.,156.,82.,4.9),(17.,654.,155.,65.,3.6),
                      (27.,586.,148.,49.,3.4),(37.,569.,144.,26.,2.4),
                      (22.,541.,151.,37.,3.5),(35.,526.,141.,23.,3.),
                      (9.,666.,154.,99.,4.3),(12.,522.,149.,56.,3.3),
                      (11.,593.,156.,74.,3.4),(29.,650.,152.,32.,2.6),
                      (38.,663.,141.,22.,3.), (33.,600.,153.,29.,2.4),
                      (11.,563.,155.,110.,3.6),(23.,525.,147.,26.,1.7),
                      (11.,690.,152.,56.,3.4),(18.,698.,143.,24.,2.5)):
        pin(j,(x,y,z),r,h)
    # Fan-shaped ice-white stringers trace the bow of the uppermost deck.
    for i in range(2):
        t=np.linspace(0.,1.,22)
        p=np.stack((18.+i*9+np.sin(t*pi)*5,387+t*153,124.+(25.-5*i)*t**1.6),1)
        j.rib("ivory",p,Z,1.+t*4.,6,depth=.67+t*2.2)
        j.rib("gold",p+Z*(.66+t*2.17)[:,None],Z,.58,6)
    # Staggered service centres give depth to the structural spine.
    for s,(a,w,reach,h) in enumerate([(448,16.,67.,9.),(738,20.,91.,10.),
                                      (1000,28.,127.,14.),(1278,39.,132.,17.),
                                      (1449,42.,105.,15.)]):
        x,y,z=chine(KEEL,a,0.,.866)
        deck(j,y,z,w,reach,h,37*s,roof="cobalt")
        if a>680:
            deck(j,y+13.,z+h*.837,w*.628,reach*.48,h*.541,74+s,roof="gold")
            pin(j,(w*.32,y-22.,z+h*1.27),1.69,13.1+2.7*s,colour="steel")
            pin(j,(w*.32,y-13.,z+h*1.27),.96,8.+1.5*s)


def dish(j, at, r, direction):
    """The edge of a shell catches the light long before its centre does."""
    p = np.asarray(at)
    d = normalize(np.asarray(direction))
    q = p+Z*r*1.34
    j.wheel("ivory",p,r*np.array([(.79,-.05),(.68,.16),(.41,.23),(.18,1.31)]),
            sides=10)
    j.wheel("gold",p,r*np.array([(.652,.121),(.72,.14),(.71,.2),(.38,.211)]),sides=10,caps=False)
    j.wheel("cobalt",q,r*np.array([(.20,-.31),(.68,.06),(1.,.395)]),d,16,caps=False)
    j.wheel("ivory",q,r*np.array([(.99,.373),(1.016,.454),(.79,.298),(.42,.19),(.073,.165)]),d,16,caps=False)
    j.wheel("gold",q,r*np.array([(.96,.37),(1.021,.386),(1.028,.416),(.998,.422)]),d,16,caps=False)
    j.wheel("steel",q,r*np.array([(.085,.13),(.064,.65),(.11,.71),(.08,.91)]),d,8)


def observatory(j):
    j.begin("observatory")
    for i,(y,r,x) in enumerate([(1114,12.,16.),(1148,8.9,14.),(1175,6.4,11.)]):
        dish(j,chine(DORSAL,y,0.,.934)+x*X,r,(.46,-.71+.18*i,.76))
    for num, (at,scale) in enumerate(((342,.46),(761,.78),(1264,1.),(1597,.69))):
        p=chine(DORSAL,at,.24,.952)
        j.slab("cobalt",p+Z*1.,(8*scale,46*scale,4.3),taper=.85)
        pin(j,p,scale*3.5,scale*37.)
        pin(j,p+Y*13*scale,2.23*scale,scale*23.)
        for i in range(6):
            c=p+Y*(i*6-20)*scale+X*5.56*scale
            j.slab("steel" if i%2 else "ivory",c+(.46-1.86*(1.-scale))*Z,(4*scale,5*scale,6*scale+2.41),taper=.84)
    for m,at in enumerate((456,685,886,1060,1434)):
        p=chine(OUTRIGGER,at,.10,.943)
        j.slab("cobalt",p,(14.,30.,4.),taper=.85)
        j.slab("gold",p+1.6*Z,(10.,27.,1.3))
        pin(j,p+Y*5.,1.96,9.+m*1.6)
        for i in range(3):
            j.slab("ivory",p-Y*6.+X*(i-1)*3+Z*2.7,(2.45,10.3-i,2.),taper=.89)
