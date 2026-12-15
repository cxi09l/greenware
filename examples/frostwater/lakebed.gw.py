"""Pebble trails, lichen-covered granite, fireweed, rushes and cold water."""
from math import cos, sin, hypot, pi
import numpy as np
from PIL import Image, ImageDraw
from greenware import Asset, geom, mesh, draw, drop

from survey import XTENT, SOUTH, NORTH, TREES, survey, verify, path_distance, smooth, reed_sites


PARAMS = {"water_level": 0.0}


def ink(code):
    return np.array(geom.srgb_hex(code)[:3])


def grit():
    rng = np.random.default_rng(630)
    y, x = np.mgrid[:640, :640]*2.*pi/640
    mottling = (7.*np.sin(x*4+y*3+.77*np.sin(5*y)) + 5.*np.sin(x*13-y*15) +
                6.*np.cos(17*x+22*y+np.sin(11*x)) + rng.normal(0., 12., size=x.shape))
    c = np.clip(224.+mottling, 0, 255).astype('uint8')
    image = Image.fromarray(np.repeat(c[...,None], 3, 2))
    brush = ImageDraw.Draw(image)
    for _ in range(2700):
        a, b = rng.integers(0, 640, 2)
        w, h = rng.integers(2, 8), rng.integers(1, 5)
        tint = int(rng.uniform(160, 245))
        brush.ellipse((a, b, a+w, b+h), fill=(tint, tint, tint-8))
        brush.line([(a+1, b), (a+w, b)], fill=(254,250,246))
    return image


def bank_tint(pt, water_level):
    x, y, z = pt
    t = sin(.66*x-1.9*y)+.62*cos(3.6*x+y) + .24*sin(9.2*y-3.3*x)
    mix = smooth(.54+.42*t)
    meadow = ink("#82935C")*(1.-mix)+ink("#D8AC5F")*mix
    exposed = smooth((z-1.07)*.56+.31*t)
    meadow = meadow*(1.-exposed) + exposed*ink("#92928B")
    wet = smooth((.36+water_level-z)*3.8)
    meadow = meadow*(1.-wet)+wet*ink("#574836")
    d = path_distance(x,y)+.045*sin(7*x+3*y)+.071*sin(4*y)
    edge = smooth((d-.53)*2.5)
    trail = ink("#E4BA8D")*(.97-.067*cos(10*d)+.06*t)
    if abs(y) < 3.94:
        edge = 1.
    shade = min(1., .52+.30*min(hypot(x-u,y-v) for _,u,v,_,_ in TREES))
    return tuple(np.clip(shade*(edge*meadow+(1.-edge)*trail), 0., 1.))


def ripples(g, water_level):
    # Watercolour broken into short glints in the direction of the morning breeze.
    rng = np.random.default_rng(2881)
    ny, nx = 1152, 2048
    y, x = np.mgrid[0:ny, 0:nx].astype(np.float32)
    x = (x/(nx-1)-.5)*2*XTENT
    y = (y/(ny-1)-.5)*17.
    across = x*.80 - y*.60
    away = x*.60 + y*.80
    bend = .10*np.sin(3.4*across+2.2*away)+.038*np.cos(4*away-8.*across)
    s = away + .3*bend
    crest = np.sin(32*s+.78*np.sin(9*across+4*away)) + .47*np.cos(61*s+6*across)
    crest += .46*np.sin(12*across+69*away)+.5*np.cos(8*across+16*away)
    crest += .26*np.sin(45*away-2*across) + .28*np.cos(8*away+3.7*across)
    red = 36. + 7*np.sin(.94*across+1.8*away) + 6*np.sin(3*s+across)
    rgb = np.stack([red+14*crest, 115+12*crest+red*.41, 142+red*.39+14*crest], axis=-1)
    # Cool reflections beneath the bridge, warm streaks below the two lamps.
    shadow = np.clip((1.15-np.abs(x+.088*crest))*4., 0., 1.)
    shadow *= np.clip((3.2-np.abs(y))*.93, 0., 1.)
    rgb *= 1. - .48*shadow[...,None]
    path = np.exp(-.73*(.63*(x+4.8)-.78*(y+7.)+.33*crest)**2)
    sun = path*np.clip(.29+.39*crest, 0., 1.)
    rgb += sun[...,None]*np.array([177.,84.,24.])
    for u in (-.788, .788):
        for v in (-2.64, 2.64):
            weight = np.exp(-17*(x-u+1.04+.15*crest)**2-1.65*(y-v+1.12)**2)
            rgb += weight[...,None]*np.clip(.22+.41*crest,0,1)[...,None]*[224.,95.,9.]
    rgb += np.clip(crest-1.82, 0., 1.)[...,None]*np.array([109., 82., 66.])
    # Concentric disturbances around small islands of rushes.
    for _, x0, y0, _ in reed_sites(g, water_level):
        j,i = int((y0/17.+.5)*ny), int((x0/(2*XTENT)+.5)*nx)
        rect = np.s_[j-71:j+71, i-71:i+71]
        d = np.hypot(x[rect]-x0,y[rect]-y0) + .09*bend[rect]
        for radius in (.33,.459,.686):
            ring = np.exp(-((d-radius)/.014)**2)
            rgb[rect] += ring[...,None]*rng.uniform(35., 102.)
    return np.clip(rgb, 0., 255.).astype('uint8')


def granite(a, g, rng, x, y, width, height):
    # Split faces lean the same way across the moraine. A dark foot marks high water.
    base = g.at(x,y).z
    angle = rng.uniform(-.62,.63)
    c,s = cos(angle),sin(angle)
    n = int(rng.integers(5,9))
    depth = width*rng.uniform(.61,1.02)
    profile = [(i*2*pi+rng.uniform(-.25,.25))/n for i in range(n)]
    points, colors, faces = [],[],[]
    warm = rng.choice(["#C6BFAB","#B6B6AE","#B9ADA1","#ACABA7","#99999A"])
    z_lift = rng.uniform(-.10, .20)
    for j, (size, h, tint) in enumerate([(1., -.66, "#474D59"), (.98,.32,"#6A7889"),
                                         (.68,.87,warm)]):
        for i, phi in enumerate(profile):
            u = size*width*cos(phi) + .12*h*width
            v = size*depth*sin(phi)
            z = base + height*(h+z_lift*cos(phi)+rng.uniform(-.092, .092))
            points.append([x+c*u-s*v, y+s*u+c*v, z])
            shade = ink(tint)*rng.uniform(.80,1.10)
            if j == 2 and rng.random() < .27:
                shade *= np.array([.74,.91,.60])
            colors.append(shade)
        if j:
            for i in range(n):
                start = (j-1)*n
                l,r = start+i,start+(i+1)%n
                faces.extend([(l,r,r+n),(l,r+n,l+n)])
    for i in range(1,n-1):
        faces.extend([(0,i+1,i),(2*n,2*n+i,2*n+i+1)])
    a.part(mesh(points, faces, colors=colors, crease_deg=12),
           group="granite" if width>.18 else "shingle", material="gneiss")


def moraine(a, g):
    rng = np.random.default_rng(104)
    for x,y,w,h in [
        (-2.17, 3.48, .92, .73), (-3.26, 4.24, .72, .99), (-4.54, 3.95, .84,.78),
        (-6.15, 5.25, 1.58, 1.39), (1.98, 3.41,.77,.53), (3.76,4.92,.87,.67),
        (5.19,5.34,1.08,1.15), (6.34,5.81,.89,.83), (8.45,7.02,.97,.72),
        (2.25,-3.73,.81,.78), (3.62,-3.31,.77,.39), (-1.86,-3.41,.69,.49),
        (-5.45,-4.26,.72,.58), (-2.71,-5.9,.87,.45),
        (-3.97,8.27,1.08,.61), (4.21,9.,1.19,1.41), (3.63,11.24,.91,.81),
        (-1.88,10.9,1.62,1.24), (-5.,11.,2.15,1.83), (-7.54,7.8,1.44,1.03),
    ]:
        granite(a,g,rng,x,y,w,h)
        for _ in range(5):
            angle, spread = rng.uniform(0,2*pi), rng.uniform(.77,1.55)*w
            u,v = x+spread*cos(angle), y+spread*sin(angle)
            size = rng.uniform(.104,.46)*w
            if path_distance(u,v) > .98+1.24*size:
                granite(a,g,rng,u,v,size,size*rng.uniform(.47,1.39))
    for _ in range(143):
        x, y = rng.uniform(-6.,6.), rng.uniform(-6.9, 8.14)
        if path_distance(x,y)>.98 and -.25 < g.at(x,y).z < 1.34:
            size = rng.uniform(.039,.188)
            granite(a,g,rng,x,y,size,size*rng.uniform(.4,.91))


def grasses(a, g):
    # Neighbouring tussocks belong to separate parts, with a split in the leaf fans.
    rng = np.random.default_rng(4422)
    pigments = [ink(c) for c in ["#DBB254", "#D6C76B", "#97AA57", "#AE563A", "#8D955F"]]
    for quadrant in range(4):
        for aspect in range(2):
            verts, cols, tris = [], [], []
            for ix in range(quadrant%2, 51, 2):
                for iy in range(quadrant//2, 61, 2):
                    x,y = ix*.294-7.5, iy*.298-6.82
                    x += rng.uniform(-.132,.132)
                    y += rng.uniform(-.134,.134)
                    if path_distance(x,y)<1.05 or rng.random()<.30:
                        continue
                    z = g.at(x,y).z
                    if z < -.04:
                        continue
                    choice = int(2.35 + 1.6*sin(2*x+1.4*y)+rng.uniform(-.7,.7))
                    light = pigments[choice]*rng.uniform(.71,1.06)
                    dark = ink("#504929") if choice != 3 else ink("#512E24")
                    h = rng.uniform(.081,.269)*(1.21 if z < .31 else 1.)
                    angle = rng.uniform(.0,pi)
                    dx,dy = cos(angle),sin(angle)
                    for blade in range(3):
                        span = (blade-1)*h
                        w = h*rng.uniform(.075,.123)
                        b = span*.25
                        tip = .72*span + rng.uniform(-.07,.07)*h
                        k = len(verts)
                        verts.extend([(x+(b-w)*dx,y+(b-w)*dy,z-.055),
                                      (x+(b+w)*dx,y+(b+w)*dy,z-.055),
                                      (x+tip*dx+.047,y+tip*dy,z+h*rng.uniform(.7,1.24))])
                        cols.extend([dark,dark,light])
                        tris.append([k,k+1,k+2])
            a.part(mesh(verts,tris,colors=cols,two_sided=True), group="sedge" if aspect else "grain",
                   material="meadow")


def build(p):
    g = survey(p.water_level)
    verify(g, p.water_level)
    a = Asset("lakebed")
    a.material("bog", base_color="#FFFFFF", roughness=.97, base_map=grit())
    a.material("pool", base_color="#FFFFFF", roughness=.29, metallic=.083,
               base_map=ripples(g, p.water_level), glow="#3E7588", glow_strength=.082)
    a.material("gneiss", base_color="#FFFFFF", roughness=.88)
    a.material("meadow", base_color="#FFFFFF", double_sided=True, roughness=.85)
    soil = draw(g.mesh(tile=3.5))
    a.part(mesh(soil.positions, soil.indices, normals=soil.normals, uv0=soil.uv0,
                colors=[bank_tint(pt, p.water_level) for pt in soil.positions]), group="banks", material="bog")
    wet = draw(g.water_mesh())
    uv = wet.positions[:,:2]/np.array([2*XTENT, 17.])+.5
    # Compress only the outer inlet to keep the granular water map inside its bounds.
    outer = uv[:,1] > .85
    uv[outer,1] = .85 + .36*(uv[outer,1]-.85)
    a.part(mesh(wet.positions,wet.indices,normals=wet.normals,uv0=uv), group="lake", material="pool")
    moraine(a,g)
    grasses(a,g)
    a.levels(3, grain=drop(1), shingle=drop(1), sedge=drop(2))
    return a
