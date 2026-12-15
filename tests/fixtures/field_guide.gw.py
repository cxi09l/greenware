"""A field guide with continuous sleeves and trouser legs over smoothly bending skin."""
import numpy as np

from greenware import Asset, box, mesh, tube

PARAMS = {"transfer": True, "clearance": 0.010}


def surface(length, radius, allowance, closed):
    n, rings = 12, 19
    points, faces = [], []
    start = 0 if closed else 0.006
    for i, z in enumerate(np.linspace(start, length - start, rings)):
        # A narrower joint and less fabric in its crease leave room to fold.
        joint = z / length - 0.52
        taper = 1.0 - 0.45 * np.exp(-(joint / 0.165)**2)
        ease = 1.0 - 0.5 * np.exp(-(joint / 0.08)**2)
        r = radius * taper * (1.0 - 0.25 * z / length) + allowance * ease
        for angle in np.arange(n) * (2 * np.pi / n):
            points.append((r * np.cos(angle), r * np.sin(angle), z))
        if i:
            for j in range(n):
                a, b = (i - 1) * n + j, (i - 1) * n + (j + 1) % n
                faces.extend([(a, b, a + n), (a + n, b, b + n)])
    if closed:
        last = (rings - 1) * n
        for j in range(1, n - 1):
            faces.extend([(0, j + 1, j), (last, last + j, last + j + 1)])
    return mesh(points, faces)


def build(p):
    a = Asset("field_guide")
    a.material("denim", base_color=(0.09, 0.17, 0.31), roughness=0.9)
    a.material("canvas", base_color=(0.94, 0.48, 0.11), roughness=0.9)
    hips = a.bone("hips", at=(0, 0, 0.96), role="hips")
    torso = a.bone("spine", on=hips, length=0.50, role="spine")
    head = a.bone("head", on=torso, length=0.24, role="head")
    a.part(box(0.31, 0.21, 0.14, at=(0, 0, -0.02)), group="waist", material="denim", on=hips)
    a.part(box(0.20, 0.19, 0.23, at=(0, 0, 0.14)), group="head", material="skin", on=head)
    a.part(tube(0.48, radius=(0.16, 0.19)), group="torso", material="canvas", on=torso)
    for side, sign in [("left", 1), ("right", -1)]:
        arm = a.bone("arm_" + side, on=torso, at=(sign * 0.21, 0, 0.42), toward=(sign, 0, -0.5),
                     length=0.31, role=side + "_upper_arm")
        fore = a.bone("fore_" + side, on=arm, length=0.27, role=side + "_lower_arm")
        hand = a.bone("hand_" + side, on=fore, length=0.1, role=side + "_hand")
        thigh = a.bone("thigh_" + side, on=hips, at=(sign * 0.098, 0, 0), toward=(0, 0, -1),
                       length=0.45, role=side + "_upper_leg")
        shin = a.bone("shin_" + side, on=thigh, length=0.43, role=side + "_lower_leg")
        foot = a.bone("foot_" + side, on=shin, toward=(0, 1, 0.2), length=0.16, role=side + "_foot")
        for bone, length, radius, body, wear, material in [
            (arm, 0.58, 0.058, "arms", "jacket", "canvas"),
            (thigh, 0.88, 0.075, "legs", "trousers", "denim"),
        ]:
            a.part(surface(length, radius, 0.0, True), group=body, material="skin", on=bone)
            a.part(surface(length, radius, p.clearance, False), group=wear, material=material, on=bone)
        a.part(box(0.075, 0.09, 0.13, at=(0, 0, 0.055)), group="hands", material="skin", on=hand)
        a.part(box(0.13, 0.26, 0.12, at=(0, 0.05, 0.43)), group="boot_" + side, material="boots", on=shin)
        a.skin("boot_" + side, rigid=foot)
    a.skin(["arms", "legs"], smooth=True)
    for body, coat in [("arms", "jacket"), ("legs", "trousers")]:
        a.slot(coat, groups=[coat])
        a.inside(body, coat, fit="worn")
        if p.transfer:
            a.skin(coat, over=body)
    return a
