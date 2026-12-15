"""M1-51's second fixture: skier.gw.py with an attachment point at the left hand, where a ski pole goes. Its socket
node comes before the swap slots' nodes in the GLB, so an importer must find it by name, not by place.

The rest is skier.gw.py's: a body and two interchangeable jackets on one skeleton, in two swap slots.

The body is M0-20's figure (hips, spine and head, a left leg and a left arm, the limbs leaving at slants), each group
of one material. Both jackets use the same material, `jacket`, so merging by material alone would fuse them: each is
a swap slot instead, its own skinned mesh on the body's skeleton. jacket_a is short, with short sleeves, from two
groups; jacket_b is a long coat with long sleeves, one group of three parts."""
from greenware import Asset, box, tube

PARAMS = {"height": 1.0}


def build(p):
    s = p.height
    a = Asset("skier_poles")
    a.material("jacket", base_color=(0.80, 0.22, 0.08), roughness=0.8)
    hips = a.bone("hips", at=(0, 0, 0.50 * s), role="hips")
    spine = a.bone("spine", on=hips, length=0.30 * s, role="spine")
    head = a.bone("head", on=spine, length=0.12 * s, role="head")
    thigh = a.bone("thigh_l", on=hips, at=(0.06 * s, 0, -0.03 * s), toward=(0.12, -0.08, -1), length=0.24 * s,
                   role="left_upper_leg")
    shin = a.bone("shin_l", on=thigh, length=0.22 * s, role="left_lower_leg")
    foot = a.bone("foot_l", on=shin, toward=(0, 1, 0.35), length=0.08 * s, role="left_foot")
    arm = a.bone("upper_arm_l", on=spine, at=(0.10 * s, 0, 0.26 * s), toward=(1, -0.2, -0.4), length=0.18 * s,
                 role="left_upper_arm")
    fore = a.bone("lower_arm_l", on=arm, length=0.16 * s, role="left_lower_arm")
    hand = a.bone("hand_l", on=fore, length=0.06 * s, role="left_hand")

    a.part(box(0.20 * s, 0.12 * s, 0.10 * s), group="pelvis", material="cloth", on=hips)
    a.part(tube(0.30 * s, radius=(0.09 * s, 0.08 * s)), group="torso", material="cloth", on=spine)
    a.part(box(0.10 * s, 0.11 * s, 0.12 * s, at=(0, 0, 0.06 * s)), group="head", material="skin", on=head)
    a.part(tube(0.24 * s, radius=(0.05 * s, 0.04 * s)), group="leg", material="cloth", on=thigh)
    a.part(tube(0.22 * s, radius=(0.04 * s, 0.03 * s)), group="leg", material="cloth", on=shin)
    a.part(box(0.05 * s, 0.04 * s, 0.10 * s, at=(0, 0, 0.04 * s)), group="foot", material="skin", on=foot)
    a.part(tube(0.18 * s, radius=(0.035 * s, 0.03 * s)), group="arm", material="cloth", on=arm)
    a.part(tube(0.16 * s, radius=(0.03 * s, 0.025 * s)), group="forearm", material="skin", on=fore)
    palm = a.part(box(0.06 * s, 0.02 * s, 0.07 * s, at=(0, 0, 0.035 * s)), group="hand", material="skin", on=hand)
    a.attach("pole", on=palm, at=(0, -0.02 * s, 0.04 * s))

    # jacket_a: short, with short sleeves; two groups in one slot.
    a.part(tube(0.24 * s, radius=(0.105 * s, 0.095 * s), at=(0, 0, 0.04 * s)), group="jacket_a_body",
           material="jacket", on=spine)
    a.part(tube(0.10 * s, radius=(0.05 * s, 0.045 * s)), group="jacket_a_sleeve", material="jacket", on=arm)
    a.slot("jacket_a", groups=["jacket_a_body", "jacket_a_sleeve"])

    # jacket_b: a long coat over the pelvis, with sleeves to the wrist; one group of three parts.
    a.part(box(0.25 * s, 0.17 * s, 0.40 * s, at=(0, 0, 0.12 * s)), group="jacket_b", material="jacket", on=spine)
    a.part(tube(0.18 * s, radius=(0.048 * s, 0.042 * s)), group="jacket_b", material="jacket", on=arm)
    a.part(tube(0.15 * s, radius=(0.04 * s, 0.035 * s)), group="jacket_b", material="jacket", on=fore)
    a.slot("jacket_b", groups=["jacket_b"])
    return a
