"""A trail guide in a quilted orange jacket, with three distances and one skeleton."""
from greenware import Asset, box, drop, ellipsoid, tube

PARAMS = {"sleeve": .062}


def build(p):
    a = Asset("ranger")
    a.material("shell", base_color="#e45c2b")
    a.material("canvas", base_color="#244451")
    a.material("wool", base_color="#ffc355")
    hips = a.bone("hips", at=(0, 0, .9), length=.08, role="hips")
    spine = a.bone("spine", on=hips, length=.21, role="spine")
    chest = a.bone("chest", on=spine, length=.23, role="chest")
    neck = a.bone("neck", on=chest, length=.085, role="neck")
    head = a.bone("head", on=neck, length=.225, role="head")
    a.part(ellipsoid(.17, .115, .113, at=(0, 0, .034)), on=hips, group="trousers", material="canvas")
    a.part(tube(.265, radius=(.144, .158), at=(0, 0, -.037)), on=spine, group="coat", material="shell")
    a.part(ellipsoid(.21, .135, .168, at=(0, 0, .104)), on=chest, group="coat", material="shell")
    a.part(tube(.105, radius=.073), on=neck, group="scarf", material="wool")
    a.part(ellipsoid(.094, .105, .121, at=(0, 0, .103)), on=head, group="face", material="skin")
    a.part(ellipsoid(.104, .115, .089, at=(0, 0, .181)), on=head, group="hat", material="wool")
    a.part(box(.15, .035, .049, at=(0, -.088, .108)), on=head, group="glasses", material="canvas")
    a.part(box(.255, .123, .34, at=(0, .142, .014)), on=chest, group="pack", material="canvas")
    for sign, side in [(1, "left"), (-1, "right")]:
        top = a.bone(side + "_thigh", on=hips, at=(sign * .083, 0, 0), toward=(sign * .064, -.045, -1),
                     length=.425, role=side + "_upper_leg")
        leg = a.bone(side + "_shin", on=top, length=.414, role=side + "_lower_leg")
        foot = a.bone(side + "_foot", on=leg, toward=(0, 1, .18), length=.174, role=side + "_foot")
        arm = a.bone(side + "_arm", on=chest, at=(sign * .173, 0, .176), toward=(sign * .52, .02, -1),
                     length=.285, role=side + "_upper_arm")
        fore = a.bone(side + "_forearm", on=arm, length=.254, role=side + "_lower_arm")
        hand = a.bone(side + "_hand", on=fore, length=.125, role=side + "_hand")
        a.part(tube(.425, radius=(.081, .056)), on=top, group="trousers", material="canvas")
        a.part(tube(.414, radius=(.056, .051)), on=leg, group="trousers", material="canvas")
        a.part(box(.104, .107, .245, at=(0, 0, .062)), on=foot, group="boots", material="canvas")
        a.part(tube(.285, radius=(.078, p.sleeve)), on=arm, group="coat", material="shell")
        a.part(tube(.254, radius=(p.sleeve, .044)), on=fore, group="coat", material="shell")
        a.part(ellipsoid(.049, .041, .084, at=(0, 0, .052)), on=hand, group="gloves", material="wool")
        a.part(box(.016, .18, .21, at=(sign * .127, .026, .081)), on=chest, group="straps", material="canvas")
    a.levels(3, straps=drop(from_level=1), glasses=drop(from_level=2))
    return a
