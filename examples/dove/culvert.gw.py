"""Dry crossing. X road, Y dry wash. All distances in metres."""
from math import sin, cos, radians, pi
import numpy as np
from PIL import Image, ImageDraw
from greenware import Asset, box, mesh, draw, loft, cylinder, cut, bevel

PARAMS = {"seed": 718}
REPAIRED = True
Z = 1.53
N = 768


def finishes(a, rng):
    def noise(nx, ny=None):
        src = rng.standard_normal((ny or nx, nx)).astype("f")
        return np.asarray(Image.fromarray(src).resize((N,N), Image.Resampling.BICUBIC))
    v, u = np.mgrid[:N,:N] / np.float32(N)
    grit, pock = noise(N), noise(280)
    broad = noise(6)*.54 + noise(17)*.36 + noise(42)*.21
    lines = noise(90,5) + .65*noise(320,12)
    pits = np.maximum(0, -pock-.95) + np.maximum(0,-grit-1.85)
    def rgb(c):
        return np.clip(c,0,255).astype("uint8")
    def normal(f,scale):
        dy, dx = np.gradient(f*scale)
        nn = np.stack((-dx,dy,np.ones_like(dx)),axis=-1)
        return rgb(127.5 + nn * (127.5/np.linalg.norm(nn,axis=2,keepdims=True)))
    def mat(name, c, f, relief, rough=.88, metal=0, **kw):
        a.material(name,base_color="#ffffff",base_map=rgb(c),normal_map=normal(f,relief),
                   roughness=rough, metallic=metal, **kw)
    # Vertical drips feather into a coarser tide mark on the lower form boards.
    bands = (v*7 + noise(9)*.006)%1
    seam = np.maximum(0,1-abs(bands-.5)*70)
    drip = np.clip((lines*.61 + broad*.55 + grit*.17 - .65)*.95,0,1)
    tide = np.clip((.24-v + broad*.05 + lines*.01)*9,0,1)
    stone = broad*18 + lines*5 + grit*10 + pock*6 - pits*48 - seam*34
    c = np.array([202,184,154])+stone[:,:,None]-tide[:,:,None]*[44,54,52]-drip[:,:,None]*[53,85,84]
    mat("board_cast",c,stone,.018)
    mat("patch",np.array([204,197,177])+(stone*.63)[:,:,None],stone,.012)
    sand = broad*19 + noise(74)*8 + pock*12 + grit*13 - pits*26
    mat("alluvium",np.array([198,148,99])+sand[:,:,None],sand,.018,.98)
    # Oxidation gathers into islands and mineral runs rather than a uniform orange.
    rust = np.clip(.45 + broad*.86 + lines*.16 + grit*.07,0,1)
    c = [155,154,144] + (grit*13 + pock*10 + lines*8)[:,:,None] - rust[:,:,None]*[40,97,117]
    mr = np.stack((np.ones_like(rust), .52+.39*rust, .86-.81*rust),axis=-1)
    mat("galvanized",c,rust*18+grit*2,.032,1,1,mr_map=rgb(255*mr))
    road = [79,73,68] + (broad*8 + grit*17 + pock*8)[:,:,None] + np.zeros((1,1,3))
    road += 11*np.cos(4*pi*v)[:,:,None]
    for mid,w,col in ((.041,.019,[211,197,167]),(.959,.019,[211,197,167]),
                      (.48,.016,[224,166,71]),(.52,.016,[224,166,71])):
        mask = (abs(v-mid+noise(23)*.001)<w/2)*np.clip(.72+grit*.33+broad*.38,0,1)
        road += (col-road)*mask[:,:,None]
    # Fractured asphalt at the shoulders.
    cracks = Image.new("L",(N,N))
    brush = ImageDraw.Draw(cracks)
    for k in range(27):
        x,y = rng.uniform(0,N),rng.choice([0,N-1])
        slope = 1 if y==0 else -1
        for j in range(rng.integers(4,18)):
            xx,yy=x+rng.normal(0,9),y+slope*rng.uniform(2,18)
            brush.line((x,y,xx,yy),fill=118,width=1 if j>3 else 2)
            x,y=xx,yy
    crack = np.asarray(cracks)/255.
    mat("blacktop",road*(1-crack[:,:,None]),grit*9+pock*6-crack*45,.022)
    a.material("oxide",base_color="#76351e",roughness=.79,metallic=.24)
    a.material("tar",base_color="#302921",roughness=.94)


def rolled(profile,sides=72,at=(0,0,0)):
    # Closed annular profile. Connect both ends to each other, leaving an open bore.
    pts = [(r*sin(t),y,r*cos(t)) for r,y in profile for t in np.arange(sides)*2*pi/sides]
    faces = []
    for k in range(len(pts)):
        j = k+1 if (k+1)%sides else k+1-sides
        b,c = (k+sides)%len(pts),(j+sides)%len(pts)
        faces.extend([(k,j,c),(k,c,b)])
    return mesh(np.array(pts)+at,np.array(faces),crease_deg=65)

def build(p):
    a = Asset("culvert")
    finishes(a,np.random.default_rng(p.seed))
    rng = np.random.default_rng(p.seed+1)
    def put(s,g,m,**kw):
        return a.part(s,group=g,material=m,**kw)
    def cast(s,g,m="board_cast",tint=None,**kw):
        d = draw(s)
        x,y,z = d.positions.T
        nx,ny,nz = np.abs(d.normals.T)
        u = np.where(nx>ny,y,x)/5.5+.5
        v = np.where(nz>.75,y/5.5+.5,z/3.38)
        if m=="blacktop":
            u,v=x/9.6+.5,y/5.5+.5
        if m=="galvanized":
            v = z/3.1
            u = np.where(ny>.76,x/3.2+.5,y/3.2+.5)
        return put(mesh(d.positions,d.indices,normals=d.normals,uv0=np.column_stack((u,v)),colors=tint),g,m,**kw)

    h,w=np.mgrid[:512,:192]
    marks=((h/156-w/192*.93)%1 < .5)[:,:,None]
    dirt=np.random.default_rng(1593).normal(0,8,(512,192,1))
    paint=np.where(marks,[34,28,24],[255,185,28])+dirt
    a.material("reflective",base_color="#ffffff",roughness=.46,base_map=np.clip(paint,0,255).astype("uint8"))
    # Structural fill and deck. The tool extends past both faces of the pour.
    def bored(s,r=1.338):
        return cut(s,cylinder(r,8,axis="+y",sides=72,at=(0,-4,Z)))
    cast(bored(box(9.58,6.54,2.92,at=(0,0,1.46)),1.342),"grade","alluvium")
    deck=cast(bevel(box(9.6,5.5,.104,at=(0,0,2.968)),.012),"wear_course","blacktop")
    a.collider(box(9.6,6.55,.16),name="deck",at=(0,0,2.94))
    for i in [-1,1]:
        a.attach("west" if i==-1 else "east",on=deck,at=(i*4.8,0,3.02),facing=(i,0,0),up=(0,0,1))
        a.collider(box(3.35,6.54,2.86),name="abutment"+str(i+1),at=(i*3.125,0,1.43))
    # A continuous folded inner wall, with a buried back and rolled exposed ends.
    ridges=[(1.29+.028*cos(2*pi*i/6),-3.78+7.56*i/264) for i in range(265)]
    profile=[(1.35,-3.78),(1.35,3.78)]+ridges[::-1]
    pipe=cast(rolled(profile,sides=72,at=(0,0,Z)),"barrel","galvanized")
    for i in range(-9,10):
        t = i*15
        a.collider(box(.365,7.56,.10),name="bore"+str(i+9),
                   at=(1.32*sin(radians(t)),0,Z+1.32*cos(radians(t))),turn=(0,t,0))
    a.collider(box(1.38,12,.34),name="watercourse",at=(0,0,.17))
    for side, tag in ((-1,"south"),(1,"north")):
        a.attach(tag,on=pipe,at=(0,side*3.78,Z),facing=(0,side,0),up=(0,0,1))
        wall=bored(bevel(box(5.16,.44,3.13,at=(0,side*3.47,1.565)),.026))
        damage = [(1.93,3.197,.49), (2.28,3.197,.4), (1.71,3.237,.26)]
        if side<0:
            wall=cut(wall,*[box(w,.7,.68,turn=(0,t,0),at=(x,-3.56,z))
                            for (x,z,w),t in zip(damage,(-24,17,32))])
            put(cylinder(.013,1,axis="+x",at=(1.495,-3.58,3.025),sides=10),"exposed_rod","oxide")
        cast(wall,tag+"_headwall")
        if side<0 and REPAIRED:
            # New cap bridges the broken lip. A wrap across both faces and four
            # visible tie rods knit the repair to undamaged concrete.
            cast(bevel(box(1.18,.484,.576,at=(2.01,-3.47,2.877)),.019),"repair","patch")
            for xx in (1.52,2.49):
                for zz in (2.677,3.047):
                    put(cylinder(.037,.016,axis="-y",at=(xx,-3.706,zz),sides=16),
                        "splice_plates","tar")
                    put(cylinder(.021,.028,axis="-y",at=(xx,-3.716,zz),sides=6),
                        "splice_lugs","galvanized")
        # Galvanized stubs, bolted warning plates, striped toward the open road.
        for i in (-1,1):
            x,y=2.02*i,side*3.47
            cast(bevel(box(.268,.262,.046,at=(x,y,3.15)),.006),"shoe","galvanized")
            for dx in (-.094,.094):
                for dy in (-.093,.093):
                    put(cylinder(.016,.025,at=(x+dx,y+dy,3.171),sides=6),"shoe_lugs","oxide")
            cast(bevel(box(.078,.087,1.26,at=(x,y,3.78)),.005),"marker_stems","galvanized")
            cast(bevel(box(.03,.34,.916,at=(x+i*.053,y,4.018)),.01),"backing","galvanized")
            # Wrap stripe over the warning panel, with a thin bare edge.
            panel=draw(box(.010,.318,.888,at=(x+i*.071,y,4.018)))
            uv=np.column_stack(((panel.positions[:,1]-y)*side/.318+.5,
                                (panel.positions[:,2]-4.018)/.888+.5))
            put(mesh(panel.positions,panel.indices,normals=panel.normals,uv0=uv),"hazards","reflective")
            for dz in (-.31,.31):
                put(cylinder(.013,.02,axis="+x" if i==1 else "-x",at=(x+i*.07,y,4.018+dz),sides=8),
                    "marker_lugs","tar")
        # Rolled cuff, gasket and a ring of weathered hex nuts.
        for ri,ro,d,dep,finish in (
            (1.314,1.427,3.68,.032,"oxide"),(1.302,1.405,3.708,.041,"galvanized"),
            (1.26,1.364,3.752,.074,"galvanized")):
            sh = rolled([(ri,0),(ro-.008,0),(ro,.009),(ro,dep-.008),
                          (ro-.008,dep),(ri,dep)],sides=72,at=(0,side*d-(dep if side<0 else 0),Z))
            cast(sh,tag+"_cuff",finish)
        for t in np.arange(0,360,15):
            x,z=1.382*sin(radians(t)),Z+1.382*cos(radians(t))
            put(cylinder(.022,.029,sides=6,axis="-y" if side<0 else "+y",at=(x,side*3.745,z)),
                "anchor_nuts","oxide")
        for i in (-1,1):
            # Flared returns, tapering from the parapet to a deep scour footing.
            wing = loft([[(-1.48,0),(1.48,0),(1.48,.83),(-1.48,2.94)]]*2,
                        length=.33,axis="-y")
            angle = np.degrees(np.arctan2(side*2.33,i*1.82))
            cast(bevel(wing,.027),"returns",at=(3.31*i-.13*side,4.59*side+.101*i,.04),turn=(0,0,angle))
            for xx in [1.72,2.24]:
                for zz in [.65,1.45,2.25,2.74]:
                    put(cylinder(.022,.014,axis="-y" if side<0 else "+y",
                                 at=(i*xx,side*3.681,zz),sides=10),"form_ties","tar")
        # Shoulder spill slopes down beside the concrete.
        for direction in (-1,1):
            xys=[(2.446,3.15),(4.777,3.15),(4.777,5.85),(4.245,5.85),(2.446,3.5)]
            heights=[2.941,2.941,.511,.558,2.901]
            pos=[(x*direction,y*side,h) for (x,y),h in zip(xys*2,[.011]*5+heights)]
            idx=[(0,2,1),(0,3,2),(0,4,3),(5,6,9),(9,6,7),(9,7,8)]
            for j in range(5):
                k=(j+1)%5
                idx.extend([(j,k,k+5),(j,k+5,j+5)])
            cast(mesh(np.array(pos),np.array(idx)[:,::direction*side].copy(),
                      crease_deg=42),"banks","alluvium")

    # Bed armouring and deposited fans with a shallow meandering thalweg.
    def bed(x,y):
        r = abs(x-.23*sin(2.6*y))
        w = min(1,max(0,(abs(y)-3.6)/1.7))
        return (.33 + .03*sin(3*x+y) + min(r*r,.72)*.054 +
                w*(.16*min(1,r*.56)+.042*sin(6*x+1.8*y)+.027*sin(13*y-5*x)+.021*sin(31*x+13*y)))
    def channel():
        xx=np.linspace(-4.8,4.8,85)
        yy=np.linspace(-6,6,117)
        vs = [(x,y,bed(x,y)) for y in yy for x in xx]
        faces=[]
        n=len(xx)
        for j in range(len(yy)-1):
            for i in range(n-1):
                k=j*n+i
                faces.extend([(k,k+1,k+n),(k+n,k+1,k+n+1)])
        rim=[*range(n-1),*range(n-1,len(vs)-1,n),*range(len(vs)-1,len(vs)-n,-1),
             *range(len(vs)-n,0,-n)]
        m=len(vs)
        vs += [(vs[k][0],vs[k][1],.003) for k in rim]
        vs.append((0,0,.003))
        for i,k in enumerate(rim):
            j=(i+1)%len(rim)
            faces.extend([(k,m+i,rim[j]),(rim[j],m+i,m+j),(m+j,m+i,len(vs)-1)])
        pos=np.array(vs)
        colors=np.clip(.58+np.abs(pos[:,0]-.23*np.sin(pos[:,1]*2.6))*.33,.58,1)
        put(mesh(pos,np.array(faces),uv0=pos[:,:2]/4,
                 colors=np.repeat(colors[:,None],3,axis=1),crease_deg=45),"scour","alluvium")
    channel()
    for side in (-1,1):
        for k in range(320):
            y = side*rng.uniform(3.8,5.92)
            x = rng.choice([-1,1])*rng.uniform(.37,4.65)
            r = min(.25,.024*rng.pareto(1.27)+.022)
            if abs(x)<.8:
                r*=.55
            r = min(r,(6-abs(y))*.7,(4.8-abs(x))*.75)
            h = rng.uniform(.38,.9)*r
            l = rng.uniform(.61,1.1)
            ring = np.arange(6)*pi/3
            poly = np.stack((np.cos(ring)*l,np.sin(ring)),axis=1)*rng.uniform(.75,1.15,(6,1))*r
            tone = rng.choice([[.41,.56,.74],[.78,.77,.67],[.98,.91,.75],[.35,.27,.25],[.97,1,1]])
            sh=loft([poly*.69,poly,poly*rng.uniform(.38,.82)+.14*r],length=1.35*h)
            put(sh,"riprap","alluvium",at=(x,y,bed(x,y)-.55*h),turn=(11*sin(k),13*cos(k),rng.uniform(-180,180)),
                colors=lambda q,n,t=tone: np.tile(t,(len(q),1)))

    return a




