"""Mirrored body sculpt in mm. One continuous surface through shoulders and hips."""
import numpy as np

def net(field,axes):
    # Dual grid. Every sign-changing edge contributes one crossing to each adjacent cell.
    inside=field<0
    c=inside[:-1,:-1,:-1]
    changing=np.zeros(c.shape,dtype=bool)
    for i in range(1,8):
        changing|=c!=inside[i&1:(i&1)+c.shape[0],(i>>1)&1:((i>>1)&1)+c.shape[1],(i>>2):(i>>2)+c.shape[2]]
    ijk=np.column_stack(np.where(changing))
    lookup=np.zeros(c.shape,dtype=np.int32)
    lookup[tuple(ijk.T)]=np.arange(len(ijk))
    total=np.zeros((len(ijk),3))
    count=np.zeros(len(ijk))
    faces=[]
    for axis in range(3):
        e=np.eye(3,dtype=int)
        a,b,d=e[axis],e[(axis+1)%3],e[(axis+2)%3]
        l=[slice(None)]*3;r=l.copy()
        l[axis]=slice(0,-1);r[axis]=slice(1,None)
        edge=np.column_stack(np.where(inside[tuple(l)]!=inside[tuple(r)]))
        v0=field[tuple(edge.T)];v1=field[tuple((edge+a).T)]
        cross=edge+(v0/(v0-v1))[:,None]*a
        quad=[]
        for off in (0,b,b+d,d):
            idx=lookup[tuple((edge-off).T)]
            total[idx]+=cross
            count[idx]+=1
            quad.append(idx)
        q=np.array(quad).T
        q[v0>=0]=q[v0>=0,::-1]
        faces.extend([q[:,[0,1,2]],q[:,[0,2,3]]])
    verts=np.column_stack([np.interp(v/count,np.arange(len(axis)),axis)
                           for v,axis in zip(total.T,axes)])
    tris=np.vstack(faces)
    # Tangential smoothing pairs a positive pass with a smaller negative pass.
    a=tris.flatten();b=np.roll(tris,1,axis=1).flatten()
    scale=np.bincount(a)
    for k in [.54,-.39,.56,-.35,.4]:
        other=np.array([np.bincount(a,weights=v[b])/scale for v in verts.T]).T
        verts+=k*(other-verts)
    # Relax outliers perpendicular to the surface, keeping silhouette shrinkage local.
    a=tris.ravel()
    b=np.roll(tris,1,axis=1).ravel()
    count=np.bincount(a)
    for _ in range(4):
        i,j,k=tris.T
        face=np.cross(verts[j]-verts[i],verts[k]-verts[i])
        normals=np.column_stack([np.bincount(a,weights=np.repeat(v,3)) for v in face.T])
        normals/=np.maximum(np.linalg.norm(normals,axis=1)[:,None],1e-9)
        d=verts[b]-verts[a]
        inv=1/np.maximum(np.sum(d*d,axis=1),.1)
        height=np.bincount(a,weights=inv*np.sum(d*normals[a],axis=1))/np.bincount(a,weights=inv)
        verts+=normals*height[:,None]*.67
    return verts,tris

def sculpt(M,f,step):
    H=M['hips'][2];S=M['left_upper_arm'][2];W=S-H
    A,E,R=[M['left_'+k][0] for k in ('upper_arm','lower_arm','hand')]
    ankle=M['left_foot'][0];knee=M['left_lower_leg'][2]
    # Finer cells around the feet, without a seam at the ankle.
    def sampling(a,b,l,r,h):
        # One cell past b, so a coarse step still closes the surface inside the grid.
        return np.r_[np.arange(a,l,step),np.linspace(l,r,int(np.ceil((r-l)/h)),endpoint=False),np.arange(r,b+step,step)].astype(np.float32)
    gx=sampling(0,R+82,step*int((ankle-64)/step),step*int((ankle+71)/step),2.5)
    gy=np.r_[np.arange(-251,-118,3.5),np.arange(-118,211+step,step)].astype(np.float32)
    gz=np.r_[np.arange(-24,54,3),np.arange(54,S+204+step,step)].astype(np.float32)
    grid=np.full((len(gx),len(gy),len(gz)),300.,np.float32)
    def unite(c,span,field,smooth):
        sl=tuple(slice(*np.searchsorted(g,[o-w,o+w])) for g,o,w in zip((gx,gy,gz),c,span))
        u=grid[sl]
        dist=field(gx[sl[0],None,None],gy[None,sl[1],None],gz[None,None,sl[2]])
        u[:]=np.minimum(u,dist)-np.maximum(0,smooth-abs(u-dist))**2/(4*smooth)
    def mass(c,r,s=18,tilt=0,lean=0):
        # An ellipsoid that can tilt sideways and lean forward.
        a,b=np.cos(tilt),np.sin(tilt)
        l,m=np.cos(lean),np.sin(lean)
        def d(x,y,z):
            x=x-c[0];y=y-c[1];z=z-c[2]
            x,z=a*x-b*z,b*x+a*z
            y,z=l*y-m*z,m*y+l*z
            return (np.sqrt((x/r[0])**2+(y/r[1])**2+(z/r[2])**2)-1)*min(r)
        pad=max(r)*1.25+s*2
        unite(c,(pad,pad,pad),d,s)
    def cubic(t,marks,values):
        # Monotone Hermite segments keep the silhouette tangent through every cross section.
        slope=np.diff(values)/np.diff(marks)
        l,r=slope[:-1],slope[1:]
        tangent=np.zeros_like(values)
        tangent[1:-1]=np.divide(2*l*r,l+r,out=np.zeros_like(l),where=l*r>0)
        i=np.clip(np.searchsorted(marks,t)-1,0,len(marks)-2)
        w=marks[i+1]-marks[i]
        u=np.clip((t-marks[i])/w,0,1)
        return values[i]+(values[i+1]-values[i])*u*u*(3-2*u)+w*u*(1-u)*((1-u)*tangent[i]-u*tangent[i+1])
    def form(profile,s=22,arm=False):
        rows=np.array(profile)
        lo=rows[0,0];hi=rows[-1,0]
        def d(x,y,z):
            t,u,v=(x,y,z) if arm else (z,x,y)
            X,Y,a,b=[cubic(t,rows[:,0],p) for p in rows[:,1:].T]
            e=np.sqrt(((u-X)/a)**2+((v-Y)/b)**2)
            return np.maximum((e-1)*np.minimum(a,b),np.maximum(lo-t,t-hi))
        if arm:unite(((lo+hi)/2,0,S),((hi-lo)/2+64,181,179),d,s)
        else:unite((0,0,(lo+hi)/2),(304,234,(hi-lo)/2+75),d,s)
    # Trunk sections from the seat to the shoulders.
    trunk=[(-.184,31,46,35,44,5),(-.145,84,78,87,87,10),(-.063,144,103,148,109,10),
           (.026,154,104,168,112,8),(.105,142,96,164,108,7),(.19,128,84,158,101,4),
           (.286,116,78,158,98,2),(.365,103,75,151,99,0),(.458,112,77,162,102,0),
           (.565,126,86,181,112,3),(.69,140,90,206,122,6),(.80,148,90,222,122,8),
           (.896,156,85,227,113,7),(.966,153,70,216,101,5),(1.018,125,57,179,86,7),
           (1.07,62,44,115,72,11),(1.114,43,39,74,61,10)]
    form([(H+t*W,0,cy,w if f else u,h if f else d) for t,w,h,u,d,cy in trunk])
    form([(S+z,0,y,w if f else u,h if f else d) for z,y,w,h,u,d in [(-15,13,70,61,99,80),(50,10,46,44,69,67),(88,5,43,44,62,59),(136,-2,48,50,67,68),(155,-2,46,46,60,63)]],23)
    if f:
        mass((92,22,S+28),(92,40,27),26,.33)
        mass((70,-72,S-107),(67,54,64),37,-.15)
        mass((113,45,S-75),(57,52,100),31,.32)
        mass((80,73,H-22),(90,67,96),36,-.05)
        mass((127,17,H-43),(51,76,141),47,-.15)
    else:
        # Slope from the neck to the shoulders, and the upper back.
        mass((120,42,S+62),(149,66,47),44,.405)
        mass((119,74,S-45),(108,64,122),31,.37)
        mass((146,72,S-139),(73,50,155),32,.39)
        # A broad chest plane that narrows toward the arm.
        # Shape the field directly so the trunk under it stays continuous.
        j=np.searchsorted(gz,S-235);k=np.searchsorted(gz,S+98)
        x=gx[:,None,None];y=gy[None,:,None];z=gz[None,None,j:k]
        def ramp(v):
            t=np.clip(v,0,1)
            return t*t*(3-2*t)
        rel=z-S
        v=x/253
        centre=ramp((x+4)/33)
        lower=-177+61*v**2+17*np.exp(-(x/57)**2)
        upper=7-36*v+22*v*v
        spread=ramp((rel-lower)/57)*ramp((upper-rel)/67)
        side_fade=ramp((257-x)/93)
        fan=spread*(.78+.22*centre)*side_fade
        edge_fold=np.exp(-((rel+104-0.45*(x-128))/38)**2)*ramp((x-144)/61)*ramp((298-x)/64)
        grid[:,:,j:k]-=ramp(-y/96)*(27*fan+11*edge_fold)
        mass((101,-68,S-12),(105,26,17),22,-.04)
        mass((74,82,H-24),(99,70,105),39)
        mass((116,-26,H+111),(46,54,108),32,.04)
        for j in range(4):
            mass((36,-94+3*j,H+W*.624-j*52),(38,20,32),24)
    # One continuous leg from hip to ankle.
    m=1 if f else 1.13
    h=M['left_upper_leg'][0]
    form([(z,x,y,w*m,d*m) for z,x,y,w,d in [
        (38,ankle,1,32,34),(82,ankle,0,35,41),(123,ankle,3,31,37),(183,ankle,8,33,42),
        (knee-223,ankle-1,12,44,52),(knee-145,ankle-7,13,51,60),(knee-93,ankle-8,6,48,53),
        (knee-35,ankle-9,-8,40,44),(knee,ankle-10,-14,44,51),(knee+57,ankle-10,-9,50,59),
        (knee+133,ankle-14,-5,60,72),(H-215,h+16,0,72,86),(H-109,h+5,7,80,100),
        (H-51,h-1,9,80,102),(H+6,h-12,12,74,88),(H+58,h-29,10,54,69),(H+111,h-48,6,25,36)]],37)
    mass((h+41,-13,H-181),(43*m,63*m,170),37,.055)
    mass((h+10,-46,H-185),(50*m,51*m,166),32,.016)
    mass((ankle-36,-45,knee+86),(33*m,29*m,79),26,.135)
    mass((ankle-10,-51,knee+7),(28,17,36),18)
    mass((ankle-29,46,knee-153),(36*m,38*m,112),25,-.026)
    mass((ankle+17,43,knee-116),(32*m,28*m,94),22)
    # Keep the heel and both sides of the ball of the foot on the ground.
    # The inner arch lifts and the outer edge rolls along the ground.
    length=abs(M['left_toes'][1])/173.48
    def sole(x,y,z,w,l,h,s,lean=0):
        mass((ankle+x*m,y*length,z),(w*m,l*length,h),s,0,lean)
    sole(0,14,36,33,48,43,21)
    sole(-2,30,111,15,16,88,14)
    sole(-26,-4,87,11,17,17,11)
    sole(27,6,75,11,16,19,11)
    sole(-3,-52,58,34,112,27,28,-.388)
    sole(17,-72,26,22,100,23,16,-.042)
    sole(-6,-97,37,34,75,23,16,-.19)
    sole(0,-141,26,49,44,25,14,-.125)
    sole(-30,-152,19,20,31,19,11)
    sole(33,-131,20,15,32,21,11)
    # Toes step back along a sloping arc.
    # The big toe is broader and leans outward.
    toes=[(-35,157,220,13.1,15),(-10,159,217,9.9,12.5),
          (10,156,209,9,11.8),(28,148,196,8.3,11),(43,136,181,7.6,10)]
    for i,(x,start,end,r,h) in enumerate(toes):
        sole(x*.81,-(start-12),26,r+1,31,h+3,8,-.14)
        sole(x,-(start+end)*.5,16.5 if not i else 14,r,(end-start)*.59,h,4,-.058)
        sole(x+(.9 if i==0 else -.8),-end+r*1.1,h,r,r*1.36,h,4)
    # Low ridges along the top of the foot.
    for i in range(4):
        sole((i-1.6)*12,-105+i*3,46,6,51,8,10,-.27)
    # One continuous arm from the shoulder cap to the wrist.
    m=.68 if f else 1
    form([(x,y,S+z,w*m,d*m) for x,y,z,w,d in [
      (A-106,2,-13,46,57),(A-70,5,-10,80,78),(A-33,5,-3,93,88),(A,4,3,94,93),
      (A+46,3,1,85,82),(A+86,3,-6,68,72),(E-96,0,-8,64,69),(E-48,0,-4,55,58),
      (E-4,1,-2,50,51),(E+23,-1,0,56,55),(E+59,-1,0,60,55),(E+110,0,-1,53,50),
      (R-87,-3,-2,44,42),(R-44,-2,-1,36,34),(R-15,0,0,36,29),(R+9,0,0,34,25)]],29 if f else 41,True)
    mass((A-19,1,S+13),(99*m,97*m,90*m),31)
    mass((A+38,-35*m,S+9),(91*m,52*m,63*m),22,.16)
    mass(((A+E)*.5,-42*m,S-12),(97*m,44*m,54*m),23,-.08)
    mass(((A+E)*.5,42*m,S-14),(111*m,50*m,58*m),23,.08)
    mass((E+48,-34*m,S+16),(85*m,33*m,40*m),17,-.06)
    mass((E+53,24*m,S-19),(91*m,36*m,41*m),16,.11)
    # Contoured base layer and sock underneath the feet.
    # Low-pass the distance field before extracting topology. Mirror padding keeps the centre line smooth.
    for j in range(3):
        for ax in (0,1,2):
            front=np.roll(grid,1,axis=ax)
            if ax==0:front[0]=grid[1]
            filtered=(front+grid*2+np.roll(grid,-1,axis=ax))*.25
            if j:filtered[:,:,:24]=grid[:,:,:24]
            grid[:]=filtered
    np.maximum(grid,1.5-gz[None,None,:],out=grid)
    volume=np.concatenate((grid[:0:-1],grid))
    verts,tris=net(volume,(np.r_[-gx[:0:-1],gx],gy,gz))
    # Surface relief in body coordinates. Keep the planes of the trunk.
    u=np.abs(verts[:,0]);x,y,z=verts.T
    def bell(x):return np.exp(-x*x)
    def wave(x):
        t=np.clip(x,0,1)
        return t*t*(3-2*t)
    front=wave((-y-12)/60)
    back=wave((y-18)/54)
    n=H+W*.253
    waist_band=bell((z-n)/126)
    # A shallow dimple at the waist of the fitted base layer.
    y+=front*(6.4*bell(u/8.3)*bell((z-n)/10)-1.6*bell(u/13)*bell((z-n-9)/7))
    if f:
        y-=front*(5.4*bell((z-n+32)/72)*bell(u/78)+3*bell((u-85)/43)*bell((z-H-35)/80))
        y+=back*4*bell(u/25)*bell((z-H-106)/130)
        y-=front*5*bell((u-66)/58)*bell((z-S+118)/54)
    else:
        # Front of the trunk: a centre groove with broad planes on each side.
        y+=front*waist_band*(3*bell(u/11)+3.9*bell((u-68)/12))
        y-=front*bell((u-93)/31)*bell((z-n-8+.85*(u-100))/105)*8
        for j in range(3):
            y-=front*bell((u-139+j*7)/42)*bell((z-S+183+j*28-.39*(u-120))/16)*4.7
        y-=front*bell((u-106)/98)*bell((z-S+97-.15*(u-115))/58)*9.5
        y+=front*bell(u/13)*bell((z-S+85)/72)*4
        # Back of the trunk: a centre groove, shoulder blades and rear shoulders.
        y+=back*(9*bell((u-44)/30)*bell((z-H-236)/200)-6*bell(u/16)*bell((z-H-306)/217))
        y+=back*bell((u-132)/76)*bell((z-S+59-.25*(u-135))/83)*13
        y+=back*bell((u-278)/97)*bell((z-S+9)/82)*8
        z+=wave((z-S+14)/68)*bell((u-101)/67)*bell((z-S-91)/60)*9
        # Sides of the trunk, back of the arms and back of the thighs.
        x+=np.sign(x)*(10*bell((u-183)/60)*bell((z-S+158)/98)
            +6*bell((u-199)/43)*bell((z-H+182)/149))
        y+=back*(9*bell((u-111)/55)*bell((z-H+166)/128)
            +9*bell((u-398)/92)*bell((z-S+13)/64))
        y-=front*bell((u-366)/81)*bell((z-S+10)/45)*10
        y+=front*bell((u-127)/52)*bell((z-S+114)/48)*4
    # A shin plane below the knee, and a thigh plane running into its inner side.
    track=ankle-14-.095*(z-knee)
    y-=front*(4 if f else 7)*bell((u-track-14)/29)*bell((z-knee-163)/112)
    y-=front*3*bell((u-ankle+12)/15)*bell((z-knee+190)/144)
    return verts,tris
