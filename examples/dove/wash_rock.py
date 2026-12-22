"""Grouped lithologies from desert pavement to weathered caprock."""
from copy import deepcopy
from math import pi,cos,sin,floor
import numpy as np
from greenware import mesh
from wash_land import E,N,SEA,bend,field,step,sites

class Footprints:
    def __init__(self):
        self.groups={}
        for wet in (False,True):
            for kind,key,x,y,angle,r in sites(wet):
                self.reserve(x,y,.66 if kind=="joshua" else .33)

    def reserve(self,x,y,r):
        for i in range(floor(x-r),floor(x+r)+1):
            for j in range(floor(y-r),floor(y+r)+1):
                self.groups.setdefault((i,j),[]).append((x,y,r))

    def free(self,x,y,r):
        for i in range(floor(x-r),floor(x+r)+1):
            for j in range(floor(y-r),floor(y+r)+1):
                for a,b,c in self.groups.get((i,j),()):
                    if (a-x)**2+(b-y)**2<=(c+r)**2:
                        return False
        return True

class Stones:
    def __init__(self):
        self.p,self.c,self.f=[],[],[]

    def piece(self,x,y,z,r,rng,size,ground):
        n=(5,7,10)[size]
        # A single radial fracture pattern runs through all beds of a block.
        angle=rng.uniform(0,2*pi)
        phase=(np.arange(n)+rng.uniform(-.19,.19,n))*2*pi/n
        rad=r*rng.uniform(.72,.98,n)
        xx=rad*np.cos(phase)
        yy=rad*np.sin(phase)*rng.uniform(.53,.97)
        dx=xx*cos(angle)+yy*sin(angle)
        dy=yy*cos(angle)-xx*sin(angle)
        pitch=rng.uniform(-.12,.12)
        tilt=.092*dx+pitch*dy
        if size==2:
            h=r*rng.uniform(.61,1.65)
            # A cap with a chipped lip, undercut softer shale and fluted base.
            layers=[(-.7,.86,.44),(.06,.94,.54),(.21,.92,.76),
                    (.29,.80,.47),(.37,.94,.72),(.61,.96,.83),
                    (.65,.88,.62),(.71,.97,.92),(.86,.90,.98),(.94,.68,1.06)]
            rock=rng.choice([[.68,.40,.31],[.47,.32,.27],[.84,.59,.41],[.64,.42,.29]])
        elif size:
            h=r*rng.uniform(.31,1.11)
            layers=[(-.71,.73,.41),(.08,.98,.67),(.71,.84,.94),(.94,.51,1.09)]
            rock=rng.choice([[.51,.37,.32],[.91,.64,.44],[.61,.32,.22],[.84,.65,.58],[.39,.29,.29]])
        else:
            h=r*rng.uniform(.3,.78)
            layers=[(-.91,.94,.54),(.68,.81,1)]
            rock=rng.choice([[.51,.37,.32],[.98,.83,.74],[.49,.32,.25],[.34,.28,.26],
                             [.30,.27,.28],[.74,.57,.43],[.90,.62,.45],[.86,.80,.67]])
        if z<=SEA+.06:
            rock*=.53
        rock*=rng.uniform(.73,1.07)
        start=len(self.p)
        # Pull the bottom ring into the slope and bury it. Use a common horizontal
        # datum above that. Layer thickness never inverts at adjacent corners.
        if size>0:
            base=np.array([pt.z for pt in ground.points(np.column_stack((x+dx,y+dy)))])
        chisel=rng.uniform(-.13,.14,n)*h
        for j,(t,extent,tone) in enumerate(layers):
            mid=start+j*n
            span=extent*rng.uniform(.94,1.013,n)
            zz=z+h*t+tilt+chisel
            if j==0 and size>0:
                zz=np.maximum(-1.39,np.minimum(zz,base-.10*r))
            self.p.extend(np.column_stack((x+span*dx,y+span*dy,zz)))
            self.c.extend(rock*tone*rng.uniform(.82,1.12,(n,1)))
            if j:
                for i in range(n):
                    k=(i+1)%n
                    self.f.extend(((mid+i-n,mid+k-n,mid+i),(mid+i,mid+k-n,mid+k)))
        cap=len(self.p)
        self.p.extend(((x,y,z+h),(x,y,max(-1.4,z-1.07*h))))
        self.c.extend((rock*1.04,rock*.55))
        for i in range(n):
            k=(i+1)%n
            self.f.extend(((mid+i,mid+k,cap),(start+k,start+i,cap+1)))

    def add(self,a,name,crease):
        if not self.p:
            return
        p=np.array(self.p)
        x,y,z=p.T
        uv=np.column_stack((x+.29*y+.08*z,.81*z-.55*y+.19*x))/1.95
        a.part(mesh(p,np.array(self.f),uv0=uv,colors=np.clip(self.c,0,1),crease_deg=crease),
               group=name,material="quartz")

def formations(a,g,wet):
    footprint=Footprints()
    for size,total,name,crease in [(2,290,"caprock",30),(1,1920,"talus",36),(0,13000,"shingle",29)]:
        if size==0:
            # Tiny fragments can share a root footprint. Large stone blocks cannot.
            planting=deepcopy(footprint)
        rng=np.random.default_rng(621+size)
        x=rng.uniform(-E,E,total)
        y=rng.uniform(-N,N,total)
        if size==2:
            r=rng.uniform(.67,1.89,total)
        elif size:
            r=.145+.52*rng.random(total)**2.4
        else:
            r=.018+.119*rng.random(total)**3
        d=abs(x-bend(y))
        # The high north wall, detached angular blocks and pavement fans.
        band=field(x,y,1.25,511)+.71*field(x,y,4.2,104)
        keep=(abs(x)+r<E-.012)&(abs(y)+r<N-.012)&(abs(y)-r>2.84)
        keep&=(abs(x)-r>4.91)|(abs(y)-r>6.05)
        if size==2:
            keep&=(d>7.12)&(abs(y)-r>5.29)&((band>.32)|(y>11))
        elif size:
            keep&=((d>3.41)|(r<.26))&(abs(y)-r>3.77)&(band>-.21)
        else:
            keep&=(band>-.37)|(d<3.65)|(abs(y)<3.52)
        keep&=(d>.24)|(r<.106)
        accepted=[]
        for i in np.flatnonzero(keep):
            if footprint.free(x[i],y[i],r[i]):
                footprint.reserve(x[i],y[i],r[i])
                accepted.append(int(i))
        # Separate colour randomness from rock centres, so a shore edit leaves
        # every stone on its original XY. Submerged stones move with the bed.
        stones=Stones()
        for i,pt in zip(accepted,g.points(np.column_stack((x[accepted],y[accepted])))):
            stones.piece(x[i],y[i],pt.z,r[i],rng,size,g)
        stones.add(a,name,crease)
    return footprint
