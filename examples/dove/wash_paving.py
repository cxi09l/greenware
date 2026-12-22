"""Match the culvert deck. Closed cross sections for both road approaches."""
import numpy as np
from greenware import mesh
from wash_land import step,E,ROAD

def highways(a):
    rng=np.random.default_rng(552)
    profile=np.array([-2.75,-2.68,-2.44,-2.15,-1.52,-.69,-.24,0,.24,.69,1.52,2.15,2.44,2.68,2.75])
    nx,ny=129,len(profile)
    for sign,name in ((-1,"west"),(1,"east")):
        xs=np.linspace(4.795,E+.004,nx)*sign
        if sign<0:
            xs=xs[::-1]
        X,Y=np.meshgrid(xs,profile,indexing="ij")
        t=step(np.abs(X),4.81,6.38)
        Y=Y+np.sign(Y)*t*step(np.abs(Y),2.64,2.75)*rng.uniform(-.047,.035,size=Y.shape)
        crown=.039*(1.-np.abs(Y)/2.75)
        rut=.012*np.exp(-((np.abs(Y)-2.13)/.23)**2)+.009*np.exp(-((np.abs(Y)-.69)/.24)**2)
        Z=ROAD+t*(crown-rut+.006*np.sin(1.8*X)+rng.uniform(-.002,.002,size=X.shape))
        surface=np.stack((X,Y,Z),axis=-1).reshape(-1,3)
        uv=np.stack((X/9.6+.5,.5+Y/5.5),axis=-1).reshape(-1,2)
        n=len(surface)
        ids=np.arange(n).reshape(nx,ny)
        rim=np.r_[ids[:-1,0],ids[-1,:-1],ids[:0:-1,-1],ids[0,:0:-1]]
        underside=surface[rim].copy()
        underside[:,1]=profile[rim%ny]*.988
        underside[:,2]=ROAD-.211
        pos=np.vstack((surface,underside,[(xs[0]+xs[-1])/2,0,ROAD-.211]))
        uv=np.vstack((uv,uv[rim]+np.array([.013,.029]),[.5,.5]))
        colors=np.ones_like(pos)
        colors[n:]=[.42,.382,.331]
        for i in range(4):
            colors[ids[:,i]]*=.91+.03*i
            colors[ids[:,-1-i]]*=.91+.03*i
        faces=[]
        for i in ids[:-1,:-1].ravel():
            faces.extend(((i,i+ny,i+1),(i+1,i+ny,i+ny+1)))
        for j,i in enumerate(rim):
            k=(j+1)%len(rim)
            faces.extend(((i,j+n,rim[k]),(rim[k],j+n,k+n),(k+n,j+n,len(pos)-1)))
        a.part(mesh(pos,np.array(faces),uv0=uv,colors=colors,crease_deg=47),
               group=name+"_approach",material="bitumen")
