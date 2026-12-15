"""Running-in board on enamel stanchions. The hand-drawn lettering is a single decal."""
import numpy as np
from PIL import Image, ImageDraw
from greenware import mesh, box
from passwork import Shop, INK, JADE, OCEAN, GOLD, CREAM, RED


def lettering():
    art = Image.new("RGB",(1024,256), INK)
    d = ImageDraw.Draw(art)
    d.rectangle((5,5,1018,250),outline=GOLD,width=6)
    for y in (40,207):
        d.rectangle((102,y,922,y+3),fill=JADE)
    # The rounded bowl is a chamfered rectangle in the station typeface.
    for i,c in enumerate("AURORA"):
        x = 104+i*141
        def path(*xy,fill=CREAM):
            d.polygon([(x+a,60+b) for a,b in xy],fill=fill)
        if c == "A":
            path((0,135),(40,0),(71,0),(111,135),(84,135),(78,109),(33,109),(26,135))
            path((39,87),(56,27),(72,87),fill=INK)
        if c == "U":
            path((0,0),(25,0),(25,99),(37,112),(73,112),(86,99),(86,0),(111,0),
                 (111,111),(87,135),(24,135),(0,111))
        if c == "R":
            path((0,135),(0,0),(88,0),(109,21),(109,62),(85,86),(78,86),
                 (113,135),(82,135),(49,86),(25,86),(25,135))
            path((25,22),(73,22),(84,32),(84,53),(74,64),(25,64),fill=INK)
        if c == "O":
            for k,col in [(0,CREAM),(24,INK)]:
                r=26 if k==0 else 12
                path((k,k+r),(k+r,k),(111-k-r,k),(111-k,k+r),
                     (111-k,135-k-r),(111-k-r,135-k),(k+r,135-k),(k,135-k-r),fill=col)
    for x in (54,970):
        d.polygon([(x,75),(x+7,117),(x+26,128),(x+7,139),
                   (x,181),(x-7,139),(x-26,128),(x-7,117)],fill=GOLD)
    return art


def build(p):
    w=Shop("pass_sign",metal=True)
    w.a.material("vitreous",base_map=lettering(),base_color="#FFFFFF",roughness=.42)
    for i,x in enumerate((-.855,.855)):
        w.rod("standard",INK,.049,.112,2.192,x)
        w.rod("shoes",OCEAN,.088,0,.196,x)
        for z in (.169,.76,1.495,2.145):
            w.rod("rings",GOLD,.066,z,z+.036,x)
        w.rod("tip",JADE,.051,2.175,2.23,x,n=8)
        w.a.collider(box(.105,.105,2.23),name="pier_"+str(i),at=(x,0,1.115))
    z = 1.842
    w.rect("plate",OCEAN,(2.158,.108,.601),(0,-.04,z),"cast",b=.016)
    w.rect("rim",GOLD,(2.104,.021,.550),(0,-.099,z),"cast",b=.005)
    corners = np.array([[-1.04,0,-.26],[1.04,0,-.26],[1.04,0,.26],[-1.04,0,.26]])
    uv = np.array([[0.,1.],[1.,1.],[1.,0.],[0.,0.]])
    face = mesh(corners,np.array([[0,1,2],[0,2,3]]),uv0=uv)
    w.put("title",None,face,(0,-.111,z),"vitreous")
    w.a.collider(box(2.154,.119,.601),name="board",at=(0,-.05,z))
    # A red diamond beneath the centre of the station name indicates platform three.
    for size,y,c in [(.427,-.039,GOLD),(.383,-.059,RED)]:
        w.rect("badge",c,(size,.03,size),(0,y,1.345),"cast",b=.006,turn=(0,45,0))
    w.face("number",CREAM,[(-.064,.111),(.044,.111),(.079,.076),(.079,.032),(.055,.004),
           (.079,-.023),(.079,-.078),(.045,-.109),(-.067,-.109),(-.067,-.074),
           (.028,-.074),(.041,-.06),(.041,-.031),(.028,-.016),(-.023,-.016),
           (-.023,.018),(.028,.018),(.041,.035),(.041,.061),(.028,.076),(-.064,.076)],
           -.072,.011,"paint",z=1.34)
    return w.a
