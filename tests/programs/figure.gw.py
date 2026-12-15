"""M0-20's figure: hips, spine, head; a left leg (thigh, shin, foot) and a left arm (upper arm, forearm, hand);
tubes on the limbs and spine, boxes for the pelvis, head, foot and hand. Left side only, so an engine that
mirrors shows it; the limbs leave at slants, so no bend axis is the asset's own."""
from greenware import Asset, box, tube

PARAMS = {"height": 1.0}


def build(p):
    s = p.height
    a = Asset("figure")
    hips = a.bone("hips", at=(0, 0, 0.50 * s), role="hips")  # the root, a point
    spine = a.bone("spine", on=hips, length=0.30 * s, role="spine")
    head = a.bone("head", on=spine, length=0.12 * s, role="head")  # at the spine's tail
    thigh = a.bone("thigh_l", on=hips, at=(0.06 * s, 0, -0.03 * s), toward=(0.12, -0.08, -1), length=0.24 * s,
                   role="left_upper_leg")
    shin = a.bone("shin_l", on=thigh, length=0.22 * s, role="left_lower_leg")  # straight on: the knee
    foot = a.bone("foot_l", on=shin, toward=(0, 1, 0.35), length=0.08 * s, role="left_foot")  # +Y: the front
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
    a.part(tube(0.16 * s, radius=(0.03 * s, 0.025 * s)), group="arm", material="skin", on=fore)
    a.part(box(0.06 * s, 0.02 * s, 0.07 * s, at=(0, 0, 0.035 * s)), group="hand", material="skin", on=hand)
    return a
