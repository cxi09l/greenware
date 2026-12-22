"""Silt, desert pavement, wind-stripped ledges and habitat. Metres, +Z up."""
import numpy as np

E, N, SPACING = 20, 16, .125
SEA = .100
ROAD = 2.670

def step(v, lo, hi):
    f = np.clip((v-lo)/(hi-lo),0.,1.)
    return f*f*(3-2*f)

def field(x,y,d,seed):
    """Fixed lattice in world space. Do not draw random numbers per mesh."""
    table = np.random.default_rng(seed).uniform(-1.,1.,(256,256))
    x,y = x/d,y/d
    i,j = np.floor(x).astype(int),np.floor(y).astype(int)
    u,v = step(x-i,0,1),step(y-j,0,1)
    k,m=(i+1)%256,(j+1)%256
    i,j=i%256,j%256
    return ((1-v)*((1-u)*table[j,i]+u*table[j,k])
            +v*((1-u)*table[m,i]+u*table[m,k]))

def bend(y):
    s=np.maximum(abs(y)-5.9,0.)
    return step(s,0.,1.9)*(1.21*np.sin(s*.67+np.sign(y)*.22)
        + .41*np.sin(s*1.42+.36) + .22*np.sin(s*2.24))

def section(x,y):
    s=step(abs(y),5.7,8.2)
    dx=x-bend(y)
    width=.58+s*(.22+.19*np.cos(y*1.88)+.14*np.sin(y*.48))
    return dx/width

def features(x,y):
    f=field(x,y,2.3,118)
    fractured=field(x,y,.49,31)
    mica=field(x,y,.17,289)
    dx=x-bend(y)
    r=abs(dx)
    # Branching gullies retreat across the apron of each bank.
    fan1=abs(y-(-9.2-.42*r+1.55*np.sin(.82*r+.56)+.46*f))
    fan2=abs(y-(10.8+.19*r+1.21*np.sin(.91*r)+.36*fractured))
    fan3=abs(y-(-14+.25*r-.9*np.cos(.79*r)-.54*f))
    incise=1-step(np.minimum(np.minimum(fan1,fan2),fan3),.09,1.22)
    d=r+.57*fractured+1.23*f-.79*incise
    return f,fractured,mica,d,incise

def height(x,y,wet):
    f,b,m,d,incise=features(x,y)
    r,s=abs(x),abs(y)
    dx=x-bend(y)
    u=abs(section(x,y))
    # Soft floodplain with braided, slightly combed deposits.
    gravel=.19+.039*f+.022*b+.012*m+.017*np.sin(8.*dx+.56*y+f)
    channel=gravel+.145*step(abs(dx),.96,4.)+.04*np.sin(4*dx+.6*y)
    if wet:
        relief=step(u+.12*b+.08*m,.28,1.50)
        channel-=.232*(1-relief)
        # Vestiges of a secondary braid with a bar between it and the main run.
        braid=abs(dx+1.58+.68*np.cos(y*1.47)+.26*b)
        channel-=.175*(1-step(braid,.09,.65))*step(-y,7.,8.6)*(1-step(-y,12.8,14.6))
    # Caliche caps step above recessed beds. Dipping dry shelves vary between banks.
    scarp=(.85*step(d,2.5,6.4)+.83*step(d,4.9,6.3)+.27*step(d,6.6,8.6)
           +.96*step(d,8.8,10.4)+.47*step(d,10.4,14.9))
    rise=step(d,2.8,7.2)
    back=step(y,7.5,14.9)
    shelf=rise*(.49*f+.155*b+.056*m-.46*incise+
               back*(.92+.76*np.cos(.61*x)+1.65*step(d,10.,14.)))
    z=channel+scarp+shelf
    # Match the buried toe of the supplied silt at either cut at |y| = 6 m.
    sill=-.046+.19*step(r,.34,1.14)+.015*b+.008*m
    blend=step(np.maximum(s-5.92,r-4.71),0,.95)
    z=sill*(1-blend)+z*blend
    # Fill beside the barrel and under both graded gravel shoulders. Never seal its mouths.
    slope=step(r,4.76,9.5)
    approach=2.563+.009*m+.017*b
    shoulder=approach-(1-slope)*np.clip((s-3.15)*.896,0,2.38)
    shoulder+=slope*step(s,3.,7.)*(.43*f+.16*b-.52)
    w=(1-step(s,5.35-2.26*slope,6.36+.58*slope))*step(r,4.42,4.8)
    z=z*(1-w)+w*shoulder
    # Keep the two deck seams tucked under the bevel.
    return z

def surface(wet):
    from greenware import terrain
    y,x=np.mgrid[-N:N+SPACING/2:SPACING,-E:E+SPACING/2:SPACING]
    g=terrain.Ground(height(x,y,wet),cell=SPACING,origin=(-E,-N))
    if wet:
        g=g.pool((-3.8,-N,3.8,N),level=SEA)
    return g

def habitat(wet):
    # Local foot burial, not a floating box above the high edge of a root circle.
    # The first two shrubs recolonise adjacent gravel benches after the rain.
    offsets=[(-3.21,-9.8),(2.98,11.25)] if wet else [
        (float(bend(-9.4))+.03,-9.4),(float(bend(10.95))-.08,10.95)]
    trees=[(-7.70,-8.41,36), (8.31,7.925,129), (-13.9,10.795,-28)]
    shrubs=[(*offsets[0],-44),(*offsets[1],135), (4.38,-8.86,18),
            (-5.92,-7.18,203),(-9.37,-8.87,69),(7.0,6.27,99),
            (5.42,10.61,-28),(-4.31,8.92,170)]
    return trees,shrubs

def sites(wet):
    trees,bushes=habitat(wet)
    for kind,points,radius in (('joshua',trees,.329),('scrub',bushes,.086)):
        for i,(x,y,angle) in enumerate(points):
            yield kind,kind+str(i),x,y,angle,radius

def planting(g,wet):
    for kind,key,x,y,angle,r in sites(wet):
        # Include centre and two concentric rings of support. Root discs naturally
        # disappear beneath the low side as the slope increases.
        foot=[(x,y)]
        for span in (.5*r,r):
            foot.extend((x+span*np.cos(t),y+span*np.sin(t)) for t in np.arange(48)*np.pi/24)
        samples=g.points(foot)
        heights=[q.z for q in samples]
        if wet:
            assert min(heights)>SEA, key
        z=min(heights)-.014
        yield kind,key,(x,y,z),angle,min(heights)-z,max(heights)-z
