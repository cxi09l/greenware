"""A Joshua tree on an exposed wash bank. Metres, +Z up. No external maps."""
from math import cos, sin, pi, sqrt
import numpy as np
from greenware import Asset, mesh, drop, show_from, geom

V = np.array
UP = V([0.,0.,1.])
GOLD = 2.39996323

def unit(x):
    return x / np.linalg.norm(x)

def bark_maps():
    """Tileable split fibres, wind-polished ribs, occlusion in the deepest furrows."""
    r = np.random.default_rng(733)
    n = 512
    y,x = np.mgrid[:n,:n] / n
    def noise(w,h):
        field = r.normal(size=(h,w))
        u,v=x*w,y*h
        i,j=u.astype(int),v.astype(int)
        u,v=u-i,v-j
        u,v=u*u*(3-2*u),v*v*(3-2*v)
        a,b=(i+1)%w,(j+1)%h
        return (1-v)*((1-u)*field[j,i]+u*field[j,a])+v*((1-u)*field[b,i]+u*field[b,a])
    broad=noise(12,5)
    x=(x+.008*broad+.002*noise(40,18)+.0007*noise(65,60))%1
    ribs=noise(54,7)
    twine=noise(119,15)
    fine=noise(212,40)
    cracks=np.exp(-np.abs(ribs+.18*twine)*8)
    rough=noise(290,190)
    relief=.4*ribs+.24*twine+.12*fine+.06*rough-.6*cracks
    pale=np.clip(.49+.11*broad+.3*relief+.08*rough-.21*cracks,0,1)
    rgb=V([48,32,24])+pale[...,None]*V([152,143,127])
    dx=np.roll(relief,1,1)-np.roll(relief,-1,1)
    dy=np.roll(relief,-1,0)-np.roll(relief,1,0)
    norm=np.stack((dx,dy,np.full_like(dx,.92)),axis=2)
    norm/=np.linalg.norm(norm,axis=2,keepdims=True)
    return dict(base_map=rgb.astype('uint8'),normal_map=((norm+1)*127.5).astype('uint8'))

class Surface:
    def __init__(self):
        self.pos,self.uv,self.color,self.faces=[],[],[],[]
    def point(self,p,c,uv):
        self.pos.append(p)
        self.uv.append(uv)
        self.color.append(c)
    def row(self,n):
        start=len(self.pos)-2*n
        for i in range(start,start+n-1):
            self.faces.extend(((i,i+1,i+n),(i+1,i+1+n,i+n)))
    def add(self,a,name,mat):
        a.part(mesh(V(self.pos),V(self.faces),uv0=V(self.uv),colors=np.clip(self.color,0,1),
                    two_sided=True),group=name,material=mat)

# Named leaders. Each row is centre X,Y,Z and radius. The bends are shared
# by the outer bark and the stems from which the skirts emerge.
AXES = {
 'bole':[(0,0,0,.29),(0,0,.14,.238),(-.052,-.021,.53,.189),(-.09,.006,.93,.168),(-.06,.018,1.19,.172),(.067,-.01,1.50,.195),(.13,-.03,1.73,.15),(.066,-.016,2.14,.132),(.018,.02,2.36,.143),(-.17,.07,2.72,.116),(-.19,.086,2.98,.112),(-.08,.103,3.29,.098),(-.026,.134,3.59,.082),(-.095,.119,4.08,.055)],
 'west':[(.07,0,1.49,.145),(-.31,-.01,1.64,.146),(-.69,-.045,1.75,.122),(-.99,-.035,1.965,.13),(-1.135,-.009,2.275,.106),(-1.127,.01,2.56,.104),(-1.18,.046,2.88,.08),(-1.32,.061,3.28,.056)],
 'rim':[(-1.00,-.03,1.98,.095),(-1.24,-.19,2.09,.096),(-1.54,-.237,2.13,.082),(-1.78,-.237,2.337,.08),(-1.9,-.234,2.79,.05)],
 'inner':[(-1.13,.01,2.56,.078),(-.91,-.094,2.69,.071),(-.75,-.179,2.89,.067),(-.69,-.21,3.14,.047)],
 'east':[(.03,.01,2.31,.132),(.32,-.012,2.44,.127),(.654,-.08,2.47,.119),(.976,-.128,2.555,.124),(1.196,-.13,2.83,.102),(1.292,-.098,3.18,.091),(1.275,-.06,3.43,.081),(1.34,-.013,3.785,.05)],
 'hook':[(.982,-.129,2.55,.091),(1.306,-.255,2.533,.088),(1.645,-.333,2.51,.084),(1.81,-.35,2.68,.076),(1.92,-.39,3.075,.05)],
 'high':[(-.17,.08,2.93,.086),(.027,.165,3.096,.091),(.394,.167,3.27,.081),(.574,.2,3.516,.07),(.62,.266,3.845,.048)],
 'back':[(.076,0,1.502,.123),(.261,.247,1.68,.117),(.33,.63,1.79,.106),(.355,.946,1.963,.097),(.275,1.143,2.26,.086),(.257,1.231,2.764,.054)],
 'fork':[(.352,.939,1.965,.078),(.679,1.089,2.06,.083),(.863,1.13,2.34,.068),(.898,1.086,2.66,.05)],
 'near':[(.109,0,1.87,.098),(.031,-.296,1.951,.094),(-.17,-.639,2.12,.089),(-.222,-.91,2.372,.076),(-.25,-1.07,2.782,.05)],
 'dusk':[(-.065,.017,1.132,.109),(-.355,.245,1.15,.101),(-.63,.426,1.093,.088),(-.90,.609,1.161,.082),(-1.039,.739,1.413,.077),(-1.103,.824,1.882,.049)],
}
SKIRTS = (.92,.84,.71,.48,.96,.56,.63,.91,.55,.71,.64)

def spine(rows):
    a=V(rows)
    path=geom.catmull_rom(a[:,:3],samples=3*len(rows))
    t,n,b=geom.parallel_frames(path)
    dist=np.r_[0.,np.cumsum(np.linalg.norm(np.diff(path,axis=0),axis=1))]
    radius=np.interp(np.linspace(0,len(rows)-1,len(path)),np.arange(len(rows)),a[:,3])
    return path,t,n,b,dist,radius

def timber(a,s,num,name,fracture=False):
    path,t,n,b,dist,rad=s
    for far in (False,True):
        out=Surface()
        steps=(18 if far else 36) if num==0 else (12 if far else 18)
        ids=list(range(0,len(path)-1,2 if far else 1))+[len(path)-1]
        for k,j in enumerate(ids):
            r=rad[j]
            h=dist[j]
            for i in range(steps+1):
                theta=i*2*pi/steps
                wave=theta+.195*sin(h*3+num)+num
                ridge=.054*sin(5*wave)+.037*sin(8*wave+.8*h)+.028*sin(13*wave+2*h)
                p=path[j]+(cos(theta)*n[j]+sin(theta)*b[j])*r*(1+ridge)
                if num==0:
                    p[2]=max(0,p[2]) if j else 0.
                c=V([1.,.97,.925])*(.84+ridge*1.22+.075*sin(3*h+theta*2))
                if fracture and j==len(path)-1:
                    p+=t[-1]*(.038*sin(theta*7.0)+.028*cos(theta)+.025*sin(theta*4))
                    c*=.79+.16*sin(theta*8)
                out.point(p,c,(i/steps*(2 if num==0 else 1),h*1.31+num*.27))
            if k: out.row(steps+1)
        out.add(a,name+('_distant' if far else '_rind'),'bark')

def sword(buf,origin,side,forward,bend,width,colours,detail):
    """Shallow folded blade with a hard terminal point."""
    rows=(0.,.22,.50,.81) if detail else (0.,.39,.81)
    across=(-1.,0.,1.) if detail else (-1.,1.)
    rib=unit(np.cross(side,forward))
    c0,c1,c2=colours
    for j,u in enumerate(rows):
        mid=origin+u*forward+u*u*bend
        w=width*(1.0+.15*sin(2*pi*u)-.31*u)
        color=(c0*(1-2*u)+c1*2*u) if u<=.5 else c1*(2-2*u)+c2*(2*u-1)
        for q in across:
            buf.point(mid+w*(side*q+rib*.33*(1-abs(q))),color*(.8 if q==0 else 1.04),((q+1)*.5,u))
        if j: buf.row(len(across))
    end=len(buf.pos)
    buf.point(origin+forward+bend,c2,(.5,1.))
    for j in range(end-len(across),end-1):
        buf.faces.append((j,j+1,end))

def head(buffers,s,num):
    path,t,n,b,dist,rad=s
    rng=np.random.default_rng(num+520)
    U=rng.uniform
    phase=U(0,6)
    scale=U(.86,1.11)
    for dry in (True,False):
        count=round(185*SKIRTS[num]) if dry else 169
        for i in range(count):
            v=(i+.5)/count
            angle=phase+i*GOLD+U(-.095,.095)
            back=.134+SKIRTS[num]*v if dry else .145*v
            d=max(0,dist[-1]-back)
            j=max(0,np.searchsorted(dist,d)-1)
            f=(d-dist[j])/(dist[j+1]-dist[j])
            def lerp(vals):
                return vals[j]*(1-f)+vals[j+1]*f
            axis=unit(lerp(t))
            ray=unit(lerp(n)*cos(angle)+lerp(b)*sin(angle))
            side=unit(np.cross(axis,ray))
            origin=lerp(path)+.78*lerp(rad)*ray
            if dry:
                length=(.36-.14*v)*scale*U(.67,1.39)
                forward=length*(ray*U(.44,.96)-axis*U(.06,.55))
                bend=length*(-ray*U(.29,.54)-.42*axis-.28*UP+side*U(-.18,.18))
                width=U(.013,.024)
                c=V([.28,.15,.066])*U(.39,1.26)+v*V([.021,.026,.03])
                colours=(.21*c,c*.73,c*1.35)
            else:
                tilt=1.87*v**.68+U(-.112,.112)
                length=(.31+.077*sin(pi*v))*scale*U(.75,1.21)
                forward=length*(sin(tilt)*ray+cos(tilt)*axis)
                bend=length*(ray*.048-axis*(.25*v*v)+side*U(-.13,.13))
                width=U(.0105,.0205)*scale
                c=(V([.095,.162,.069])+V([.067,.028,-.021])*v+V([.10,.093,.005])*(1-v)**5)*U(.68,1.28)
                tip=V([.54,.35,.115]) if U(0,1)<.27 else V([.36,.413,.15])
                colours=(.26*c,c,tip)
            # The long outer spines keep identical tips. Inner fibres fall away at distance.
            args=(origin,side,forward,bend,width,colours)
            if not dry and num==0:
                sword(buffers[3],*args,True)
            elif i%12==1 and (dry or v>.38):
                sword(buffers[2],*args,True)
            else:
                sword(buffers[0],*args,True)
                sword(buffers[1],*args,False)

def spindle(buf,start,end,radii,colours,n):
    axis=unit(end-start)
    ref=UP if abs(axis[2])<.85 else V([1.,0.,0.])
    side=unit(np.cross(axis,ref))
    back=np.cross(axis,side)
    for j,(radius,c) in enumerate(zip(radii,colours)):
        u=j/(len(radii)-1)
        for k in range(n+1):
            phi=k*2*pi/n
            buf.point(start+u*(end-start)+radius*(cos(phi)*side+sin(phi)*back),c,(k/n,u))
        if j: buf.row(n+1)

def spring(a,rules):
    # A storm tore out the eastern limb. Rind fibres overhang a recessed heart.
    branch=spine([(.02,-.01,1.37,.127),(.281,-.12,1.39,.121),(.548,-.195,1.32,.108),
                  (.793,-.263,1.434,.086),(.942,-.295,1.644,.084)])
    timber(a,branch,17,'snag',True)
    rules.update(snag_rind=drop(2),snag_distant=show_from(2))
    pts,t,n,b,d,rad=branch
    rng=np.random.default_rng(357)
    U=rng.uniform
    wood=Surface()
    ivory=V([.64,.446,.24])
    anchor=pts[-1]-.068*t[-1]
    spindle(wood,anchor,pts[-1]+.036*t[-1],[.076,.076,.064,.002],
            [.23*ivory,.38*ivory,.72*ivory,.46*ivory],16)
    for i in range(22):
        angle=i*GOLD
        ray=cos(angle)*n[-1]+sin(angle)*b[-1]
        p=anchor+U(.025,.071)*ray
        h=U(.074,.181)+.044*cos(angle)
        spindle(wood,p,p+h*t[-1]+.017*ray,[.012,.009,.0004],
                [.26*ivory,.51*ivory,ivory*U(.65,1.18)],4)
    wood.add(a,'splinters','leaf')
    # Ivory bells on spreading panicle branchlets. Independent seed stream.
    stalk=Surface()
    buds=Surface()
    crown=V(AXES['bole'][-1][:3])
    axis=unit(V([-.153,.022,1.]))
    olive=V([.26,.306,.088])
    cream=V([.954,.885,.62])
    spindle(stalk,crown-.08*axis,crown+.642*axis,[.029,.026,.022,.002],
            [.36*olive,.84*olive,olive,cream],8)
    for i in range(29):
        u=i/29
        theta=GOLD*i
        ray=V([cos(theta),sin(theta),0.])
        side=np.cross(UP,ray)
        base=crown+axis*(.288+.315*u)
        tip=base+ray*U(.118,.186)*(1-u**2)+UP*U(.03,.095)
        spindle(stalk,base,tip,[.007,.005,.003],[olive,olive,cream],4)
        for k in range(7):
            v=(k+1)/7
            bud=base+(tip-base)*v
            direction=unit(.47*ray+side*sin(k*GOLD)+UP*(cos(k*GOLD)+2*u-1))
            opened=1.0-.52*u
            shade=cream*U(.79,1.)*(1-u*.44)+olive*u*.61
            end=bud+direction*U(.04,.064)
            spindle(buds,bud,end,[.004,.017*opened,.022*opened,.012*opened,.0008],
                    [olive,shade*.76,shade,shade*.91,.44*olive],6)
    stalk.add(a,'panicle','leaf')
    buds.add(a,'bells','leaf')

def build(p):
    a=Asset('joshua')
    a.material('bark',roughness=.94,double_sided=True,**bark_maps())
    a.material('leaf',base_color='#FFFFFF',roughness=.75,double_sided=True)
    buffers=[Surface() for _ in range(4)]
    rules={}
    for num,(name,rows) in enumerate(AXES.items()):
        s=spine(rows)
        timber(a,s,num,name)
        rules[name+'_rind']=drop(2)
        rules[name+'_distant']=show_from(2)
        head(buffers,s,num)
    for buf,name in zip(buffers,('spines','needles','thatch','spire')):
        buf.add(a,name,'leaf')
    spring(a,rules)
    a.levels(count=3,spines=drop(1),needles=show_from(1),thatch=drop(2),**rules)
    a.targets(cover_by_band={1:.10,2:.16})
    return a
