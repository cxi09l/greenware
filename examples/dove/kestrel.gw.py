"""Kestrel 450. +X forward, +Y left, +Z up. Dimensions in metres."""
import numpy as np
from math import pi,cos,sin
from greenware import Asset, mesh, hinge
PARAMS={'paint':'#A32114','seat':.824}
X,Y,Z=np.eye(3)
def unit(v):return v/np.linalg.norm(v)

def build(p):
    a=Asset('kestrel')
    for mat,c,r,m in [('tank',p.paint,.225,.34),('saddle','#352A25',.62,0),
            ('rubber','#1A1819',.87,0),('stripe','#EACCA0',.4,.27),
            ('gunmetal','#303238',.43,.72),('steel','#ABA49B',.325,.82),
            ('bronze','#AD7045',.32,.72),('frame','#4C2826',.26,.57),
            ('lens','#FCDF97',.13,.18),('stop','#ED2510',.19,.05),('silvered','#BAD1DD',.065,.94)]:
        a.material(mat,base_color=c,roughness=r,metallic=m)
    parent=None
    def surface(name,mat,rings,closed=False,crease=52,**kw):
        n=len(rings[0]);verts=np.vstack(rings)
        f=[]
        for j in range(len(rings) if closed else len(rings)-1):
            for i in range(n):
                u,v=j*n+i,j*n+(i+1)%n
                f.extend(((u,v,(v+n)%len(verts)),(u,(v+n)%len(verts),(u+n)%len(verts))))
        if not closed:
            q=len(verts)-n
            for i in range(1,n-1):f.extend([(0,i+1,i),(q,q+i,q+i+1)])
        return a.part(mesh(verts,f,crease_deg=crease),material=mat,group=name,**kw)
    def pipe(name,mat,path,r,n=12,axis=None,**kw):
        pts=np.array(path,float);rings=[]
        for j,c in enumerate(pts):
            d=unit(pts[min(j+1,len(pts)-1)]-pts[max(0,j-1)])
            if axis is None:axis=Z if abs(d[2])<.91 else X
            side=unit(np.cross(d,axis));axis=np.cross(side,d)
            radius=r[j] if isinstance(r,list) else r
            rings.append([c+radius*(axis*cos(t)+side*sin(t)) for t in np.arange(n)*2*pi/n])
        return surface(name,mat,rings,**kw)
    def rod(mat,A,B,r,n=12,**kw):
        return pipe('hardware',mat,[A,B],r,n,**kw)
    def ring(mat,centre,major,width,depth,N=48,M=8,**kw):
        rings=[]
        for t in np.arange(N)*2*pi/N:
            e=cos(t)*X-sin(t)*Z
            rings.append([centre+e*(major+width*cos(v))+Y*depth*sin(v) for v in np.arange(M)*2*pi/M])
        return surface('rim',mat,rings,True,**kw)
    def sculpt(name,mat,rows):
        def u(x):return np.sign(x)*abs(x)**.72
        surface(name,mat,[[[x,w*u(cos(t)),z+h*u(sin(t))] for t in np.arange(24)*pi/12] for x,z,w,h in rows])
    for sign in [-1,1]:
        hub=X*(.702*sign)+Z*.315
        axle='front' if sign==1 else 'rear'
        w=rod('gunmetal',-Y*.094,Y*.094,.051,20,at=hub,key='roll_'+axle,moves=hinge('+y',(-180,180)))
        thickness=.061 if sign==1 else .078
        ring('rubber',0*X,.267,.048,thickness,64,14,on=w)
        ring('gunmetal',0*X,.219,.013,thickness*.85,64,8,on=w)
        for side in [-1,1]:
            ring('bronze',Y*side*thickness*.78,.222,.0042,.004,64,6,on=w)
            ring('rubber',Y*side*thickness*.973,.265,.004,.003,56,6,on=w)
        for j in range(7):
            t=j*2*pi/7
            for s in (-1,1):
                A=.046*(cos(t)*X+sin(t)*Z)
                B=.214*(cos(t+s*.18)*X+sin(t+s*.18)*Z)
                rod('gunmetal',A+.025*s*Y,B,.009,7,on=w)
        r=.142 if sign>0 else .112
        y=-.080*Y
        ring('steel',y,r-.018,.018,.005,56,8,on=w)
        for j in range(8):
            t=j*pi/4
            e=cos(t)*X+sin(t)*Z
            rod('gunmetal',y+.034*e,y+(r-.032)*e,.008,7,on=w)
            rod('steel',y+.067*e-Y*.011,y+.067*e,.005,6,on=w)
        rod('bronze',hub+[-.101,-.088,.032],hub+[-.072,-.088,.097],.029)
        for s in (-1,1):
            rod('steel',hub+.083*Y*s,hub+.116*Y*s,.021,8)
            if sign>0:
                pt=hub+Y*.093*s
                rod('gunmetal',pt,pt+[-.132,0,.32],.031)
                rod('bronze',pt+[-.126,0,.305],pt+[-.301,0,.738],.023)
                rod('steel',pt+[-.122,0,.296],pt+[-.134,0,.326],.034)
                for dz in (.60,.696):
                    rod('gunmetal',pt+[-dz*.41,0,dz],hub+[-dz*.41,0,dz],.039)
            else:
                rod('gunmetal',hub+Y*.098*s,[-.14,.10*s,.436],.035)
                rod('frame',[-.16,.098*s,.435],[-.56,.099*s,.757],.019)
        # Rolled mudguard, with thickness at the lip.
        if sign>0:
            rings=[]
            for t in np.linspace(-.73,1.17,28):
                radial=-sin(t)*X+cos(t)*Z
                rings.append([hub+Y*v+radial*(.356-.014*(v/.075)**2+h) for v,h in
                          [(-.077,-.004),(-.055,0),(0,0),(.055,0),(.077,-.004),(.077,-.012),(0,-.009),(-.077,-.012)]])
            surface('mudguard','tank',rings)
    # Exposed, finned V twin and headers.
    crank=np.array([.024,0,.406])
    rod('gunmetal',crank-Y*.16,crank+Y*.16,.136,32)
    for s in (-1,1):
        rod('bronze',crank+s*Y*.152,crank+s*Y*.177,.094,28)
        rod('gunmetal',crank+s*Y*.176,crank+s*Y*.186,.067,24)
        for t in np.arange(8)*pi/4:
            pt=crank+.079*(X*cos(t)+Z*sin(t))
            rod('steel',pt+Y*.174*s,pt+Y*.183*s,.006,6)
        d=unit(np.array([s*.53,0,.86]))
        c=crank+Y*s*.026
        rod('gunmetal',c,c+.338*d,.092,18)
        for k in range(9):
            base=c+(.143+.018*k)*d
            rod('steel',base,base+.007*d,.112,16)
        rod('gunmetal',c+.296*d,c+.35*d,.107,16)
        rod('bronze',c+.337*d,c+.357*d,.096,16)
        pipe('exhaust','bronze',[c+.275*d-Y*.078*s,[.222*s,-.16*s,.557],[.27*s,-.198*s,.46],[(.28 if s==1 else -.30),-.20*s,.355],*([[.212,-.20,.266],[-.08,-.20,.237]] if s==1 else []),[-.35,-.20*s,.266]],.021,14)
        A=np.array([-.345,-.2*s,.266])
        B=np.array([-.878,-.217*s,.436])
        pipe('silencer','gunmetal',[A,A+.14*(B-A),A+.86*(B-A),B],[.028,.054,.059,.048],18)
        rod('steel',B-.14*(B-A),B-.1*(B-A),.061,18)
        rod('steel',B-.01*(B-A),B+.055*(B-A),.037,18)
        rod('rubber',B+.055*(B-A),B+.061*(B-A),.029,18)
        pipe('cradle','frame',[[-.41,.10*s,.708],[-.226,.132*s,.388],[-.124,.138*s,.251],[.233,.135*s,.25],[.355,.113*s,.53],[.366,.066*s,.875]],.022)
        pipe('subframe','frame',[[-.69,.078*s,.781],[-.56,.099*s,.757],[-.41,.11*s,.708],[-.24,.096*s,.702],[-.112,.075*s,.708],[.12,.081*s,.751],[.39,.054*s,.889]],.018)
        rod('steel',[-.174,.129*s,.378],[-.174,.263*s,.378],.017)
        rod('rubber',[-.174,.175*s,.378],[-.174,.268*s,.378],.022)
        # Twin coil-over shocks and passenger pegs.
        lo=np.array([-.578,.123*s,.35]);hi=np.array([-.375,.117*s,.707])
        rod('steel',lo,hi,.023)
        d=unit(hi-lo);e=np.cross(d,Y)
        pipe('spring','tank',[lo+(hi-lo)*(.10+.76*t)+.041*(cos(t*18*pi)*e+sin(t*18*pi)*Y) for t in np.linspace(0,1,126)],.007,7)
    sculpt('cell','tank',[(-.145,.783,.072,.037),(-.05,.816,.132,.079),(.113,.864,.18,.113),(.24,.888,.182,.123),(.339,.891,.137,.094),(.397,.88,.062,.044)])
    # Recessed locking filler and its fasteners.
    rod('gunmetal',[.205,0,.994],[.205,0,1.014],.058,36)
    rod('steel',[.205,0,1.012],[.205,0,1.018],.054,36)
    rod('gunmetal',[.205,0,1.017],[.205,0,1.019],.039,32)
    rod('steel',[.205,0,1.018],[.205,0,1.021],.035,32)
    rod('gunmetal',[.198,0,1.021],[.212,0,1.021],.002,8)
    for t in np.arange(6)*pi/3:
        pt=np.array([.205+.046*cos(t),.046*sin(t),1.017])
        rod('gunmetal',pt,pt+.002*Z,.003,6)
    # A stepped foam pan with a rolled welt and ribbed rider pad.
    pan=[(-.756,.036,.054,.015),(-.731,.039,.105,.042),(-.676,.043,.143,.056),
         (-.588,.032,.156,.062),(-.531,.013,.156,.066),(-.486,-.016,.153,.065),
         (-.415,-.04,.147,.059),(-.32,-.048,.14,.053),(-.245,-.05,.13,.05),
         (-.175,-.045,.114,.05),(-.134,-.033,.102,.051),(-.088,-.015,.087,.044)]
    sculpt('seat','saddle',[(x,p.seat+z,w,h) for x,z,w,h in pan])
    for s in (-1,1):
        pipe('welt','saddle',[[x,s*w*.779,p.seat+z+h*.779] for x,z,w,h in pan],.003,7)
    for x in np.linspace(-.427,-.192,8):
        z,w,h=[np.interp(x,*[np.array(pan)[:,i] for i in (0,j)]) for j in [1,2,3]]
        pipe('pleat','saddle',[[x,w*t,p.seat+z+h*(1-abs(t)**(2/.72))**.36-.001] for t in np.linspace(-.77,.77,10)],.003,6)
    sculpt('tail','tank',[(-.819,.781,.063,.026),(-.768,.791,.104,.044),(-.69,.785,.134,.042),(-.598,.773,.144,.042),(-.43,.731,.129,.028)])
    sculpt('housing','gunmetal',[(-.842,.783,.068,.026),(-.818,.783,.082,.031),(-.789,.783,.085,.029)])
    sculpt('brake','stop',[(-.851,.784,.059,.014),(-.845,.784,.068,.019),(-.838,.784,.071,.019)])
    for s in (-1,1):
        rod('gunmetal',[-.776,.063*s,.764],[-.803,.149*s,.744],.009)
        rod('gunmetal',[-.787,.15*s,.744],[-.823,.15*s,.744],.021)
        rod('lens',[-.823,.15*s,.744],[-.833,.15*s,.744],.018)
        # Swept bar, alloy clamp, switch block, grip collars, end weight and lever.
        pipe('bar','steel',[[.392,0,1.031],[.389,.103*s,1.034],[.349,.185*s,1.102],[.316,.26*s,1.111],[.282,.397*s,1.11]],.013)
        rod('gunmetal',[.401,.073*s,.99],[.388,.073*s,1.052],.021)
        rod('steel',[.388,.073*s,1.05],[.388,.073*s,1.057],.009,6)
        rod('gunmetal',[.343,.202*s,1.106],[.326,.261*s,1.11],.031,16)
        rod('stop',[.304,.224*s,1.12],[.309,.24*s,1.123],.007,8)
        A=np.array([.317,.26*s,1.111]);D=np.array([-.034,.134*s,-.001])
        rod('rubber',A,A+D,.02,20)
        for t in (0,.94):
            rod('steel',A+t*D,A+(t+.045)*D,.022,16)
        rod('gunmetal',A+.99*D,A+1.12*D,.019,16)
        pipe('lever','steel',[[.341,.216*s,1.119],[.386,.245*s,1.123],[.39,.27*s,1.117],[.354,.387*s,1.096]],[.011,.009,.008,.005],9)
        rod('steel',[.354,.382*s,1.097],[.352,.394*s,1.095],.009)
        pipe('cable','rubber',[[.35,.221*s,1.112],[.423,.209*s,1.1],[.462,.118*s,1.048],[.44,.106*s,.951]],.004,8)
        # Back-mounted ball joint. The bent stem stays forward of the silvered surface.
        C=np.array([.345,.389*s,1.261])
        N=unit(np.array([1.,.18*s,-.095]))
        pipe('mirror_stay','gunmetal',[[.346,.218*s,1.117],[.352,.218*s,1.159],[.381,.249*s,1.199],[.396,.337*s,1.237],C+.041*N],[.01,.008,.006,.006,.007],10)
        rod('steel',[.346,.218*s,1.132],[.35,.218*s,1.155],.013,6)
        rod('gunmetal',C+.02*N,C+.05*N,.013)
        pipe('mirror_shell','gunmetal',[C+t*N for t in [-.003,.004,.016,.027,.032]],[.064,.067,.062,.044,.016],36)
        rod('silvered',C-.005*N,C-.002*N,.059,40)
        rod('steel',[.55,0,.84],[.55,.187*s,.84],.011)
        rod('lens',[.538,.188*s,.84],[.582,.188*s,.84],.023)
    rod('gunmetal',[.39,0,.906],[.556,0,.906],.102,32)
    rod('steel',[.549,0,.906],[.583,0,.906],.107,32)
    rod('lens',[.58,0,.906],[.592,0,.906],.089,32)
    rod('gunmetal',[.386,0,.968],[.351,0,1.054],.061,24)
    rod('rubber',[.352,0,1.052],[.349,0,1.058],.054,24)
    return a
