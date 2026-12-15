"""Aurora Pass | a platform module with an enamel clock, cast brackets and a glass mosaic.

The local origin is the module centre on the platform. Chain modules at the end
sockets or place passengers at the three seat sockets, all facing the track.
"""
from math import cos, sin, pi

import numpy as np
from PIL import Image, ImageDraw
from greenware import Asset, box, cylinder, loft, sweep, geom, mesh, cut, bevel, declare

PARAMS = {
    "palette": declare.choice("dusk", ["dusk", "sunrise", "alpenglow"],
                              describe="Recolour the station enamel, tile glazes, brass and timber."),
}
# A continuous mural of 144 by 64 nominal tesserae, 22.5 mm each.
WALL_W, WALL_H = 3.24, 1.44
NX, NY, PX = 144, 64, 15


def mountain_glass(winter, dusk):
    """Draw the poster and the tessera directions, then glaze individual tiles."""
    wh = (NX * PX, NY * PX)
    poster = Image.new("RGB", wh, "#EE9850")
    field = Image.new("L", wh)
    brush, guide = ImageDraw.Draw(poster), ImageDraw.Draw(field)

    def pts(path):
        return [(round(x * PX), round(y * PX)) for x, y in path]

    def area(c, path, grain=4):
        shape = pts(path)
        brush.polygon(shape, fill=c)
        guide.polygon(shape, fill=grain)

    def dot(c, x, y, rx, ry, grain=4):
        b = pts([(x-rx, y-ry), (x+rx, y+ry)])
        brush.ellipse(b, fill=c)
        guide.ellipse(b, fill=grain)

    def rect(c, x0, y0, x1, y1, grain=4):
        area(c, [(x0,y0), (x1,y0), (x1,y1), (x0,y1)], grain)

    def line(c, path, w, grain=4):
        p = pts(path)
        brush.line(p, c, width=round(w*PX), joint="curve")
        guide.line(p, grain, width=round(w*PX), joint="curve")

    if winter:
        ink, dark, shade, rock = "#201933", "#392D56", "#675386", "#977CAC"
        breeze, surf, ice = "#398A9A", "#92D5D9", "#DFC8DA"
        gold, dawn, glow, edge, red = "#F5B557", "#F36C67", "#FFD09C", "#F1817D", "#B64459"
    else:
        ink, dark, shade, rock = "#0E2431", "#133B50", "#276078", "#4B91A0"
        breeze, surf, ice = "#218B92", "#66C6BB", "#B2E3D7"
        gold, dawn, glow, edge, red = "#FFBA3F", "#F0803A", "#FFE2A1", "#E86632", "#BE3E26"
    snow, sun = "#FFFAE3", "#FFF5B2"
    if dusk:
        ink, dark, shade, rock = "#10122C", "#242455", "#4C4785", "#8877B1"
        breeze, surf, ice = "#355A8C", "#9075AB", "#F39FA5"
        gold, dawn, glow, edge, red = "#FFB052", "#824674", "#FA7681", "#B64C69", "#D74936"
        snow, sun = "#FFD7B0", "#FFC275"

    # Fan and solar corona. Two upper corners are left in the last blue of night.
    sx, sy = 74, 29 if dusk else 26
    rect(gold, 0, 0, 144, 45, 0)
    for i in range(-12, 13):
        a = i * pi / 21
        def ray(phi, r):
            return sx + sin(phi)*r, sy - cos(phi)*r
        area((dawn, glow, edge, gold)[i%4],
             [(sx,sy), ray(a-pi/42, 96), ray(a+pi/42, 96)], 0)
        if i%2 == 0:
            area(glow, [ray(a-.009, 15), ray(a-.009, 93), ray(a+.009, 93), ray(a+.009, 15)], 0)
        for r, c in [(38, rock if i%2 else surf), (50, shade if i%2 else rock)]:
            area(c, [ray(a-pi/42, r), ray(a-pi/42, 96), ray(a+pi/42, 96), ray(a+pi/42, r)], 0)
    for r, c in [(16.6,gold), (15.6,red), (14.9,dawn), (14.1,glow), (13.3,sun)]:
        dot(c, sx, sy, r, r, 0)
    for x, y, w in [(6,11,23), (15,9,10), (118,6,16), (125,8,16), (60,25,11), (80,23,12)]:
        area(snow, [(x,y), (x+2,y-.75), (x+w-3,y-.75), (x+w,y)], 3)

    if dusk:
        for x,y,r in [(11,6,.7),(22,5.5,.36),(23,14,1.4),(31,8,.46),(38,6,.85),
                      (55,9,.67),(75,6,.46),(92,7,.86),(111,9,1.33),(129,12,.53),(136,6,.44)]:
            area("#FFF4C4",[(x+r*dx,y+r*dy) for dx,dy in
                 [(0,-1.45),(.25,-.25),(1,0),(.25,.25),(0,1.45),(-.25,.25),(-1,0),(-.25,-.25)]])
    # The distant saddle, then the two near faces. Grain 1 and 2 run down opposite slopes.
    area(rock, [(0,40),(0,20),(45,19),(54,24),(61,20),(70,28),(76,25),
                (80,26),(90,17),(100,22),(129,21),(144,32),(144,40)], 2)
    area(ice, [(47,25),(61,20),(58,25),(55,27),(53,32)], 1)
    area(ice, [(76,25),(82,31),(72,29)], 2)
    area(ice, [(84,23),(90,17),(99,26),(90,21),(88,23),(89,20)], 2)

    def massif(ridge, face, caps, ribs):
        area(dark, [*ridge, (ridge[-1][0],40), (ridge[0][0],40)], 1)
        for path in face:
            area(shade, path, 2)
        for path in caps:
            area(snow, path, 2)
        for c, path in ribs:
            area(c, path, 1)

    massif([(0,22),(12,13),(23,22),(30,17),(33,18),(44,7),(49,14),(51,14.5),
            (57,23),(60,24),(65,29),(78,36)],
           [[(44,7),(49,14),(51,14.5),(57,23),(60,24),(65,29),(78,36),
             (60,33),(51,24),(53,30),(43,20),(41,22)],
            [(12,13),(23,22),(19,24),(24,32),(12,25)]],
           [[(25,23),(30,17),(33,18),(44,7),(49,14),(51,14.5),(57,23),(52,19),
             (50,20),(46,14),(47,19),(43,15),(39,21),(40,15),(35,20),(31,19)],
            [(5,19),(12,13),(23,22),(18,20),(13,16),(14,20),(10,17)]],
           [(ice,[(33,18),(44,7),(40,15),(35,20),(37,16)]),
            (rock,[(46,14),(61,29),(56,27),(63,33),(51,24)]),
            (ice,[(47,19),(50,22),(48,21),(42,16),(40,19),(43,12)]),
            (shade,[(13,35),(37,20),(30,28),(33,27),(20,35)]),
            (rock,[(41,24),(51,31),(48,31)]),
            (ink,[(0,26),(13,33),(32,30),(49,36),(66,40),(0,40)])])
    massif([(71,37),(84,29),(89,24),(93,23),(100,13),(108,20),(112,19),
            (120,11),(130,21),(137,15),(144,20)],
           [[(71,37),(84,29),(89,24),(93,23),(100,13),(98,23),(90,32),(95,30),(87,38)],
            [(101,31),(112,19),(120,11),(119,24),(109,34)],
            [(125,25),(137,15),(133,24)]],
           [[(84,29),(89,24),(93,23),(100,13),(108,20),(101,17),(103,22),(99,18),
             (96,24),(93,25),(91,28),(91,25)],
            [(105,27),(120,11),(130,21),(125,19),(121,16),(119,23),(118,18),(115,21),(116,17)],
            [(130,21),(137,15),(144,20),(138,18),(134,22),(135,19)]],
           [(ice,[(99,18),(100,13),(108,20),(101,17),(103,22)]),
            (ice,[(120,11),(130,21),(125,19),(121,16),(119,23)]),
            (rock,[(78,35),(91,25),(86,31),(96,24),(90,31)]),
            (rock,[(96,36),(113,20),(108,27),(113,24),(107,31)]),
            (shade,[(119,23),(129,29),(126,30),(136,34),(120,29)]),
            (ink,[(87,40),(99,35),(117,33),(128,29),(144,26),(144,40)])])

    # Melt-water, a broken reflection of the disk and parallel strips of glacial ice.
    for y, c in [(38,ice),(39,breeze),(42,surf),(46,breeze),(53,shade)]:
        rect(c,0,y,144,64,3)
    for i,(x,y,w) in enumerate([(51,40,13),(82,41,12),(102,44,21),(41,49,28),
                               (90,47,18),(74,51,20),(50,53,29),(84,55,15),(60,57,25)]):
        rect(ice if i%2 else surf, x,y,x+w,y+.65,3)
    for i,(x,w) in enumerate([(59,28),(66,16),(62,22),(68,12),(65,18),(72,8),
                              (68,16),(70,8),(65,17),(71,10),(69,8),(74,4)]):
        rect(sun if i%2 else gold, x,38+i*1.45,x+w,38.9+i*1.45,3)
    area(shade, [(144,38),(116,37),(94,41),(108,42),(138,41),(144,42)])
    area(dark, [(0,34),(22,33),(64,39),(40,41),(0,41)])

    # Arch viaduct, an electric train and its lit windows.
    rect(ink, 0,43.8,73,46.4)
    rect(gold, 0,44.2,73,44.8)
    for x in range(0,72,12):
        arch = [(x,46),(x+12,46),(x+12,56),(x+10.5,56),(x+10.5,52)]
        arch += [(x+6+4.5*cos(t*pi/14),52-5*sin(t*pi/14)) for t in range(1,15)]
        arch += [(x+1.5,56),(x,56)]
        area(ink,arch)
        rect(rock, x+.5,47,x+1,55)
    area(ink, [(63,57),(67,54),(70,50),(72,45),(76,47),(78,47),(82,49),
               (78,50),(77,52),(81,54),(79,56),(84,59),(68,60)])
    rect(ink,71.8,45,73,49)
    area(red,[(14,43.8),(14,40.6),(50,40.6),(54,42.8),(54,43.8)])
    rect(gold,14,40.35,50,40.65)
    rect(ink,14,40.65,50,41)
    for x in range(15,51,3):
        rect(sun,x,41.5,x+1.65,42.6)
    line(ink,[(39,41),(36.5,39),(39,37.5),(41.5,39),(39,41)],.4)
    line(ink,[(21,37.5),(64,37.5)],.35)
    dot(sun,53.5,43,.58,.5)

    def fir(x, y, h, c):
        rect(c,x-h*.022,y-h,x+h*.022,y)
        for i in range(4):
            w=h*(.085+.045*i)
            z=y-h+i*.155*h
            area(c, [(x,z),(x-w,z+.35*h),(x-.14*w,z+.30*h),(x+w,z+.35*h)])
    for x,y,h in [(4,44,23),(12,44,19),(17,45,14),(22,43,8),(26,42,6),
                  (137,39,18),(132,39,14),(125,39,10),(121,39,8),(116,39,6),(111,39,3)]:
        fir(x,y,h,dark)
    area(ink, [(0,40),(24,52),(41,54),(68,57),(81,60),(98,56),
               (107,53),(124,49),(144,40),(144,64),(0,64)])
    for x, y, h in [(5,52,26),(14,52,20),(18,54,13),(26,56,10),(31,55,6),
                    (137,54,34),(126,54,27),(117,55,21),(109,56,14),(103,57,10),(95,58,5)]:
        fir(x,y,h,ink)
    for x,y,h in [(8,57,16),(18,58,10),(132,57,17),(122,60,13),(112,61,9)]:
        fir(x,y,h,shade)
    # Stepped key border, with little lozenges in the corners.
    for inset, width, c in [(.9,2,ink),(2.25,.65,gold),(2.95,.6,ink)]:
        line(c, [(inset,inset),(144-inset,inset),(144-inset,64-inset),
                 (inset,64-inset),(inset,inset)],width)
    for x in (0,143):
        rect(ink,x,0,x+1,64)
    for y in (0,63):
        rect(ink,0,y,144,y+1)
    for ex in (-1,1):
        for ey in (-1,1):
            def corner(path):
                return [(72+ex*(72-x),32+ey*(32-y)) for x,y in path]
            path=corner([(2,12),(4,12),(4,7),(7,7),(7,4),(12,4),(12,2)])
            line(ink,path,1.8)
            line(gold,path,.74)
            area(ink,corner([(2,2),(7,2),(7,7),(2,7)]))
            area(gold,corner([(4.5,2.65),(6.35,4.5),(4.5,6.35),(2.65,4.5)]))

    # Tiles follow the fan, slopes and ripples. The packed roughness varies from
    # one glaze to another, with dull grout and a small highlight on each edge.
    rng = np.random.default_rng(93074)
    glaze = rng.uniform(-1, 1, (512,512)).astype(np.float32)
    base = np.array(poster)
    tiles = np.array(field)
    mr = np.zeros_like(base)
    mr[:,:,0]=255
    for j in range(0, wh[1], 64):
        sl = slice(j,j+64)
        mode = tiles[sl]
        y, x = np.indices(mode.shape, dtype=np.float32)
        x, y = (x+.5)/PX, (y+j+.5)/PX
        r = np.hypot(x-sx, y-sy)
        if dusk:
            # The upper fan fades from coral to indigo as the light leaves the valley.
            blue = np.clip((26-y)/23,0,1)*.81*(mode==0)
            base[sl] = base[sl] + (np.array([25,27,83])-base[sl])*blue[:,:,None]
        n = np.maximum(6., np.round((np.floor(r)+.5)*2*pi))
        theta = np.arctan2(y-sy,x-sx)
        u = np.select([mode==0,mode==1,mode==2,mode==3],
                      [n*theta/(2*pi), .8*x+.6*y, .8*x-.6*y, .55*x], default=x)
        v = np.select([mode==0,mode==1,mode==2,mode==3],
                      [r,.8*y-.6*x,.8*y+.6*x,1.25*y],default=y)
        u += .5*(np.floor(v)%2)
        v += .018*np.sin(.76*x+1.3*y)
        u += .018*np.sin(.42*y-.78*x)
        cell = glaze[np.floor(u).astype(int)%512, np.floor(v).astype(int)%512]
        du, dv = u%1, v%1
        fade = np.minimum.reduce([du,1-du,dv,1-dv])
        grout = np.clip((.064 - fade)*14,0,1)
        bevel = np.where(np.minimum(du,dv)<.10, 10, np.where(fade<.095, -12, 0))
        paint = base[sl].astype(np.float32)*(1+.083*cell[:,:,None])+bevel[:,:,None]
        paint += (np.array([44,47,50])-paint)*(.76*grout[:,:,None])
        base[sl] = np.clip(paint,0,255).astype(np.uint8)
        mr[sl,:,1] = (96+cell*29+116*grout).astype(np.uint8)
    return base, mr


def tesserae():
    """Six outward quads. The entire image reads left to right when facing -Y."""
    x, z, d = WALL_W/2, WALL_H/2, .018
    faces = [
        [(-x,0,-z),( x,0,-z),( x,0, z),(-x,0, z)],
        [( x,d,-z),(-x,d,-z),(-x,d, z),( x,d, z)],
        [(-x,d,-z),(-x,0,-z),(-x,0, z),(-x,d, z)],
        [( x,0,-z),( x,d,-z),( x,d, z),( x,0, z)],
        [(-x,0, z),( x,0, z),( x,d, z),(-x,d, z)],
        [(-x,d,-z),( x,d,-z),( x,0,-z),(-x,0,-z)],
    ]
    uv, tris = [], []
    for i, face in enumerate(faces):
        q0, q1, _, q3 = np.asarray(face)
        u, v = np.linalg.norm(q1-q0)/WALL_W, np.linalg.norm(q3-q0)/WALL_H
        uv.extend([(0,v),(u,v),(u,0),(0,0)])
        a = i*4
        tris.extend([(a,a+1,a+2), (a,a+2,a+3)])
    return mesh(np.array(faces).reshape(-1,3), np.array(tris), uv0=np.array(uv), crease_deg=25)


def build(p):
    a = Asset("shelter")
    winter, dusk = p.palette == "alpenglow", p.palette == "dusk"
    evening = {"iron":"#15203B", "enamel":"#365C78", "brass":"#F4B76B",
               "ash":"#AB5E46", "limestone":"#9593A9"}
    for name, a0, a1, rough, metal in [
        ("iron", "#164049", "#382A46", .36, .40),
        ("enamel", "#298780", "#A34758", .31, .31),
        ("brass", "#F6C369", "#E3B387", .29, .65),
        ("ash", "#D48143", "#B56949", .50, .01),
        ("limestone", "#E5CB9F", "#EBD6C2", .76, .00),
    ]:
        a.material(name, base_color=evening[name] if dusk else a1 if winter else a0, roughness=rough, metallic=metal)
    a.material("opal", base_color="#FFF2D0", glow="#FFE4A8", glow_strength=.84 if dusk else .19, roughness=.29)
    base, mr = mountain_glass(winter, dusk)
    a.material("glass_tile", base_color="#FFFFFF", base_map=base, mr_map=mr)

    def put(group, material, shape, at=(0,0,0), **kw):
        return a.part(shape, group=group, material=material, at=at, **kw)

    def slab(group, material, size, at, chamfer=0, **kw):
        form = box(*size)
        if chamfer:
            form = bevel(form, chamfer, segments=1)
        return put(group, material, form, at, **kw)

    def profile(path, thick, offset=0):
        # All architectural sections are described in the face's plane.
        pts = np.asarray(path)
        if np.sum(pts[:,0]*np.roll(pts[:,1],-1)-pts[:,1]*np.roll(pts[:,0],-1)) < 0:
            pts = pts[::-1]
        return loft([pts,pts], thick, at=(0,0,offset))

    def panel(group, material, path, back, thick):
        return put(group, material, profile(path, thick), (0,back,0), turn=(90,0,0))

    def side(group, material, path, x, thick):
        return put(group, material, profile(path, thick), (x-thick/2,0,0), turn=(90,0,90))

    def occlude(name, at, size, **kw):
        a.collider(box(*size), at=at, name=name, **kw)

    # Cast concrete footing and rear wall with a double-stepped reveal.
    def vault(x):
        return 2.636 - .287*(abs(x)/2)**2.5

    def span(xr):
        return np.linspace(-xr,xr,33)

    wall = panel("wall","limestone",[(-1.682,.156),(1.682,.156)]+
                 [(x,vault(x)-.106) for x in span(1.682)[::-1]], .614,.155)
    slab("sill","limestone",(3.232,.282,.169),(0,.511,.0845),.008)
    slab("sill_lip","iron",(3.274,.298,.064),(0,.51,.191),.007)
    slab("dado","enamel",(3.328,.049,.499),(0,.451,.461),.009)
    for i in range(-9,10):
        slab("flutes","iron",(.014,.012,.466),(i*.171,.425,.463))
    slab("frame","iron",(3.363,.054,1.568),(0,.443,1.466),.009)
    slab("frame_inlay","brass",(3.292,.018,1.488),(0,.417,1.466),.004)
    put("mosaic","glass_tile", tesserae(), (0,.402,1.466), key="sunrise")
    slab("ledge","iron",(3.366,.111,.046),(0,.402,.696),.006)
    slab("ledge_lip","brass",(3.276,.016,.019),(0,.345,.698))
    # Three rising steps carry the mural frame into the curved canopy.
    for i,w in enumerate([3.29,2.54,1.72]):
        slab("transom","enamel",(w,.043,.060),(0,.444,2.264+.060*i))
    for i,w in enumerate([2.99,2.29,1.48]):
        slab("transom_bars","brass",(w,.013,.014),(0,.421,2.274+.06*i))
    occlude("rear_wall",(0,.506,1.16),(3.34,.276,2.32))
    for s in (-1,1):
        a.attach("module_left" if s<0 else "module_right", on=wall,
                 at=(2*s,0,.614), facing=(s,0,0),up=(0,1,0))

    # A shallow barrel vault with a copper-clad roof and broad fascia. The slim
    # standing seams run down the depth, above two continuous brass drip rails.
    def ribbon(group, material, half, top, bottom, back, depth):
        xs = span(half)
        path = [(x,vault(x)+bottom) for x in xs]+[(x,vault(x)+top) for x in xs[::-1]]
        return panel(group,material,path,back,depth)

    ribbon("canopy","iron",1.979,-.013,-.153,.665,1.245)
    ribbon("roof","enamel",2,.002,-.027,.680,1.277)
    ribbon("drip","brass",1.994,-.020,-.039,.684,1.29)
    ribbon("soffit","limestone",1.956,-.148,-.166,.36,.873)
    for back in (-.574,.678):
        ribbon("fascia","enamel",1.965,-.053,-.123,back,.018)
        ribbon("fascia_rail","brass",1.96,-.131,-.144,back+.003,.026)
    for j in range(-6,7):
        x = j*.314
        slope = -.287*1.25*np.sign(x)*(abs(x)/2)**1.5
        theta = -np.rad2deg(np.arctan(slope))
        slab("roof_ribs","iron",(.032,1.251,.022),(x,.045,vault(x)+.006),
             turn=(0,theta,0))
        if abs(j)<6:
            slab("ceiling_ribs","iron",(.033,.886,.03),(x,-.071,vault(x)-.169),
                 turn=(0,theta,0))
    for i,x in enumerate([-1.584,-.8,0,.8,1.584]):
        theta = np.rad2deg(np.arctan(.287*1.25*np.sign(x)*(abs(x)/2)**1.5))
        occlude("arch_"+str(i), (x,.04,vault(x)-.085),(.793 if abs(x)>1 else .813,1.27,.178),turn=(0,theta,0))

    # Piers, stepped plinths, open arched cast-iron brackets and paired lanterns.
    for s in (-1,1):
        x, name = s*1.78, "left" if s<0 else "right"

        def pier(group, material, w, d, z0, z1, r):
            ring=geom.profile_rect(w,d,bevel=r)
            return put(group,material,loft([ring,ring],z1-z0),(x,.484,z0))

        pier("stone_feet","limestone",.328,.364,0,.17,.025)
        pier("iron_feet","iron",.304,.333,.164,.29,.03)
        pier("foot_bands","brass",.31,.339,.267,.3,.031)
        pier("plinths","iron",.275,.308,.3,.575,.034)
        pier("plinth_bands","enamel",.287,.322,.552,.605,.033)
        pier("plinth_caps","brass",.271,.304,.605,.623,.028)
        pier("pillars","iron",.23,.263,.621,2.253,.027)
        for dx in (-.062,0,.062):
            slab("pier_flutes","enamel",(.026,.017,1.556),(x+dx,.349,1.412))
            slab("pier_flutes","enamel",(.026,.017,1.556),(x+dx,.62,1.412))
        for dy in (-.06,0,.06):
            slab("pier_flutes","enamel",(.016,.029,1.56),(x+s*.115,.484+dy,1.412))
        pier("capitals","brass",.257,.291,2.124,2.155,.026)
        pier("capital_step","enamel",.282,.319,2.155,2.229,.029)
        pier("springers","iron",.307,.349,2.229,2.307,.031)
        occlude("pier_"+name,(x,.454,1.156),(.282,.369,2.312))

        # Curved brace running from the pier to the free end of the canopy.

        def arc(ry,rz,inset=0):
            return [(-.503+ry*sin(q),1.843+rz*cos(q)) for q in np.linspace(inset,pi/2-inset,19)]
        side("brackets","iron",arc(.805,.286)+arc(.894,.371)[::-1],x,.093)
        side("brace_inlay","brass",arc(.838,.316,.011)+arc(.86,.337,.011)[::-1],x,.101)
        slab("caps","iron",(.147,.911,.074),(x,-.061,2.233),.009)
        for y,z,h in [(-.286,2.2,.062),(-.04,2.181,.095),(.183,2.123,.18)]:
            slab("web","enamel",(.058,.048,h),(x,y,z))
        for y,z in [(-.42,2.238),(.326,1.908)]:
            put("bosses","brass",cylinder(.028,.158,axis="+x",sides=12),(x-.079,y,z))

        # Caged opaline sconce with a reflecting plate and finial.
        slab("lantern_mount","enamel",(.154,.066,.464),(x,.322,1.49),.012)
        for z in (1.315,1.665):
            slab("lamp_rails","iron",(.079,.113,.054),(x,.251,z))
            put("lamp_caps","iron",cylinder(.107,.036,sides=12),(x,.222,z-.018))
            put("lamp_rings","brass",cylinder(.109,.016,sides=12),(x,.222,z-.008))
        put("lanterns","opal",cylinder(.081,.32,sides=12),(x,.222,1.33))
        for q in (.17,.5,.83,1.17,1.5,1.83):
            put("cages","iron",cylinder(.007,.33,sides=6),
                (x+.081*cos(q*pi),.222+.081*sin(q*pi),1.325))
        put("finials","brass",cylinder(.049,.036,sides=10),(x,.222,1.263))
        occlude("lamp_"+name,(x,.231,1.49),(.195,.213,.446))

    # A winding station clock set to 20:08 with three graduated speed lines.
    dial = 2.578
    def disk(group,material,r,y,depth,sides=48):
        return put(group,material,cylinder(r,depth,axis="-y",sides=sides),(0,y,dial))
    for i, (w,z) in enumerate([(.91,2.573),(.71,2.532),(.53,2.491)]):
        for s in (-1,1):
            panel("wings","brass",[(s*.15,z-.012),(s*(w-.039),z-.012),
                                  (s*w,z+.012),(s*.15,z+.012)],-.57,.05)
    disk("clock","iron",.222,-.553,.085)
    disk("bezel","brass",.207,-.636,.026)
    disk("gasket","iron",.189,-.659,.008)
    disk("dial","opal",.178,-.664,.008)
    for hour in range(12):
        angle=hour*pi/6
        w = .018 if hour%3==0 else .009
        h = .044 if hour%3==0 else .029
        r = .165-h/2
        slab("indices","iron",(w,.006,h),(r*sin(angle),-.673,dial+r*cos(angle)),
             turn=(0,hour*30,0))
    for hour,length,w,y in [(8+8/60,.102,.024,-.679),(1.6,.144,.014,-.684)]:
        angle=hour*pi/6
        slab("clock_hands","iron",(w,.006,length+.024),
             (sin(angle)*(length-.024)/2,y, dial+cos(angle)*(length-.024)/2),
             turn=(0,hour*30,0))
    disk("pivot","brass",.022,-.669,.031,16)
    occlude("timepiece",(0,-.636,dial),(.413,.128,.418))

    # Varnished slats on three cast pedestals. Keep slat gaps open.
    def ash_tint(value):
        def tint(pos, normal):
            # A warmer top edge and a deeper shade on the endgrain.
            t = value*(.85+.15*normal[:,2]**2-.23*normal[:,0]**2)
            return np.repeat(t[:,None],3,axis=1)
        return tint
    for j, tint in enumerate([.97,.79,1,.87,.95]):
        seat = slab("seat","ash",(2.71,.073,.046),(0,-.029+.081*j,.444),
                    .005, colors=ash_tint(tint), key="slat_"+str(j))
        if j==2:
            for i,x in enumerate([-.865,0,.865]):
                a.attach("seat_"+str(i+1),on=seat,at=(x,0,.023))
    for j in range(2):
        slab("backrest","ash",(2.71,.039,.083),(0,.346+.015*j,.553+.092*j),
             .005,turn=(-9,0,0),colors=ash_tint([.84,.97][j]))
    for i,x in enumerate([-1.245,0,1.245]):
        slab("bench_feet","iron",(.176,.31,.046),(x,.138,.023),.008)
        slab("shoe_bands","brass",(.143,.234,.022),(x,.138,.052),.004)
        profile0 = geom.profile_rect(.134,.226,bevel=.019)
        profile1 = geom.profile_rect(.072,.109,bevel=.016)
        put("legs","iron",loft([profile0,profile1,profile1,profile0],.321),
            (x,.138,.061))
        slab("bench_bearers","iron",(.125,.414,.062),(x,.139,.391),.009)
        side("seat_back_mount","iron",[(.259,.396),(.316,.395),(.406,.646),(.374,.65)],x,.062)
        for y in (.028,.244):
            put("bolts","brass",cylinder(.015,.021,sides=6),(x,y,.045))
        occlude("pedestal_"+str(i),(x,.139,.206),(.149,.257,.412))
    for i,x in enumerate([-1.376,1.376]):
        slab("endplate","iron",(.172,.375,.063),(np.sign(x)*1.318,.129,.38),.007)
        arm=geom.rounded_path([(x,-.02,.389),(x,-.02,.644),
                              (x,.292,.644),(x,.33,.384)],.074,steps=6)
        put("armrests","iron",sweep(geom.profile_circle(.023,sides=10),arm,crease_deg=45))
        put("arm_grips","brass",cylinder(.026,.176,axis="+y",sides=12),(x,.059,.644))
        occlude("arm_"+str(i),(x,.139,.535),(.052,.382,.269))
    occlude("seat_top",(0,.132,.434),(2.71,.403,.066))
    occlude("seat_back",(0,.357,.571),(2.71,.081,.216))

    # The approach side carries a vitreous enamel station name with cast lettering.
    for x in (-1.52,-1.04,-.55,0,.55,1.04,1.52):
        slab("rear_reeds","limestone",(.061,.036,2.074),(x,.619,1.259),.008)
    for z in (.358,.954,1.963):
        slab("coursing","enamel",(3.383,.049,.068),(0,.618,z),.008)
    for z in (.363,1.966):
        slab("coursing_inlay","brass",(3.343,.012,.015),(0,.643,z))
    for w,h,y,d,c in [(2.94,.688,.64,.042,"iron"),(2.84,.603,.663,.014,"brass"),
                      (2.802,.565,.669,.016,"iron")]:
        slab("nameplate",c,(w,d,h),(0,y,1.454),.005)
    for i,w in enumerate([1.08,.854,.55]):
        slab("rear_wings","brass",(w,.015,.028),(0,.626,.838-.067*i))
    for s in (-1,1):
        for i,w in enumerate([.231,.39,.231]):
            slab("nameplate_trim","brass",(w,.013,.023),(s*(.922+w/2),.680,1.384+i*.07))

    # Hand-drawn condensed capitals. The counters overshoot both end caps.
    glyphs = {
        "I": ([(.265,0),(.265,1),(.405,1),(.405,0)], None),
        "V": ([(0,1),(.141,1),(.335,.195),(.529,1),(.67,1),(.415,0),(.255,0)], None),
        "L": ([(0,1),(.14,1),(.14,.138),(.66,.138),(.66,0),(0,0)], None),
        "S": ([(0,.26),(.14,.26),(.14,.19),(.202,.13),(.462,.13),(.53,.19),
               (.53,.368),(.474,.422),(.145,.486),(0,.61),(0,.86),(.14,1),(.53,1),
               (.67,.86),(.67,.75),(.53,.75),(.53,.81),(.461,.87),(.206,.87),
               (.14,.81),(.14,.666),(.203,.608),(.534,.54),(.67,.421),(.67,.14),
               (.53,0),(.14,0),(0,.14)], None),
        "A": ([(0,0),(.246,1),(.424,1),(.67,0),(.526,0),(.47,.256),
               (.2,.256),(.144,0)], [(.233,.386),(.335,.827),(.437,.386)]),
        "U": ([(0,1),(.14,1),(.14,.192),(.214,.126),(.456,.126),(.53,.192),
               (.53,1),(.67,1),(.67,.138),(.534,0),(.136,0),(0,.138)], None),
        "R": ([(0,0),(0,1),(.502,1),(.645,.866),(.645,.59),(.514,.454),
               (.422,.454),(.67,0),(.512,0),(.266,.454),(.14,.454),(.14,0)],
              [(.14,.58),(.437,.58),(.506,.645),(.506,.8),(.431,.87),(.14,.87)]),
        "O": ([(0,.14),(0,.86),(.14,1),(.53,1),(.67,.86),(.67,.14),(.53,0),(.14,0)],
              [(.142,.204),(.142,.796),(.216,.87),(.454,.87),(.528,.796),
               (.528,.204),(.454,.13),(.216,.13)]),
    }
    for i,c in enumerate("AURORA"):
        shell,hole = glyphs[c]
        glyph = profile(np.array(shell)*.32,.014)
        if hole is not None:
            glyph = cut(glyph, profile(np.array(hole)*.32,.02,-.003))
        put("letters","opal",glyph, (.32*(.335+.9*(2.5-i)),.675,1.294),turn=(90,0,180))

    # Suspended from two ceiling ribs, with a 2.11 m clear passage beneath.
    # This new work follows the original 239 parts to retain their indices.
    z = 2.226
    for s in (-1,1):
        x = s*.628
        put("sign_hangers","brass",cylinder(.014,.131,sides=10),(x,-.436,2.327))
        put("sign_sockets","iron",cylinder(.028,.026,sides=12),(x,-.436,2.333))
        put("sign_sockets","iron",cylinder(.03,.024,sides=12),(x,-.436,2.422))
    slab("arrivals","iron",(1.566,.072,.232),(0,-.436,z),.009,key="arrival_board")
    slab("sign_bead","brass",(1.534,.013,.211),(0,-.475,z),.004)
    slab("sign_field","iron",(1.51,.013,.192),(0,-.484,z),.004)
    glyph_x = [-.501,-.356,-.211,-.101,.003,.146,.291,.436]
    for i,c in enumerate("ARRIVALS"):
        shell,hole = glyphs[c]
        letter = profile(np.array(shell)*.156,.011)
        if hole is not None:
            letter = cut(letter, profile(np.array(hole)*.156,.018,-.003))
        put("arrival_letters","opal",letter,(glyph_x[i]-.023,-.488,z-.078),turn=(90,0,0))
    for s in (-1,1):
        x = .641*s
        panel("sign_stars","brass",[(x+dx,z+dy) for dx,dy in
              [(0,.066),(.014,.012),(.081,0),(.014,-.012),(0,-.066),(-.014,-.012),
               (-.081,0),(-.014,.012)]],-.487,.011)
    occlude("arrival_board_case",(0,-.449,z),(1.566,.10,.232))

    a.gameplay(surface={"mosaic":"tile","wall":"stone","seat":"wood","backrest":"wood",
                        "pillars":"metal","roof":"metal","canopy":"metal"})
    a.targets(closed=["mosaic","seat","canopy","wall","brackets","letters","arrivals","arrival_letters"],
              triangles={0:14000},texels_per_metre=(665,668))
    return a
