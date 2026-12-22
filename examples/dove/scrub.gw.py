"""Desert wash, Larrea. A single clump rooted at z=0, in metres."""
from math import cos, sin, tau
from random import Random
import numpy as np
from greenware import Asset, mesh, drop, show_from

PARAMS = {"seed": 81063}
UP = np.array([0., 0., 1.])

def unit(v):
    return v / np.linalg.norm(v)

def xy(a):
    return np.array([cos(a), sin(a), 0.])

def frame(d):
    e = unit(np.cross(d, UP if abs(d[2]) < .96 else xy(0)))
    return e, np.cross(d, e)

def spoke(axes, a):
    return axes[0]*cos(a) + axes[1]*sin(a)

def dye(s):
    rgb = np.array(bytes_to_rgb(s)) / 255
    return ((rgb+.055)/1.055)**2.4

def bytes_to_rgb(s):
    return list(bytes.fromhex(s))

class Batch:
    def __init__(self):
        self.p, self.f, self.c, self.uv = [], [], [], []

    def vert(self, p, c, uv):
        self.p.append(p)
        self.c.append(c)
        self.uv.append(uv)

    def submit(self, a, group, material):
        a.part(mesh(np.array(self.p), np.array(self.f, dtype=np.uint32),
                    colors=np.clip(self.c, 0, 1), uv0=np.array(self.uv)),
               group=group, material=material)

    def stem(self, path, size, sides, pigment, phase):
        last = None
        length = 0.
        base = len(self.p)
        for i, pt in enumerate(path):
            d = unit(path[min(i+1,len(path)-1)] - path[max(i-1,0)])
            if last is None:
                u = frame(d)[0]
            else:
                u = unit(last - d * (last @ d))
                length += np.linalg.norm(pt-path[i-1])
            last, v = u, np.cross(d,u)
            for j in range(sides+1):
                angle = tau*j/sides
                ray = u*cos(angle)+v*sin(angle)
                rib = sin(3*angle + phase + .4*i)
                self.vert(pt + ray*size[i]*(1+.082*rib),
                          pigment*(.91+.19*rib+.13*sin(phase+2*i)),
                          (j/sides, phase + length*5))
                if i and j:
                    t = len(self.p)-1
                    b = t-sides-1
                    self.f.extend([(b-1,b,t),(b-1,t,t-1)])
        top = len(self.p)-sides-1
        for j in range(1,sides-1):
            self.f.extend([(base,base+j+1,base+j),(top,top+j,top+j+1)])

    def blade(self, root, fwd, wide, curl, tint, tip, simple=False):
        k = len(self.p)
        self.vert(root, tint*.58, (.5,0.))
        if simple:
            for t,w in ((.34,-1.03),(.78,-.88),(1.,0.),(.78,.88),(.34,1.03)):
                self.vert(root+t*fwd+w*wide+t*t*curl, tint*(1-t)+tip*t, (.5+.48*w,t))
            self.f.extend((k,k+i,k+i+1) for i in range(1,5))
            return
        for i,(t,width) in enumerate(((.19,.64),(.48,1),(.78,.82),(.94,.45))):
            for w in (-1,0,1):
                lift = w*w*.07 + w*(t-.4)*.14
                p = root + fwd*t + wide*(w*width) + curl*(t*t+lift)
                c = tint*(1-t*t)+tip*t*t
                self.vert(p, c*(1.16 if w==0 else .93), (.5+.48*w*width,t))
            m = len(self.p)-2
            if i:
                self.f.extend([(m-4,m-1,m),(m-4,m,m-3),(m-3,m,m-2),(m-2,m,m+1)])
            else:
                self.f.extend([(k,m-1,m),(k,m,m+1)])
        self.vert(root+fwd+curl, tip, (.5,1.))
        self.f.extend([(m-1,m+2,m),(m,m+2,m+1)])

def grain(seed):
    """Longitudinal checks, old streaks, chalky flecks."""
    r = np.random.default_rng(seed)
    v,u = np.mgrid[0:512,0:512] / 512
    x = u + .009*np.sin(tau*(5*u+v)) + .0017*np.sin(tau*(21*u-3*v))
    g = .68+.13*np.cos(tau*(9*x+v))+.066*np.cos(tau*37*x)
    g -= .29*np.maximum(0,np.sin(tau*(19*x-v)))**10
    g += .09*np.sin(tau*(79*x+3*v)) + r.normal(0,.058,x.shape)
    return (255*np.clip(g[:,:,None]*np.array([1.,.99,.95]),.12,1)).astype('uint8')

def bloom(a, shoots, seed):
    """The first scattered bloom after a shower, among old woolly core."""
    rnd = Random(seed+9321)
    u = rnd.uniform
    for tip, axis in shoots:
        chance = rnd.random()
        if chance > .41:
            continue
        flower = chance < .28
        out = unit(axis + xy(u(0,tau))*.54 + UP*(.45 if flower else -.22))
        head = tip + out*u(.006,.014)
        axes = frame(out)
        phase = u(0,tau)
        core = Batch()
        core.stem([tip,head],[.00049,.00034],4,dye("7d7226"),phase)
        if flower:
            gold = dye(rnd.choice(["ffd322","ffd815","ffbf0c"]))
            core.stem([head,head+.0026*out],[.002,.0014],7,dye("bd6108"),phase)
            for j in range(5):
                ray = spoke(axes,phase+j*tau/5)
                side = np.cross(out,ray)
                blade = u(.0091,.0127)*(ray+.25*side+u(.28,.65)*out)
                core.blade(head,blade,.0045*side,.0035*out-.002*side,
                             dye("e58604"),gold)
            for j in range(10):
                s = spoke(axes,phase+j*tau/10)
                base = head + .0015*out
                end = base+out*u(.002,.004)+s*u(.0011,.0026)
                core.stem([base,end,end+.001*out],[.00019,.00051,.00024],
                          3,dye("e99b0a" if j%2 else "ffe44e"),j)
        else:
            # Five furred lobes converging on the dry style.
            for j in range(5):
                ray = spoke(axes,phase+j*tau/5)
                mid = head+.003*ray+.004*out
                core.stem([head,mid,head+.008*out+.0014*ray],
                           [.00053,.00345,.00108],6,dye("e1ce9e"),phase+j)
                for strand in range(6):
                    bristle = unit(ray+.85*spoke(axes,u(0,tau))+u(-.63,1.)*out)
                    w = .0006*unit(np.cross(bristle,out))
                    i = len(core.p)
                    core.vert(mid-w,dye("ba9459"),(0.,0.))
                    core.vert(mid+w,dye("ba9459"),(1.,0.))
                    core.vert(mid+u(.0035,.005)*bristle,dye("faf0cf"),(.5,1.))
                    core.f.append((i,i+1,i+2))
            core.stem([head,head+.011*out],[.00068,.00027],4,dye("a67641"),phase)
        core.submit(a,"blossom" if flower else "pods","resin")


def build(p):
    a = Asset("scrub")
    a.material("bark",base_color="#ffffff",roughness=.91,base_map=grain(p.seed))
    a.material("resin",base_color="#ffffff",roughness=.43,double_sided=True)
    def stem(*args):
        wood = Batch()
        wood.stem(*args)
        wood.submit(a,"branches","bark")

    def flush(pair, level):
        full,proxy = pair
        if full.p:
            full.submit(a,"leaf"+str(level),"resin")
            proxy.submit(a,"blade"+str(level),"resin")
    rnd = Random(p.seed)
    u = rnd.uniform
    shoots = []
    # The open centre and uneven basal stems leave room for old, broken wood.
    for limb in range(13):
        az = limb*2.39996 + u(-.31,.31)
        ray = xy(az)
        old = limb in (1,5,7,10)
        h = u(.29,.60) if limb < 9 else u(.54,.71)
        extent = u(.28,.49) if limb < 9 else u(.05,.22)
        root = ray*u(.012,.065)
        path = [root]
        for j in range(1,11):
            t = j/10
            sweep = extent*(t**.84) + .032*sin(t*6+az)
            point = root+ray*sweep + xy(az+1.57)*.069*sin(t*5+az)*t
            point += UP*h*(.76*t+.24*t*t) + xy(u(0,tau))*u(.004,.021)
            path.append(point)
        r = u(.009,.017)
        stem(path,[.0012+r*(1-j/10)**1.6 for j in range(11)],10,
                  dye("c0ad96" if old else "a18771"),az)
        for j in (2,4,5,6,7,8,10):
            angle = az + (-1)**j*u(.55,2.0)
            dead = old and rnd.random()<.78 or rnd.random()<.11
            step = unit(.33*ray + xy(angle)*u(.25,1.35)+UP*u(.3,1.5))
            reach = u(.125,.325)*(1.1-.035*j)
            branch = [path[j]]
            for q in range(6):
                step = unit(step+xy(u(0,tau))*.39+UP*.065)
                branch.append(branch[-1]+step*reach/6)
            stem(branch,[.0032,.0028,.0023,.002,.0017,.0012,.0007],6,
                      dye("c0aa97" if dead else "ad8b6f"),angle)
            for k in (1,2,3,4,5,6):
                local = unit(branch[k]-branch[k-1])
                fork = spoke(frame(local),k*2.39996+angle)
                axis = unit(local*u(.65,1.3)+fork*u(.45,1.15)+UP*u(.08,.53))
                tip = branch[k]
                bare = dead or rnd.random()<.081
                n = rnd.randint(4,8)
                dl = u(.008,.017)
                twig = [tip]
                for t in range(n):
                    axis = unit(axis + .24*xy(u(0,tau)) + .04*UP)
                    twig.append(twig[-1]+axis*dl)
                stem(twig,np.linspace(.00112,.00039,n+1),4,
                          dye("c6b59f" if bare else "c1a05e"),angle+k)
                if bare:
                    continue
                shoots.append((twig[-1],axis))
                stress = u(.05,.58) if not old else .7
                green = dye(rnd.choice(["525e25","556323","697425","424e1b","455727","72702b"]))
                foliage = [[Batch(),Batch()],[Batch(),Batch()]]
                for t in range(1,n+1):
                    if t % 3 == 1 and t > 1:
                        flush(foliage[0],1)
                        foliage[0] = [Batch(),Batch()]
                    if t<n-1 and rnd.random()<stress*.73:
                        continue
                    side = spoke(frame(axis),angle+t*1.57)
                    for sign in (-1,1):
                        dry = rnd.random()<stress*.52
                        tint = dye(rnd.choice(["ac812d","966331","92732e","b79145"])) if dry else green
                        main = unit(side*sign+axis*u(.25,1.4))
                        cross = unit(np.cross(axis,main))
                        scale = u(.008,.0145)
                        for b in (-1,1):
                            leaf = unit(main + b*u(.26,.42)*cross)
                            span = unit(np.cross(np.cross(leaf,cross),leaf))
                            up = np.cross(leaf,span)
                            base = twig[t]+b*cross*.00026
                            colour = tint*u(.7,1.24)
                            end = colour*.46 + dye("cd9836" if dry else "94a13b")*.54
                            pair = foliage[int(rnd.random()<.32)]
                            args = base,leaf*scale,span*scale*u(.207,.269),up*scale*u(-.37,.24),colour,end
                            pair[0].blade(*args)
                            pair[1].blade(*args,simple=True)
                flush(foliage[0],1)
                flush(foliage[1],2)
    rules = {}
    for i in (1,2):
        rules["leaf"+str(i)] = drop(i)
        rules["blade"+str(i)] = show_from(i)
    bloom(a, shoots, p.seed)
    a.levels(count=3,**rules)
    a.targets(cover_by_band={1:.10,2:.16})
    return a
