"""A rigged field naturalist in a jacket, cap and boots. Dimensions are in metres."""
from greenware import Asset, box, tube

PARAMS = {}


def build(p):
    a = Asset("character")
    hips = a.bone("hips", at=(0, 0, 0.92), role="hips")
    spine = a.bone("spine", on=hips, length=0.53, role="spine")
    head = a.bone("head", on=spine, length=0.24, role="head")
    a.part(box(0.32, 0.21, 0.18), group="pelvis", material="cloth", on=hips)
    a.part(box(0.37, 0.23, 0.45, at=(0, 0, 0.22)), group="jacket", material="cloth", on=spine)
    a.part(box(0.35, 0.24, 0.04), group="belt", material="leather", on=spine)
    a.part(tube(0.14, radius=(0.072, 0.059), at=(0, 0, -0.11)), group="neck", material="skin", on=head)
    a.part(box(0.25, 0.20, 0.067, at=(0, 0, 0.445)), group="collar", material="cloth", on=spine)
    a.part(box(0.185, 0.18, 0.22, at=(0, 0, 0.12)), group="face", material="skin", on=head)
    a.part(box(0.20, 0.20, 0.08, at=(0, 0, 0.22)), group="cap", material="cloth", on=head)
    a.part(box(0.19, 0.12, 0.018, at=(0, -0.10, 0.195)), group="visor", material="cloth", on=head)
    for sign, suffix, side in [(1, "_l", "left_"), (-1, "_r", "right_")]:
        a.part(box(0.105, 0.022, 0.10, at=(sign * 0.096, -0.116, 0.28)),
               group="pocket" + suffix, material="cloth", on=spine)
        a.part(box(0.115, 0.028, 0.026, at=(sign * 0.096, -0.125, 0.32)),
               group="flap" + suffix, material="cloth", on=spine)
        arm = a.bone("arm" + suffix, on=spine, at=(sign * 0.17, 0, 0.41),
                     toward=(sign * 0.68, -0.05, -0.74), length=0.30, role=side + "upper_arm")
        fore = a.bone("forearm" + suffix, on=arm, toward=(0, 0.10, 1), length=0.24, role=side + "lower_arm")
        hand = a.bone("hand" + suffix, on=fore, length=0.14, role=side + "hand")
        a.part(tube(0.30, radius=(0.080, 0.062)), group="sleeve" + suffix, material="cloth", on=arm)
        a.part(tube(0.24, radius=(0.058, 0.044)), group="cuff" + suffix, material="cloth", on=fore)
        palm = a.part(box(0.076, 0.058, 0.14, at=(0, 0, 0.07)), group="palm" + suffix,
                      material="skin", on=hand)
        a.attach("grip" + suffix, on=palm, at=(sign * 0.015, -0.024, 0.085))
        thigh = a.bone("thigh" + suffix, on=hips, at=(sign * 0.090, 0, 0),
                       toward=(sign * 0.065, -0.035, -1), length=0.44, role=side + "upper_leg")
        shin = a.bone("shin" + suffix, on=thigh, toward=(0, 0.065, 1), length=0.40, role=side + "lower_leg")
        foot = a.bone("foot" + suffix, on=shin, toward=(0, 1, 0.14), length=0.17, role=side + "foot")
        a.part(tube(0.44, radius=(0.092, 0.068)), group="trousers" + suffix, material="cloth", on=thigh)
        a.part(tube(0.40, radius=(0.067, 0.050)), group="calf" + suffix, material="cloth", on=shin)
        a.part(box(0.12, 0.092, 0.24, at=(0, 0, 0.06)), group="boot" + suffix, material="leather", on=foot)
    a.collision(["jacket"], shape="hull")
    a.collision(["pelvis", "face"], shape="box")
    a.collision(["calf_l", "calf_r", "cuff_l", "cuff_r"], shape="capsule")
    return a
