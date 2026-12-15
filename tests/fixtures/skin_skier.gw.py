"""M2-01's skier (asset skin_skier): a body that bends smoothly, wearing a hard boot.

A centre hip, spine and head; a left leg authored as one continuous skin from the hip to the ankle, a foot, and a
boot that covers the ankle; the right side made by geom.mirror_bones and geom.mirror_mesh. Each leg is weighted
smoothly (bounded biharmonic weights) and the body by the joint planes; each boot is rigid on its foot, though it
sits on the shin and spans the ankle, so it moves with the foot alone while the leg under it flexes.
PARAMS["skin"] = "joint-planes" leaves the asset to the joint-planes rule, the reference the tests compare with."""
import numpy as np

from greenware import Asset, box, geom, mesh, tube

PARAMS = {"skin": "smooth"}

SKELETON = [
    {"name": "hips", "on": None, "at": (0, 0, 0.92), "length": 0.10, "role": "hips"},
    {"name": "spine", "on": "hips", "length": 0.40, "role": "spine"},
    {"name": "head", "on": "spine", "length": 0.22, "role": "head"},
    {"name": "thigh_L", "on": "hips", "at": (0.09, 0, 0), "toward": (0.05, 0, -1), "length": 0.44,
     "role": "left_upper_leg"},
    {"name": "shin_L", "on": "thigh_L", "length": 0.42, "role": "left_lower_leg"},
    {"name": "foot_L", "on": "shin_L", "toward": (0, 1, 0.3), "length": 0.16, "role": "left_foot"},
]
RINGS, SIDES = 45, 16  # the leg's rings along it and corners around it: about 2 cm apart, so the knee can bend


def leg(length, top, bottom):
    """A closed tube along the bone's own +Z, from the hip to the ankle, a little thicker at the calf."""
    t = np.linspace(0.0, 1.0, RINGS)
    r = top + (bottom - top) * t + 0.012 * np.exp(-((t - 0.66) / 0.1) ** 2)
    turn = np.arange(SIDES) * (2.0 * np.pi / SIDES)
    pts = [(ri * np.cos(a), ri * np.sin(a), length * ti) for ti, ri in zip(t, r) for a in turn]
    pts += [(0.0, 0.0, 0.0), (0.0, 0.0, length)]
    idx = []
    for i in range(RINGS - 1):
        for j in range(SIDES):
            a, b = i * SIDES + j, i * SIDES + (j + 1) % SIDES
            idx += [(a, b, b + SIDES), (a, b + SIDES, a + SIDES)]  # wound outward
    low, high, top_ring = RINGS * SIDES, RINGS * SIDES + 1, (RINGS - 1) * SIDES
    for j in range(SIDES):
        idx += [(low, (j + 1) % SIDES, j), (high, top_ring + j, top_ring + (j + 1) % SIDES)]
    return np.asarray(pts), np.asarray(idx)


def build(p):
    a = Asset("skin_skier")
    bone = {}
    for s in SKELETON + geom.mirror_bones(SKELETON):
        bone[s["name"]] = a.bone(s["name"], on=bone.get(s["on"]), at=s.get("at"), toward=s.get("toward"),
                                 length=s.get("length", 0.0), role=s.get("role"))
    a.part(box(0.30, 0.18, 0.16, at=(0, 0, 0.03)), group="body", material="cloth", on=bone["hips"])
    a.part(tube(0.40, radius=(0.13, 0.15)), group="body", material="cloth", on=bone["spine"])
    a.part(box(0.16, 0.18, 0.22, at=(0, 0, 0.11)), group="head", material="skin", on=bone["head"])
    length = 0.44 + 0.42
    pos, idx = leg(length, 0.075, 0.042)
    for side in ("L", "R"):
        thigh, shin, foot = bone[f"thigh_{side}"], bone[f"shin_{side}"], bone[f"foot_{side}"]
        lp, li = (pos, idx) if side == "L" else geom.mirror_mesh(pos, idx, axis="x")  # in the bone's own frame
        a.part(mesh(lp, li), group="leg", material="cloth", on=thigh)
        a.part(box(0.07, 0.06, 0.16, at=(0, 0, 0.07)), group="foot", material="skin", on=foot)
        # The boot: a hard shell from the lower shin, over the ankle, to the toe; placed on the shin.
        a.part(box(0.11, 0.12, 0.16, at=(0, 0, 0.36)), group=f"boot_{side}", material="boots", on=shin)
        a.part(box(0.11, 0.28, 0.08, at=(0, 0.06, 0.47)), group=f"boot_{side}", material="boots", on=shin)  # +Y: front
        if p.skin != "joint-planes":
            a.skin(f"boot_{side}", rigid=foot)  # hard gear: one bone, weight 1
    if p.skin != "joint-planes":
        a.skin("leg", smooth=True)  # bounded biharmonic weights, from the hip to the ankle
    a.collision(["boot_L", "boot_R"], shape="box")  # each boot's box follows the bone its group is weighted to
    return a
