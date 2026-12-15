"""Understated ceramic cladding and thermal plating. All maps tile at 112 metres."""
import numpy as np


def coat(dark=False, n=768):
    # The primary breaks are shallow staggered chamfers. Smaller patches carry
    # inspection plates, contact rows and the occasional recessed louvre.
    rng = np.random.default_rng(117 if dark else 421)
    y, x = np.mgrid[:n, :n].astype("f4") / n
    count = 8 if dark else 4
    v = count*y
    u = count*x + .32*np.sin(np.pi*v) + .045*np.sin(2*np.pi*v)
    row, col = np.floor(v).astype(int), np.floor(u).astype(int)
    v -= row
    u -= col
    row %= count
    col %= count
    rnd = rng.random((count, count, 4), dtype="f4")[row, col]
    shade = rnd[..., 0]-.5

    def edge(a, b, w, h, cut=0.):
        dx, dy = np.abs(u-a)-w, np.abs(v-b)-h
        return np.maximum(np.maximum(dx, dy), dx+dy+cut)

    def hair(d, width):
        return np.clip(1.35 - np.abs(d)/width, 0, 1)

    fine = count/n
    seam = hair(edge(.5,.5,.5,.5), fine*.92)
    door = edge(.27,.62,.166,.221,.035)
    access = (rnd[..., 1]>.37)*hair(door, fine*.86)
    hole = (rnd[..., 1]>.72)*(edge(.273,.617,.135,.170)<0)
    slot = hole*np.clip(.5+.65*np.sin(v*40*np.pi),0,1)
    trim = hair(v-.06, fine*.88) * ((u>.32)&(u<.64))
    pin = (np.minimum(u, 1-u)<.084) & (np.abs(np.minimum(u, 1-u)-.041)<.009)
    dots = pin & (np.minimum(v, 1-v)<.08) & (np.sin(v*58*np.pi)>.43)
    grain = rng.normal(0., 1., (n, n)).astype("f4")
    loss = seam*.39 + access*.16 + trim*.18 + slot*.33 + dots*.46
    color = np.array([53, 60, 69] if dark else [228, 230, 231], "f4")
    tint = 1. + shade*(.26 if dark else .068) - loss + .004*grain
    rgb = np.clip(color*tint[..., None], 0, 255).astype("u1")
    where = (rnd[..., 3]<.16) & (edge(.78,.94,.132,.014)<0)
    rgb[where] = (186, 138, 78) if dark else (169, 141, 93)
    mr = np.zeros_like(rgb)
    mr[..., 0] = np.clip(255-184*loss, 0, 255)
    mr[..., 1] = np.clip((95 if dark else 83) + 16*shade + 3*grain + 106*loss, 0, 255)
    mr[..., 2] = np.clip((208 if dark else 82) - 13*shade + 135*loss, 0, 255)
    height = (.008*grain + .012*shade - loss*.59)
    gx = np.roll(height, 1, 1)-np.roll(height, -1, 1)
    gy = np.roll(height, -1, 0)-np.roll(height, 1, 0)
    m = (127.0 / np.sqrt(1.+gx*gx+gy*gy))
    normal = np.rint(128+np.stack((gx*m,gy*m,m),axis=2)).clip(0,255).astype("u1")
    return dict(base_color="#ffffff", base_map=rgb, mr_map=mr, normal_map=normal,
                metallic=1., roughness=1., occlusion_map=mr, occlusion_strength=.8)


def palette(detail=True):
    def metal(c, r, m, glow=None):
        p = dict(base_color=c, roughness=r, metallic=m)
        if glow:
            p.update(glow=c, glow_strength=glow)
        return p
    return dict(ivory=coat(False) if detail else metal("#E4E6E7",.32,.32),
                cobalt=coat(True) if detail else metal("#333B46",.36,.80),
                glass=metal("#102135",.15,.60),
                gold=metal("#D3A25F",.23,.93),
                steel=metal("#86929E",.28,.85),
                shade=metal("#191C24",.53,.55),
                cabin=metal("#FFC275",.25,.17,2.2),
                flux=metal("#41CEFF",.18,.29,3.25),
                core=metal("#B6EEFF",.16,.34,5.0))
