"""Alpine Line station trolley No. 27. Metres, Z up, rolls toward -Y.

The two swivel axes are offset from their axle centres by 39 mm. Drive each
roll hinge by distance / radius in radians, wrapped to [-pi, pi]. The rear
axle and four nuts stay still. Luggage sockets are level with the slat tops.
"""
from math import cos, sin, radians, pi

import numpy as np
from PIL import Image, ImageDraw
from greenware import (
    Asset, bevel, box, capsule, chamfer, cut, cylinder, declare, draw, drop,
    fillet, geom, hinge, loft, mesh, revolve, streams, sweep,
)

PARAMS = {
    "width": declare.number(.77, .56, .78, step=.01, unit="m",
                            describe="Overall width across the brass rub rails"),
    "grip_height": declare.number(.94, .90, 1.09, step=.01, unit="m",
                                  describe="Centre of the leather handgrip"),
    "enamel": declare.color("#106069", describe="Railway livery, also used on the wheel spokes"),
    "wear": declare.number(.77, 0, 1, step=.01, describe="Bleached steel-trunk tracks on the oak"),
    "ticket_no": declare.whole(427, 0, 9999, describe="Four-digit baggage claim number"),
    "seed": declare.seed(27, describe="Change the boards and their wear marks"),
}

# The exposed strips run lengthwise across one continuous timber atlas. Each
# board gets a different cut of grain, with knots, dirty ends and scuff tracks.
COUNT, BED_Y, BED_L, FLOOR = 7, -.069, .856, .318
TILLER, BACK, FRAME_FOOT = .529, .376, .301


def oak_map(seed, wear):
    rng = streams(seed)("quartered_oak")
    H, W = 768, 84
    v, u = np.mgrid[0:H, 0:W].astype(float)
    v, u = (v+.5)/H, (u+.5)/W
    strips = []
    for n in range(COUNT):
        knot_x, knot_y = rng.uniform(.03, .96), rng.uniform(.13, .87)
        y = (v-knot_y)*9
        x = u-knot_x
        r = np.hypot(x, y*1.4)
        warp = (.044*np.sin(13*v+rng.uniform(0, 6)) + .013*np.cos(v*31+u*4)
                + .025*np.sin(6*v-5*u) + .17*x*np.exp(-r*r*8))
        g = (u + warp) * rng.uniform(26, 42) + 3*np.cos(3*v+u*2) + 2*n
        grain = 4*np.cos(g) - 9*np.maximum(0, np.sin(g*2.12))**6 + 3*np.sin(4.2*g)
        grain += 1.7*np.cos(7*g) - (36 + 17*np.sin(68*r))*np.exp(-r*r*105)
        edge = np.minimum(u, 1-u)
        stain = -30*np.exp(-edge*49) - 27*np.exp(-np.minimum(v, 1-v)*39)
        scuffs = np.zeros_like(u)
        for _ in range(20):
            start, length = rng.uniform(0, 1), rng.uniform(.02, .32)
            ledge = u-rng.uniform(.02, .98)-rng.uniform(-.55, .55)*(v-start)
            mask = np.maximum(0, 1-abs(v-start)/length)
            scuffs += rng.uniform(-16, 50)*np.exp(-(ledge/rng.uniform(.004, .015))**2)*mask
        weather = (12 + 9*np.cos(8*u + n) + 7*np.sin(v*12 + n))*np.sin(pi*v)**2
        weather += 27*np.exp(-((edge-.041)*44)**2)*(1+np.cos(v*29))*.5
        colour = np.array([164., 95., 46.]) + rng.uniform(-14, 17)
        luma = grain + stain + rng.normal(0, 3.3, size=v.shape)
        timber = colour + luma[..., None]*[1., .88, .63]
        timber += wear*(weather+scuffs)[..., None]*[1., 1.35, 1.43]
        strips.append(timber)
    return np.concatenate(strips, axis=1).clip(0, 255).astype(np.uint8)


def slat(shape, w, i):
    # Map the chamfer and both edges into the same cut of oak. Side grain
    # curls down the side of each board over the edge.
    x, y, z = shape.positions.T
    nx, ny, nz = shape.normals.T
    s = .5 + x/w
    t = .5 + y/BED_L
    s = np.where(abs(nx)>.96, .5+nx*(.328 + z/w), s)
    t = np.where(abs(ny)>.96, .5+ny*(.476 + z/BED_L), t)
    uv = np.column_stack(((i + .022 + .956*s)/COUNT, .003 + .994*t))
    return mesh(shape.positions, shape.indices, normals=shape.normals, uv0=uv)


def pipe(points, r, bend, sides=12, steps=5):
    path = geom.rounded_path(points, radius=bend, steps=steps)
    return sweep(geom.profile_circle(r, sides=sides), path, crease_deg=55)


def slab(w, l, r, h):
    profile = geom.profile_rounded_rect(w, l, r, corner_steps=5)
    return loft([profile, profile], h, crease_deg=48)


def plate(vertices, thickness, reverse=False):
    """Extrude an x,z drawing toward the front, or its reverse on the back."""
    path = np.asarray(vertices, float)
    x, z = path.T
    if (x*np.roll(z,-1) - z*np.roll(x,-1)).sum() < 0:
        path = path[::-1].copy()
    return loft([path, path], thickness, turn=(90, 0, 180 if reverse else 0))


def crest(add, xpost):
    """Two-sided winged sunrise. The stepped fins double as a cross brace."""
    zc = .994
    for i in range(3):
        length = 2*xpost - .067*i
        z = zc+.039-.035*i
        add("wing", "seaglass", bevel(box(length, .020, .034), .004, segments=1),
            at=(0, BACK, z))
        add("pinstripe", "brass", box(length-.011, .025, .009),
            at=(0, BACK, z+.003))
    silhouette = [(-.065, .124), (.065, .124), (.121, .065), (.121, -.050),
                  (.084, -.094), (0, -.132), (-.084, -.094), (-.121, -.050), (-.121, .065)]
    add("crest_rim", "brass", plate(silhouette, .033), at=(0, BACK+.0165, zc))
    for rev in (False, True):
        d = 1 if rev else -1

        def face(group, finish, shape, depth, h, **kwargs):
            add(group, finish, plate(shape, h, rev), at=(0, BACK+d*depth, zc), **kwargs)

        face("crest_field", "seaglass", np.array(silhouette)*.915, .0165, .004)
        # Bronze rays emerging from a fired vermilion sun.
        for k in range(9):
            angle = (k+1)*pi/10
            end = .094 if k%2 == 0 else .080
            def ray(r, s):
                return (r*cos(angle)-s*sin(angle), .008+r*sin(angle)+s*cos(angle))
            face("sunbeam", "brass",
                 [ray(.044,-.002), ray(end,-.0062), ray(end,.0062), ray(.044,.002)], .0205, .003)
        axis = "+y" if rev else "-y"
        add("sunrim", "brass", cylinder(.041, .005, axis=axis, sides=28),
            at=(0, BACK+d*.0205, zc+.008))
        add("sun", "vermilion", cylinder(.0355, .0025, axis=axis, sides=28),
            at=(0, BACK+d*.0255, zc+.008))
        face("summit", "brass", [(-.101,-.051),(-.037,.037),(.005,-.011),(.042,.019),
                                  (.101,-.051)], .018, .012)
        face("snowfield", "ivory", [(-.094,-.049),(-.037,.028),(.03,-.049),
                                     (-.026,-.018),(-.036,-.029),(-.044,-.014)], .030, .0025)
        face("snowfield", "ivory", [(.014,-.013),(.041,.011),(.092,-.049),
                                     (.042,-.016),(.031,-.028)], .030, .0025)
        for i in range(3):
            w, h = .074-.022*i, -.061-.013*i
            face("ice", "brass", [(-w,h),(w,h),(w-.008,h-.006),(-w+.008,h-.006)], .0205, .0025)


def numberplate(add):
    # Raised station fleet number. Hand-drawn geometric figures on the nose.
    front = -.546
    outline = [(-.054, .030),(.054,.030),(.074,0),(.054,-.030),(-.054,-.030),(-.074,0)]
    add("fleet_badge", "brass", plate(outline,.006), at=(0,front,.274))
    add("fleet_inlay", "vermilion", plate(np.array(outline)*.84,.003), at=(0,front-.006,.274))
    two = [(-.026,.017),(-.005,.017),(-.005,.002),(-.020,-.008),(-.020,-.011),
           (-.004,-.011),(-.004,-.017),(-.027,-.017),(-.027,-.005),(-.012,.005),
           (-.012,.011),(-.026,.011)]
    seven = [(.004,.017),(.027,.017),(.027,.011),(.013,-.017),(.005,-.017),(.019,.011),(.004,.011)]
    for outline in (two, seven):
        add("numerals", "ivory", plate(outline,.002), at=(0,front-.009,.274))
    for s in (-1,1):
        add("studs", "brass", cylinder(.0034,.002,axis="-y",sides=8),
            at=(s*.049,front-.009,.274))


def wheel_set(a, add, w):
    """A fixed full rear axle and two trailing, one-sided swivel forks."""
    rear_track, front_track = w/2-.054, w/2-.134
    ry, rz, fy, fz = .317, .114, -.405, .089
    trail = .039
    rear_pin = add("rear_axle", "brass",
                   cylinder(.010, 2*(rear_track+.036), axis="+x", sides=14,
                            at=(-rear_track-.036,0,0)), at=(0, ry, rz))
    for s, hand in ((-1, "left"), (1, "right")):
        rx, fx = s*rear_track, s*front_track
        axis = "+x" if s>0 else "-x"
        # The whole swept caster envelope stays under the deck, including a
        # broadside turn. Angle the stamped ribs to meet the inset bearings.
        add("bearer", "seaglass", bevel(box(.044,.594,.022),.005,segments=1),
            at=((rx-s*.046+fx)/2,-.055,.239),turn=-s*3.27)
        add("rear_hanger", "seaglass", loft([(.018,.043),(.026,.113)], .136),
            at=(rx-s*.046, ry, rz-.004))
        add("hanger_boss", "seaglass", cylinder(.024, .029, axis=axis, sides=18),
            at=(rx-s*.060, ry, rz))
        add("spring_pad", "brass", bevel(box(.039,.13,.012),.003,segments=1),
            at=(rx-s*.046, ry,.241))

        # The brass bearing is fixed to the chassis. The lower cup and fork turn together.
        add("fixed_race", "brass", cylinder(.042,.011,sides=20), at=(fx,fy,.235))
        fork = add("swivel", "seaglass", cylinder(.040,.022,axis="-z",sides=20),
                   at=(fx,fy,.235), moves=hinge("z",(-180,180)),key="steer_front_"+hand)
        arm = add("fork_arm", "seaglass", loft([(.016,.037),(.020,.057)],.137,
                  at=(-s*.034,.001,-.005),turn=(17,0,0)),at=(0,trail,fz-.235),on=fork)
        yoke = add("fork_boss", "seaglass",
                   cylinder(.022,.022,axis=axis,sides=16,at=(-s*.045,0,0)),on=arm)
        front_pin = add("leading_axle", "brass",
                        cylinder(.009,.075,axis=axis,sides=14,at=(-s*.047,0,0)),on=yoke)
        add("grease_cap", "brass", cylinder(.013,.006,axis=axis,sides=6),
            at=(-s*.050,0,0),on=front_pin)

        for front in (False, True):
            name = ("front_" if front else "rear_")+hand
            pin = front_pin if front else rear_pin
            x = 0 if front else rx
            r,b = (fz,.019) if front else (rz,.025)
            axle = .009 if front else .010

            def ring(profile, count=None):
                return revolve([*profile,profile[0]],axis=axis,sides=count)

            # Each joint starts at its bearing. Keep the spokes and rim on that
            # frame, so the hub, tread and polished trim rotate as one assembly.
            roll = add("hub","seaglass",ring([
                (axle+.0015,-1.1*b),(.239*r,-1.1*b),(.267*r,-.71*b),
                (.267*r,.71*b),(.229*r,1.1*b),(axle+.0015,1.1*b)
            ],16),at=(x,0,0),on=pin,key="roll_"+name,moves=hinge("+x", (-180,180)))
            for i in range(8):
                angle = 45*i
                start = .205*r
                spoke = add("spoke","seaglass",loft([(1.06*b,.186*r),(.72*b,.117*r)],.472*r,
                            at=(0,-start*sin(radians(angle)),start*cos(radians(angle))),
                            turn=(angle,0,0)),on=roll)
            rim = add("rim","seaglass",ring([(.64*r,-.66*b),(.8*r,-.85*b),(.8*r,.85*b),
                                             (.712*r,.85*b),(.64*r,.64*b)]),on=spoke)
            add("whitewall","brass",ring([(.724*r,.85*b),(.78*r,.85*b),(.78*r,.96*b),
                                          (.724*r,.96*b)]),on=rim)
            tyre = ring([(.78*r,-.78*b),(.86*r,-b),(.946*r,-b),(r,-.68*b),
                         (r,.68*b),(.946*r,b),(.86*r,b),(.78*r,.78*b)])
            add("tread_"+name,"rubber",tyre,on=rim)
            # Keep each wheel blocker on its stationary spindle. A rotating
            # box would dig its corners into the platform.
            washer = add("washer","brass",cylinder(.211*r,.004,axis=axis,sides=16),
                         at=(x+s*(1.1*b+.001),0,0),on=pin)
            add("axle_nut","brass",cylinder(.142*r,.010,axis=axis,sides=6),
                at=(s*.003,0,0),on=washer)
            a.collider(box(2*b,1.55*r,2*r),at=(x,0,0),name="wheel_"+name,on=pin)


def claim_stock(number, seed):
    """Print the claim check in a geometric station hand, with no external typeface."""
    u, v = np.meshgrid(np.arange(730), np.arange(485))
    rng = streams(seed)("ticket_pulp")
    stain = 19*np.exp(-np.minimum.reduce([u, 729-u, v, 484-v])/20)
    pulp = np.array([249,230,186]) + (rng.normal(0,3,u.shape)-stain)[...,None]
    image = Image.fromarray(np.clip(pulp,0,255).astype(np.uint8))
    pen = ImageDraw.Draw(image)
    ink, scarlet = "#163A41", "#B33D25"

    # Tear-off tab with the railway's wing motif. A perforated stub repeats
    # the mountain silhouette on the large medallion.
    for s in (-1,1):
        for i in range(3):
            pen.line([(365+s*49,26+i*14),(365+s*(290-37*i),26+i*14)],scarlet,7)
    pen.polygon([(321,60),(365,14),(409,60)],fill=ink)
    pen.polygon([(349,38),(365,20),(382,38),(364,32)],fill="#FFF3D0")
    pen.rectangle((51,163,678,433),outline=scarlet,width=6)
    for y in range(179,422,22):
        pen.line([(220,y),(220,y+9)],scarlet,5)
    pen.ellipse((102,223,177,298),fill=scarlet)
    pen.polygon([(62,326),(110,260),(137,287),(163,251),(209,326)],fill=ink)
    pen.polygon([(112,271),(142,306),(108,291),(82,311)],fill="#FAEAC2")
    pen.polygon([(162,262),(186,297),(164,285),(145,300)],fill="#FAEAC2")
    for row in range(3):
        pen.line([(78+row*14,343+row*13),(194-row*14,343+row*13)],scarlet,6)

    # Stroke coordinates for four individually numbered figures.
    digits = (
        [(1,0),(3,0),(4,1),(4,5),(3,6),(1,6),(0,5),(0,1),(1,0),(2,0)],
        [(0,1),(2,0),(2,6),(0,6),(4,6)],
        [(0,1),(1,0),(3,0),(4,1),(4,2),(0,5),(0,6),(4,6)],
        [(0,0),(4,0),(2,3),(3,3),(4,4),(4,5),(3,6),(0,6)],
        [(3,6),(3,0),(0,4),(4,4)],
        [(4,0),(0,0),(0,3),(3,3),(4,4),(4,5),(3,6),(0,6)],
        [(4,0),(2,0),(0,2),(0,5),(1,6),(3,6),(4,5),(4,4),(3,3),(0,3)],
        [(0,1),(0,0),(4,0),(1,6)],
        [(1,3),(0,2),(0,1),(1,0),(3,0),(4,1),(4,2),(3,3),(1,3),
         (0,4),(0,5),(1,6),(3,6),(4,5),(4,4),(3,3)],
        [(0,6),(2,6),(4,4),(4,1),(3,0),(1,0),(0,1),(0,2),(1,3),(4,3)],
    )
    for n, fig in enumerate(f"{number:04d}"):
        points = [(266+104*n+15*x,216+26*y) for x,y in digits[int(fig)]]
        pen.line(points,fill=ink,width=18,joint="curve")
    for y in (186,407):
        pen.line([(250,y),(656,y)],scarlet,4)
    return image


def ticket_holder(a, add, p, x):
    """Open at the top, with a one-millimetre card behind a real window."""
    y = -.184
    a.material("paper", base_color="#FFFFFF", roughness=.85, base_map=claim_stock(p.ticket_no,p.seed))
    # Two straps bridge the existing rail and lower brass guard. Mounts, plate
    # and two folded edges all fit inside the trolley's overall rub rail width.
    for side in (-1,1):
        mount_y = y + side*.067
        add("ticket_bands", "brass", cylinder(.0175,.014,axis="+y",sides=12),
            at=(x,mount_y-.007,.436))
        add("ticket_bands", "brass", cylinder(.011,.014,axis="+y",sides=10),
            at=(x,mount_y-.007,.377))
        add("ticket_tabs", "brass", box(.009,.012,.062),at=(x+.012,mount_y,.406))
        add("ticket_guides", "brass", box(.004,.006,.077),at=(x+.021,y+side*.077,.412))
    add("ticket_back", "brass", chamfer(box(.004,.166,.095),.0012),at=(x+.017,y,.414))
    add("ticket_rest", "brass", box(.004,.148,.008),at=(x+.021,y,.374))
    aperture = cut(box(.004,.164,.085),box(.010,.132,.061,at=(0,0,.004)))
    add("ticket_frame", "brass", chamfer(aperture,.00075),at=(x+.025,y,.411))
    for side in (-1,1):
        for z in (.381,.441):
            add("ticket_fastener", "seaglass", cylinder(.0036,.0018,axis="+x",sides=8),
                at=(x+.027,y+side*.0735,z))
    # Clip both top corners so the ticket can be lifted by the little tab.
    outline = [(-.073,-.0485),(.073,-.0485),(.073,.0425),(.067,.0485),
               (-.067,.0485),(-.073,.0425)]
    card = draw(loft([outline,outline],.001,turn=(90,0,90)))
    cx, cy, cz = card.positions.T
    uv = np.column_stack((.5+cy/.146,.5-cz/.097))
    # Fold the ink around the thin edges without collapsing side UVs.
    uv[:,0] -= card.normals[:,1]*cx/.146
    uv[:,1] += card.normals[:,2]*cx/.097
    uv = .002 + .996*uv
    add("ticket", "paper", mesh(card.positions,card.indices,normals=card.normals,uv0=uv),
        at=(x+.01925,y,.4265),key="paper_ticket")


def build(p):
    a = Asset("trolley")
    a.material("seaglass",base_color=p.enamel,metallic=.23,roughness=.29)
    a.material("brass",base_color="#EDB765",metallic=.72,roughness=.28)
    a.material("rubber",base_color="#27212A",roughness=.76)
    a.material("ivory",base_color="#FFF1CB",roughness=.38)
    a.material("vermilion",base_color="#D94F2B",metallic=.13,roughness=.31)
    a.material("oxblood",base_color="#793629",roughness=.59)
    a.material("oak",base_color="#FFFFFF",base_map=oak_map(p.seed,p.wear),roughness=.63)
    groups = set()

    def add(group, mat, shape, **kw):
        groups.add(group)
        return a.part(shape,group=group,material=mat,**kw)

    w = p.width
    # The exact 44 mm fillet runs around the four corners of the load bed.
    chassis = add("chassis","seaglass",fillet(box(w-.008,.976,.058),.044,edges="sides"),
                  at=(0,-.058,.274),key="bed_frame")
    for z,t in ((.254,.004),(.285,.009)):
        add("rub_rail","brass",slab(w,.984,.048,t),at=(0,-.058,z))
    # A low raised lip protects end grain. The boards sit 5 mm proud.
    add("lip","seaglass",slab(w-.018,.966,.039,.010),at=(0,-.058,.303))
    pitch = (w-.088)/COUNT
    board = draw(bevel(box(pitch-.004,BED_L,.022),.0024,segments=1))
    for i in range(COUNT):
        x = (i-(COUNT-1)/2)*pitch
        add("oak_floor","oak",slat(board,pitch-.004,i),at=(x,BED_Y,FLOOR-.011))
        for s in (-1,1):
            add("studs","brass",cylinder(.0057,.0018,sides=10),
                at=(x,BED_Y+s*(BED_L/2-.028),FLOOR))
    numberplate(add)

    # Two strong uprights bend into one continuous overhead bow.
    xp = w/2-.033
    add("hoop","seaglass",pipe([
        (-xp,BACK,FRAME_FOOT),(-xp,BACK,1.181),(xp,BACK,1.181),(xp,BACK,FRAME_FOOT)
    ],.019,.093,16,8),key="porter_frame")
    for z in (.426,.808):
        add("sill","seaglass",cylinder(.014,2*xp,axis="+x",sides=14),
            at=(-xp,BACK,z))
    add("spine","seaglass",cylinder(.012,.482,sides=12),at=(0,BACK,.426))
    for s,hand in ((-1,"left"),(1,"right")):
        x = s*xp
        add("shoes","brass",chamfer(box(.057,.065,.026),.005),
            at=(x,BACK,.318))
        add("sleeve","brass",cylinder(.023,.066,sides=14),at=(x,BACK,.324))
        for z in (.408,.788,p.grip_height-.019):
            add("clasp","brass",cylinder(.022,.037,sides=14),at=(x,BACK,z))

        # Slip luggage onto the clear front. Retain its sides with ascending rails.
        add("cheek_"+hand,"seaglass",pipe([
            (x,-.454,.305),(x,-.454,.436),(x,.135,.436),(x,BACK,.697)
        ],.0145,.060,12,5))
        add("toe","brass",cylinder(.020,.047,sides=14),at=(x,-.454,.309))
        add("sweep_trim","brass",pipe([
            (x,-.454,.377),(x,.149,.377),(x,BACK,.603)
        ],.007,.055,10,4))
        add("clasp","brass",cylinder(.022,.045,sides=14),at=(x,BACK,.677))
        # The lower grille fans outward to echo the sun on the station crest.
        for u,v in ((.12,.34),(.35,.77)):
            add("fan","brass",pipe([
                (x*u,BACK,.426),(x*u,BACK,.518),(x*v,BACK,.740),(x*v,BACK,.808)
            ],.009,.061,10,4))
        add("strut","brass",cylinder(.009,.148,sides=10),at=(x*.62,BACK,.808))

        a.collider(box(.035,.59,.112),name="side_"+hand,at=(x,-.157,.370))
        a.collider(box(.035,.327,.109),name="brace_"+hand,at=(x,.246,.530),turn=(46,0,0))

    crest(add,xp)
    # A separate rearward push bar leaves room for gloved knuckles.
    bar = p.grip_height
    add("push_bar","brass",pipe([(-xp,BACK,bar),(-xp,TILLER,bar),
                                 (xp,TILLER,bar),(xp,BACK,bar)],.016,.063,14,6))
    reach = xp-.081
    # Turned barrel ends and slight swells at each palm.
    leather = [(0,0),(.021,0),(.021,.037),(.019,reach*.26),(.021,reach*.42),
               (.019,reach*.79),(.020,reach*.88)]
    leather += [(radius,2*reach-x) for radius,x in reversed(leather)]
    handle = add("grip","oxblood",revolve(leather,axis="+x",sides=16),
                 at=(-reach,TILLER,bar),key="push_handle")
    for s,hand in ((-1,"left"),(1,"right")):
        axis = "+x" if s>0 else "-x"
        add("ferrule","brass",cylinder(.023,.016,axis=axis,sides=20),
            at=(s*(reach-.006),TILLER,bar))
        for k in range(2):
            add("wrap","brass",cylinder(.022,.003,axis=axis,sides=16),
                at=(s*(reach-.021-k*.012),TILLER,bar))
        a.attach("grip_"+hand,on=handle,at=(reach+s*.58*reach,0,0))
    a.attach("handgrip",on=handle,at=(reach,0,0))
    for socket,dy in (("luggage",0),("luggage_front",-.205),("luggage_rear",.205)):
        a.attach(socket,on=chassis,at=(0,BED_Y+dy+.058,FLOOR-.274))
    a.collider(box(w,.984,.073),name="deck",at=(0,-.058,.2815))
    a.collider(box(2*xp+.038,.043,.873),name="backrest",at=(0,BACK,.7545))
    a.collider(capsule(.023,2*xp,axis="+x"),name="handle",at=(-xp,TILLER,bar))

    wheel_set(a,add,w)
    ticket_holder(a,add,p,xp)
    a.gameplay(surface={"ticket":"paper","chassis":"metal","grip":"leather","oak_floor":"wood",
                        **{g:"rubber" for g in sorted(groups) if g.startswith("tread_")}},
               project={"station":{"fleet_number":27,"ticket_number":f"{p.ticket_no:04d}",
                                   "wheel_radii_m":{"front":.089,"rear":.114},
                                   "caster_trail_m":.039,"load_area_m":[w-.130,.802],
                                   "case_pair_m":[w-.130,.377]}})
    a.levels(3,ticket_fastener=drop(1),studs=drop(1),wrap=drop(1),sunbeam=drop(2),
             ice=drop(1),whitewall=drop(1),grease_cap=drop(2))
    a.targets(triangles={0:16000,1:12000,2:10500},max_gap_m=.0018,closed=sorted(groups))
    return a
