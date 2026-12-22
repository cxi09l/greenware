"""Tileable material studies. Granite, gravel, asphalt and rain-darkened silt."""
import numpy as np
from PIL import Image, ImageDraw
from math import pi
from wash_land import field,step,bend,features,SEA

def rgb(a):
    return np.clip(a,0.,255.).astype("uint8")

def normal(h,strength):
    x=(np.roll(h,1,1)-np.roll(h,-1,1))*strength
    y=(np.roll(h,-1,0)-np.roll(h,1,0))*strength
    vec=np.stack((x,y,np.ones_like(h)),axis=-1)
    return rgb(127.5+127.5*vec/np.linalg.norm(vec,axis=-1,keepdims=True))

def maps(a,wet):
    n=768
    v,u=np.mgrid[:n,:n]/np.float32(n)
    rng=np.random.default_rng(801)
    def noise(w,h=None,x=u,y=v):
        h=h or w
        tile=rng.normal(size=(h,w)).astype("f")
        s,t=x*w,y*h
        i,j=np.floor(s).astype(int),np.floor(t).astype(int)
        f,g=s-i,t-j
        f,g=f*f*(3-2*f),g*g*(3-2*g)
        i,j=i%w,j%h
        k,l=(i+1)%w,(j+1)%h
        return ((1-g)*((1-f)*tile[j,i]+f*tile[j,k])+g*((1-f)*tile[l,i]+f*tile[l,k])).astype("f")
    dirt=noise(3)*.53+noise(11)*.26+noise(54)*.17
    dust=noise(n)
    chips=noise(200)
    salts=noise(350)
    pebbles=noise(74)
    # Multi-scale desert pavement, quartz inclusions and clusters of dark varnish.
    var=np.maximum(0.,.54*pebbles+.39*chips+.32*dust+dirt*.35-.5)
    quartz=np.minimum(1.,np.maximum(0.,.66*salts+.21*chips-1.32))
    grains=14*dirt+7*noise(31)+8*pebbles+18*dust+11*salts-88*var+46*quartz
    col=[215,194,162]+grains[...,None]
    surface=2.8*var+.19*pebbles+.17*dust+.25*salts+quartz
    a.material("grit",base_color="#ffffff",base_map=rgb(col),normal_map=normal(surface,.52),roughness=.93)
    # Oxides and exposed bedding. Lines vary in thickness and weather independently.
    warped=v+.048*dirt+.006*noise(32)
    flecks=noise(24,137,y=warped)
    bedding=noise(5,36,y=warped)
    veins=np.exp(-21*np.abs(noise(3,7,y=warped)+.21*flecks))
    oxide=np.clip(.41*dirt+.32*bedding+.14*flecks,0,1)
    stone=12*dirt+13*flecks+11*bedding+14*chips+10*dust-61*veins
    col=[221,205,179]+stone[...,None]-oxide[...,None]*[20,62,83]
    a.material("quartz",base_color="#ffffff",base_map=rgb(col),
               normal_map=normal(stone,.011),roughness=.88)
    # Crowning and wheel paths are geometric. Carry the crossing's line spacing
    # and worn-out aggregate all the way to the edge of the section.
    coarse=noise(285)
    road=10*dirt+14*dust+10*coarse+7*pebbles+11*np.cos(v*4*pi)
    road=[79,73,68]+road[...,None]
    tar=Image.new("L",(n,n)); pen=ImageDraw.Draw(tar)
    for i in range(34):
        x=rng.uniform(0,n)
        y=rng.choice((0,n-1))
        if i<7:
            y=rng.uniform(.12*n,.88*n)
        direction=1 if y<n/2 else -1
        bias=rng.uniform(-4,4)
        for t in range(rng.integers(5,21)):
            xx,yy=x+rng.normal(bias,7),y+direction*rng.uniform(1,14)
            pen.line((x,y,xx,yy),fill=162,width=2 if t<3 else 1)
            if t>3 and rng.random()<.21:
                pen.line((x,y,x+rng.uniform(-17,17),y+rng.uniform(-16,16)),fill=113,width=1)
            x,y=xx,yy
    fract=np.asarray(tar)/255.
    for middle,w,paint in ((.041,.019,[211,197,167]),(.959,.019,[211,197,167]),
                           (.48,.016,[224,166,71]),(.52,.016,[224,166,71])):
        pct=(abs(v-middle+noise(31)*.001)<w/2)*np.clip(.73+dust*.35+dirt*.36,0,1)
        road+=pct[...,None]*(paint-road)
    dustline=step(abs(v-.5)+.012*noise(20,4),.43,.53)
    road+=dustline[...,None]*[49,34,20]
    a.material("bitumen",base_color="#ffffff",base_map=rgb(road*(1.-fract[...,None])),
               normal_map=normal(dust*8+coarse*7-fract*53,.017),roughness=.87)
    if wet:
        # Riffle crests and irregular streamers. Heavy suspended fines scatter
        # the light, so the water is opaque beyond its first few centimetres.
        ripples=noise(18,79,y=v+.042*noise(7)+.007*noise(27)+.003*noise(76))
        ribbons=noise(75,6,x=u+.048*noise(4)+.015*noise(10))
        glints=step(.72*ripples+.50*ribbons+.25*dust,1.28,2.43)
        base=3.6*dirt+5.5*ripples+4.5*ribbons+2.1*chips+32*glints
        col=[170,173,165]+base[...,None]
        a.material("runoff",base_color="#ffffff",base_map=rgb(col),
                   normal_map=normal(ripples+.36*ribbons+.04*chips,.26),roughness=.21)

def alluvium(pos,normal,wet):
    x,y,z=pos.T
    f,b,m,d,grooves=features(x,y)
    r=abs(x-bend(y))
    # Pale dust mantle on the flats. Harder, rust-red beds on incised slopes.
    sand=step(r+.23*b,1.2,4.4)*.61+step(d,6.,9.)*.39
    face=step(1-normal[:,2],.085,.45)
    seam=z-.053*x+.068*y+.048*f+.039*b+.014*m
    hard=step(np.sin(seam*9.7)+.51*np.cos(seam*23.6),-.3,.29)
    salt=step(np.cos(29*seam),.81,1.)
    colour=[.89,.78,.70]-sand[:,None]*[.14,.29,.34]
    rock=[.40,.21,.147]+hard[:,None]*[.26,.18,.14]+salt[:,None]*[.15,.14,.12]
    colour+=face[:,None]*(rock-colour)
    colour*=(.93+.124*f+.107*b+.092*m-.23*grooves*step(d,2.,6.))[:,None]
    if wet:
        # Thin pale edge above a dark wetted stain, following the actual triangulated shore.
        bank=1-step(z+.013*m,SEA+.042,SEA+.115)
        rim=np.exp(-((z+.012*m-SEA-.129)*40)**2)
        colour*=1-bank[:,None]*[.62,.68,.64]
        colour+=rim[:,None]*[.137,.122,.12]
    return np.clip(colour,0,1)
