"""Crown tufts, yucca rosettes and standing dry needlegrass beneath the supplied specimens."""
from math import pi
import numpy as np
from greenware import mesh
from wash_land import E,N,SEA,bend,field,step

def foliage(a,g,spots):
    a.material('cuticle',base_color='#FFFFFF',double_sided=True,roughness=.69)
    for n,total,seed,group in ((41,780,443,'rosettes'),(19,3160,834,'needlegrass')):
        yucca=n>30
        rng=np.random.default_rng(seed)
        x=rng.uniform(-E,E,total)
        y=rng.uniform(-N,N,total)
        r=rng.uniform(.32,.81,total) if yucca else rng.uniform(.12,.44,total)
        # Clumped, open plant communities on fans and crests. Both versions use the
        # future water envelope as the exclusion zone for colonising seedlings.
        strip=abs(x-bend(y))
        abundance=.94*field(x,y,3.3,212)+.65*field(x,y,1.21,117)+.28*field(x,y,.73,293)
        zone=(abs(x)+r<E-.10)&(abs(y)+r<N-.10)&(abs(y)-r>3.54)
        zone&=((abs(x)-r>5.18)|(abs(y)-r>6.07))&(strip-r>1.92)
        zone&=(y>-7.7)|(y<-14.4)|(x-bend(y)>-.56)|(x-bend(y)<-3.1)
        zone&=abundance>(.30 if yucca else .11)
        possible=np.flatnonzero(zone)
        ids=[]
        for i,pt in zip(possible,g.points(np.column_stack((x[possible],y[possible])))):
            if pt.z<SEA+.1 or pt.normal[2]<.74 or not spots.free(x[i],y[i],r[i]*.54):
                continue
            ids.append(i)
            spots.reserve(x[i],y[i],r[i]*.54)
        if not ids:
            continue
        x,y,r=x[ids],y[ids],r[ids]
        count=len(x)
        angles=rng.uniform(0,2*pi,(count,1))+np.arange(n)*2*pi/n
        angles+=rng.uniform(-.12,.12,(count,n))*2*pi/n
        along=np.stack((np.cos(angles),np.sin(angles),np.zeros_like(angles)),axis=-1)
        side=np.stack((-np.sin(angles),np.cos(angles),np.zeros_like(angles)),axis=-1)
        radius=r[:,None,None]
        foot=.093*radius*along
        base_xy=foot[:,:,:2]+np.column_stack((x,y))[:,None,:]
        foot_z=np.array([p.z for p in g.points(base_xy.reshape(-1,2))]).reshape(count,n)
        assert foot_z.min()>SEA, group
        root=np.stack((base_xy[:,:,0],base_xy[:,:,1],foot_z-.019),axis=-1)
        up=np.array([0.,0.,1.])
        fall=rng.random((count,n,1))
        length=radius*rng.uniform(.56,1.,(count,n,1))
        reach=length*(.13+.81*fall)
        height=length*(1.22-.99*fall)
        lean=rng.uniform(-.039,.039,(count,n,1))*reach
        center=root+up*(height*.64+length*.12)+along*reach*.34
        tip=root+up*height+along*reach+lean*side
        if yucca:
            palm=rng.uniform(.69,1.12,(count,1,1))
            tint=np.where(fall>.82,[.52,.29,.119],[.235,.299,.121])*palm
            tint+=np.array([.065,.095,.032])*(1-fall)
        else:
            fresh=rng.uniform(0,1,(count,1,1))
            tint=[.69,.49,.224]-fresh*[.42,.18,.098]
        tint=tint*rng.uniform(.62,1.16,(count,n,1))
        # A folded, keeled blade with a bright edge and bleached needle.
        bw=radius*(.005 if yucca else .011)
        w=radius*(.016 if yucca else .013)*rng.uniform(.78,1.11,(count,n,1))
        w=np.minimum(w,(.093*radius+reach*.34)*(2.22/n))
        pos=np.stack((root-side*bw,root+side*bw,center-side*w,
                      center-along*w*.55,center+side*w,tip),axis=2)
        c=np.stack((tint*.26,tint*.37,tint,tint*.81,tint*1.21,
                    .75*tint+[.30,.224,.108]),axis=2)
        ids=np.arange(count*n).reshape(-1,1,1)*6+np.array([
            (0,1,3),(0,3,2),(3,1,4),(2,3,5),(3,4,5)])
        a.part(mesh(pos.reshape(-1,3),ids.reshape(-1,3),colors=np.clip(c.reshape(-1,3),0,1),
                    two_sided=True),group=group,material='cuticle')
