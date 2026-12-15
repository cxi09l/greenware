"""Six imaginary ports and a painted celestial vault. Every pigment comes from this program."""
from math import pi, cos, sin
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw


# Distant sky, haze, cloud shadow, warm cloud rim, sea, mineral, snow, near rocks.
PALETTES = [
    "16273c debcab 354351 efc795 132f3b 877070 d6decf 181821",
    "596b73 f8d393 96826c ffdf9d 406567 a0825e ffdaa1 332627",
    "214b64 e7d6b2 586778 fddcad 24424b 68656a efe5b8 25212c",
    "1a2d47 e08051 563d4c ffa551 262539 895243 f8b455 24182b",
    "52636e f3e5c9 81848b f6e3c4 435b6a 8f7768 fcdfb5 202439",
    "10273c b39c76 484456 d7bb81 234a4c 435c5e cfcbbb 171926",
]


def colour(s):
    return np.array(list(bytes.fromhex(s)), dtype=np.float32)


def blend(a, b, w):
    return a + np.clip(w, 0., 1.)[..., None]*(b-a)


def canvas(a):
    return Image.fromarray(np.clip(a, 0., 255.).astype(np.uint8))


def paintcol(a):
    return tuple(np.clip(a, 0, 255).astype(int))


def field(r, w, h, frequency, stretch=1., persistence=.64, octaves=6):
    """Multiscale turbulence, with shorter vertical brushwork for ripples."""
    layer = np.zeros((h, w), np.float32)
    for i in range(octaves):
        sy = min(h, int(frequency*stretch*2**i)+1)
        sx = min(w, int(frequency*w/h*2**i)+1)
        grain = Image.fromarray(r.standard_normal((sy, sx)).astype("f"))
        layer += persistence**i*np.asarray(grain.resize((w, h), Image.Resampling.BICUBIC))
    return layer


def pigment(r, image, scale=1.):
    """Break edges along brush strokes and leave a fine tooth in the glazed surface."""
    w,h = image.size
    y,x = np.indices((h,w), dtype='f')
    flecks = field(r,w,h,75,1.3,.60,3)
    fibres = r.standard_normal((h,w)).astype("f")
    dx = (1.6*flecks + .4*fibres)*scale
    dy = (field(r,w,h,100,1.1,.55,3)+.35*fibres)*scale
    ground = np.asarray(image)
    plate = ground[np.clip(np.rint(y+dy).astype(int),0,h-1),np.clip(np.rint(x+dx).astype(int),0,w-1)].astype("f")
    surface = flecks + .38*fibres
    ridge = np.clip(surface-np.roll(surface,1,0),-1,1)*4.3 + .7*flecks + fibres*1.6
    return canvas(plate + ridge[...,None])


def sky(r,x,y,sun,top,haze,shadow,rim):
    h,w = x.shape
    deep = np.hypot((x-sun[0])*w/h,y-sun[1])
    atmosphere = blend(top,haze,np.clip(y*1.33+.44-.91*deep,.0,1.)*.65 + y*.83)
    clouds = field(r,w,h,3.5,1.32,.73,7)
    thickness = np.clip((clouds+.04 + 1.7*deep-2.7*y)*1.7+.82,0,1)
    lit = .24 + .62*(np.roll(thickness,4,0)-thickness) + .15*clouds + .74*np.exp(-deep*3.8)
    mass = blend(shadow,rim,lit)
    atmosphere = blend(atmosphere,mass,thickness*.95)
    return atmosphere + (np.exp(-deep*8)*.84+np.exp(-(deep/.035)**6)*.95)[...,None]*rim


def port(d, x, y, width, r, rock, facing, shade, kind):
    """A hillside settlement, the side lit colonnade and a tower on its skyline."""
    def rect(a,b,c,e,col):
        d.rectangle((x+a*width,y+b*width,x+c*width,y+e*width),fill=paintcol(col))
    # A podium joins the outlying houses to the cliff, even across a deep cleft.
    d.polygon([(x+width*a,y+width*b) for a,b in ((-.76,.24),(-.22,-.005),(.23,-.018),(.73,.20),(.56,.65),(-.42,.65))],paintcol(rock))
    for _ in range(58):
        p = r.uniform(-.76,.76)
        base = p*p*.26+.065+r.uniform(-.024,.025)
        size = r.uniform(.012,.1)
        lift = r.uniform(.026,.105)
        v = (1.-abs(p))*.19+r.uniform(.15,.61)
        rect(p,base-lift,p+size,base+.14,rock)
        rect(p,base-lift,p+size*.54,base+.01,rock*(1-v)+facing*v)
    if kind==0:  # hillside temple with a triangular pediment
        for a in (-.24,-.145,-.05,.05,.145,.24):
            rect(a,-.224,a+.046,.036,shade)
            rect(a,-.224,a+.02,.025,facing)
        rect(-.29,-.26,.34,-.202,facing*.84)
        d.polygon([(x+width*a,y+width*b) for a,b in ((-.34,-.265),(.032,-.409),(.38,-.265))],paintcol(shade))
        for j in range(3):
            rect(-.28-.027*j,.012+j*.026,.33+.027*j,.033+j*.026,rock*.32+facing*.68)
    elif kind==1:
        rect(-.075,-.49,.066,.075,shade)
        rect(-.075,-.48,-.019,.018,facing*.95)
        for j in (-.48,-.46,-.19,-.085):
            rect(-.093,j,.085,j+.018,facing)
        rect(-.055,-.536,.058,-.483,facing)
        rect(-.008,-.616,.008,-.528,shade)
        d.polygon([(x-.073*width,y-.53*width),(x,y-.607*width),(x+.063*width,y-.53*width)],paintcol(rock))
    else:
        for offset,scale in ((-.15,1),(.22,.48)):
            cx=x+offset*width
            rad=.19*width*scale
            d.ellipse((cx-rad,y-2*rad,cx+rad,y+.01*width),fill=paintcol(shade))
            d.arc((cx-rad,y-2*rad,cx+rad,y+.01*width),168,279,fill=paintcol(facing),width=4)
            rect(offset-.023*scale,-.47*scale,offset+.023*scale,-.36*scale,shade)
            for j in range(6):
                a=offset+(-.174+j*.065)*scale
                rect(a,-.135*scale,a+.032*scale,.022,facing*.73)
            rect(offset-.22*scale,-.16*scale,offset+.22*scale,-.128*scale,facing*.91)


def voyage(i):
    w,h = 768,512
    r = np.random.default_rng(11431+i)
    high,fog,cold,gold,sea,rock,light,dark = [colour(s) for s in PALETTES[i].split()]
    y,x = np.indices((h,w), dtype=np.float32)
    x,y=x/w,y/h
    sun = (.64+r.uniform(-.06,.09),(.31,.54,.36,.585,.47,.21)[i])
    horizon = (.66,.71,.59,.61,.62,.71)[i]
    plate = sky(r,x,y,sun,high,fog,cold,gold)
    ribbon = field(r,w,h,8,2.5)
    for j in range(4):
        curve = (ribbon[j*41]*.013 + .066*np.sin(9*x[0]+1.35*j) +
                 .17*np.sin(3*x[0]-2.4)+horizon-.06+j*.05)
        mask = (y>curve)&(y<horizon+.01)
        plate[mask] = (fog*.78+high*.22-j*16)[None,:]+ribbon[mask,None]*4
    ripples = field(r,w,h,26,7.0,.71,4)
    sea_tint = sea + (ripples*7+28-100*(y-horizon))[...,None]
    beam = np.exp(-((x-sun[0])/(.025+.31*(y-horizon).clip(0)+.012*ripples.clip(.0)))**2)
    water = blend(sea_tint, gold, (ripples*.41+.43)*beam + .35*np.exp(-14*np.abs(y-horizon)))
    plate[y>=horizon] = water[y>=horizon]
    origin=(.17,.31,.245,.315,.19,.29)[i]
    radius=(.205,.29,.24,.265,.215,.20)[i]
    altitude=(.365,.30,.185,.32,.27,.41)[i]+.035*r.random()
    surface = field(r,w,h,8,1.0,.77,6)
    cliff = horizon-altitude*(1-(x-origin)**2/(radius*radius)).clip(0,1)**.43
    if i in (0,2,4):
        cliff=np.minimum(cliff, horizon-altitude*(1.24-x/(origin+radius))+.026*surface)
    else:
        cliff=np.minimum(cliff,horizon-.13*np.exp(-((x-.07)/.14)**2))
    edge = cliff + .017*surface+.012*ribbon
    edge = np.minimum(edge,horizon-altitude+.044+(x-origin)**2*2.8)
    bank = horizon+.215-.25*x+.016*ripples
    land = (y>edge)&(y<bank)&(x<origin+radius+.085+surface*.033)
    diffuse = np.clip(.37 + .14*surface+.06*ribbon + 1.5*(x-origin) - (y-.46)*.52,0.,1.)
    face = blend(dark,rock,diffuse)
    face = blend(face, light, .42*(diffuse-.5)*np.maximum(.0,ribbon))
    plate[land]=face[land]
    breakers=field(r,w,h,13,4.0,.64,5)
    for j in range(5):
        line = .7+.079*j+.028*surface+.007*breakers
        crest = .014+.018*j
        foam = np.exp(-((y-line)/crest)**2)
        wave = (y>horizon)&(~land)
        spray = np.clip(foam*(.34+.36*breakers+.28*ripples+.28*(1-x)),0.,1.)
        plate[wave] = blend(plate, light, spray)[wave]
    frame = canvas(plate)
    d = ImageDraw.Draw(frame)
    port(d,origin*w,(horizon-altitude+.009)*h,radius*w,r,dark,light,rock*.7+dark*.3,i%3)
    # Sails cross the bright water. Endpoints remain individual at large viewing sizes.
    for s in range(1+(i%3)):
        p,q = (.59+.13*s+.034*r.normal())*w, (horizon+.045+.022*s)*h
        scale = (1.-s*.28)*w*(.11 if i in (2,3,5) else .062)
        def pt(a,b):
            return (p+a*scale,q+b*scale)
        d.polygon([pt(-.5,-.07),pt(.56,-.1),pt(.28,.06),pt(-.26,.06)],paintcol(dark))
        for a,m in ((-.22,-1.05),(.13,-.77)):
            d.line([pt(a,-.03),pt(a,m)],paintcol(dark),1)
            d.polygon([pt(a,m),pt(a+.36,-.15),pt(a,-.22)],paintcol(gold*.82))
            d.line([pt(a,m),pt(-.48,-.12)],paintcol(cold),1)
    for _ in range(14):
        cx,cy = r.normal(.67,.075)*w,r.normal(.30,.069)*h
        size = r.uniform(1.35,5.5)
        d.line([(cx-size,cy-1),(cx,cy+.47*size),(cx+size,cy-2)],paintcol(dark),1)
    if i%2:
        frame=frame.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return pigment(r,frame,.58)


def celestial():
    """The vault crosses the stars twice, from both ends of the nave."""
    r = np.random.default_rng(4102)
    w,h = 1920,1280
    y,x = np.indices((h,w),dtype=np.float32)
    x,y = x/w,y/h
    gauze=field(r,w,h,3.7,1.4,.71,7)
    deep=colour('0f203b')
    bright=colour('395882')
    ground=blend(deep,bright,.27+.1*gauze+1.3*np.abs(y-.5))
    # Glazed cloud banks at the spring line and scattered constellations at the crown.
    condensate=np.clip(1.6*gauze + (np.abs(y-.5)-.315)*23 + np.sin(20*x)*.72,0,1)
    glint=np.roll(condensate,6,axis=0)-condensate
    clouds=blend(colour('514d61'),colour('f3c787'),.24+.18*gauze+glint*.83)
    plate=canvas(blend(ground,clouds,condensate*.82))
    d=ImageDraw.Draw(plate)
    brass=paintcol(colour('ddac58'))
    for j in range(1700):
        cx=r.uniform(0,w)
        cy=r.uniform(0,h)
        radius=r.uniform(.4,2.15)
        if condensate[int(cy),int(cx)]<.7:
            d.ellipse((cx-radius,cy-radius,cx+radius,cy+radius),fill=brass)
    # A different engraved phase of the solar dial in every bay.
    for bay in range(6):
        ox=(bay+.5)*w/6
        def xy(angle,rad):
            return (ox+cos(angle)*rad,h*.5+sin(angle)*rad)
        for radius,stroke in ((129,2),(120,4),(84,1),(46,3),(29,1)):
            d.ellipse((*xy(5*pi/4,radius*2**.5),*xy(pi/4,radius*2**.5)),outline=brass,width=stroke)
        for k in range(72):
            a=k*pi/36
            d.line([xy(a,109 if k%6 else 101),xy(a,121)],fill=brass,width=2)
        for k in range(12):
            a=k*pi/6+bay*pi/12
            m=79 if k%3 else 103
            d.polygon([xy(a,26),xy(a-.19,47),xy(a,m)],fill=brass)
            d.polygon([xy(a,26),xy(a+.19,47),xy(a,m)],fill=(132,81,39))
        for direction in (1,-1):
            for line in (.18,.186,.19):
                cy=.5*h+line*h*direction
                d.line([(ox-w/12+22,cy),(ox+w/12-22,cy)],fill=brass,width=3 if line==.18 else 1)
            for k in range(10):
                ax=ox+(k-4.5)*26
                ay=h*(.5+direction*(.15+.016*sin(k*pi/3)))
                d.polygon([(ax-5,ay),(ax,ay-11),(ax+5,ay),(ax,ay+11)],fill=brass)
    return pigment(r,plate,.25)


@lru_cache(maxsize=7)
def painting(name):
    if name == "fresco":
        return celestial()
    if name not in {f"painting{i+1}" for i in range(6)}:
        raise ValueError("the gallery hangs six numbered canvases")
    return voyage(int(name[-1])-1)
