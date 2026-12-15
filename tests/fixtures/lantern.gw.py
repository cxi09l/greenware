"""A painted platform lantern, with a luminous diffuser and a dimmer running light."""
from greenware import Asset, box, cylinder, drop

PARAMS = {"brightness": 2.4}


def build(p):
    a = Asset("lantern")
    a.material("paint", base_color="#174950", roughness=.58, metallic=.08)
    a.material("amber", base_color="#261902", glow=(1., .34, .06), glow_strength=p.brightness)
    a.material("pilot", base_color="#051b25", glow=(.05, .5, .95), glow_strength=p.brightness / 2)
    a.part(cylinder(.14, .055, sides=24), group="base", material="paint")
    a.part(cylinder(.107, .235, sides=20), at=(0,0,.055), group="lamp", material="amber")
    for z in (.055,.29):
        a.part(cylinder(.123,.018,sides=20), at=(0,0,z), group="ring", material="paint")
    for x in (-.114, .114):
        a.part(box(.012,.025,.235), at=(x,0,.1725), group="brace", material="paint")
    a.part(cylinder(.085, .045, sides=16), at=(0,0,.308), group="top", material="paint")
    a.part(cylinder(.042,.01,sides=16), at=(0,0,.353), group="light", material="pilot")
    for x in (-.076, .076):
        a.part(cylinder(.006, .13, sides=10), at=(x,0,.329), group="bail", material="paint")
    a.part(box(.162,.021,.018), at=(0,0,.456), group="bail", material="paint")
    for i in (-1, 1):
        a.part(cylinder(.006,.01,sides=12), at=(i*.114,-.012,.065), turn=(90,0,0),
               group="fastener", material="paint")
    a.levels(count=2, fastener=drop(from_level=1))
    return a
