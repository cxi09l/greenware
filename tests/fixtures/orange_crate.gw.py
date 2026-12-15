"""A slatted fruit crate. The base and side walls survive loss of the lid."""
from greenware import Asset, box

PARAMS = {"broken_first": False}


def build(p):
    a = Asset("orange_crate")
    a.material("pine", base_color="#c68d55")
    a.material("rim", base_color="#935a34")
    a.material("mark", base_color="#be482e")
    a.part(box(.64, .44, .03), group="base", material="rim", at=(0,0,.015))
    for x in [-.29, .29]:
        for y in [-.19, .19]:
            a.part(box(.04, .04, .31), group="posts", material="rim", at=(x,y,.185))
    for z in [.081, .185, .289]:
        for s in [-1,1]:
            a.part(box(.64, .01, .089), group="front", material="pine", at=(0,s*.215,z))
            a.part(box(.01, .42, .089), group="ends", material="pine", at=(s*.315,0,z))
    for i in range(-2, 3):
        a.part(box(.122, .44, .02), group="lid", material="pine", at=(.127*i,0,.35))
    a.part(box(.31, .055, .002), group="label", material="mark", at=(0,0,.361))
    for s in [-1,1]:
        a.part(box(.122, .44, .02), group="remnants", material="pine", at=(s*.254,0,.35))
        a.part(box(.12, .19, .02), group="remnants", material="pine", at=(s*.127,s*.125,.35))
    a.part(box(.116, .33, .02), group="fallen", material="rim", at=(0,-.018,.173), turn=(52,0,-13))
    a.collision(["base"], shape="box")
    for y, name in [(-.208, "front_wall"), (.208, "rear_wall")]:
        a.collider(box(.64, .024, .30), name=name, at=(0, y, .18))
    for x, name in [(-.308, "left_end"), (.308, "right_end")]:
        a.collider(box(.024, .392, .30), name=name, at=(x, 0, .18))
    states = {"intact": ["lid", "label"], "broken": ["remnants", "fallen"]}
    a.gameplay(mass_kg=3.2, surface={"base": "wood"},
               damage=dict(reversed(list(states.items()))) if p.broken_first else states)
    return a
