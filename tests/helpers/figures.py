"""Boned figures in clothes, for inside(): a body of mesh tubes on a skeleton, and a tee, long sleeves, a vest or
trousers over it. The test clip turns every bone, so each figure is checked in its poses too."""
from __future__ import annotations

import numpy as np

from greenware import Asset, box, capsule, mesh, sphere, tube

ARM = ((0, 0.052), (0.28, 0.042), (0.53, 0.03))
LEG = ((0, 0.088), (0.42, 0.058), (0.84, 0.042))
TORSO = [(0, 0.16, 0.11), (0.2, 0.145, 0.1), (0.42, 0.17, 0.11), (0.52, 0.11, 0.07)]
TRUNK = [("hips", 0, 0.1), ("spine", 0.1, 0.3), ("chest", 0.3, 0.52)]


def tube_mesh(radius, length, n, m, capped=False):
    """A mesh tube up z whose radius is radius(angle, z)."""
    turn, up = np.meshgrid(np.linspace(0, 2 * np.pi, n, endpoint=False), np.linspace(0, length, m))
    r = radius(turn, up) * np.ones_like(turn)
    points = np.stack([r * np.cos(turn), r * np.sin(turn), up], -1).reshape(-1, 3)
    j, i = np.meshgrid(np.arange(m - 1), np.arange(n), indexing="ij")
    a, b, c, d = j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i
    faces = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)])
    if capped:
        points = np.concatenate([points, [[0, 0, 0], [0, 0, length]]])
        k = np.arange(n)
        faces = np.concatenate([faces, np.stack([np.full(n, m * n), (k + 1) % n, k], -1),
                                np.stack([np.full(n, m * n + 1), (m - 1) * n + k, (m - 1) * n + (k + 1) % n], -1)])
    return mesh(points, faces)


def skeleton(a: Asset, arms: str = "A") -> dict:
    b = {"hips": a.bone("hips", at=(0, 0, 0.95), toward=(0, 0, 1), length=0.1, role="hips")}
    b["spine"] = a.bone("spine", on=b["hips"], length=0.2, role="spine")
    b["chest"] = a.bone("chest", on=b["spine"], length=0.22, role="chest")
    b["neck"] = a.bone("neck", on=b["chest"], length=0.1, role="neck")
    b["head"] = a.bone("head", on=b["neck"], length=0.2, role="head")
    for s, side in ((1, "left"), (-1, "right")):
        way = {"A": (s * 0.7, 0, -0.71), "T": (s, 0, 0), "down": (s * 0.12, 0, -0.99)}[arms]
        b[f"ua_{side}"] = a.bone(f"ua_{side}", on=b["chest"], at=(s * 0.18, 0, 0.17), toward=way, length=0.28,
                                 role=f"{side}_upper_arm")
        b[f"la_{side}"] = a.bone(f"la_{side}", on=b[f"ua_{side}"], length=0.25, role=f"{side}_lower_arm")
        b[f"ha_{side}"] = a.bone(f"ha_{side}", on=b[f"la_{side}"], length=0.1, role=f"{side}_hand")
        b[f"ul_{side}"] = a.bone(f"ul_{side}", on=b["hips"], at=(s * 0.095, 0, -0.03), toward=(0, 0, -1), length=0.42,
                                 role=f"{side}_upper_leg")
        b[f"ll_{side}"] = a.bone(f"ll_{side}", on=b[f"ul_{side}"], length=0.42, role=f"{side}_lower_leg")
        b[f"ft_{side}"] = a.bone(f"ft_{side}", on=b[f"ll_{side}"], at=(0, 0, 0.42), toward=(0, -1, 0), length=0.16,
                                 role=f"{side}_foot")
    return b


def torso(grow, z0, z1, n=64, m=50, capped=False):
    zs = [t[0] for t in TORSO]

    def radius(turn, z):
        rx = np.interp(z + z0, zs, [t[1] for t in TORSO]) + grow
        ry = np.interp(z + z0, zs, [t[2] for t in TORSO]) + grow
        return 1 / np.sqrt((np.cos(turn) / rx) ** 2 + (np.sin(turn) / ry) ** 2)
    return tube_mesh(radius, z1 - z0, n, m, capped)


def trunk(a, b, grow, group, material, z0=0.0, z1=0.52, capped=False):
    for bone, lo, hi in TRUNK:
        lo2, hi2 = max(lo, z0), min(hi, z1)
        if hi2 > lo2:
            a.part(torso(grow, lo2, hi2, m=max(6, int(50 * (hi2 - lo2) / 0.5)), capped=capped), group=group,
                   material=material, on=b[bone], at=(0, 0, lo2 - lo))


def limbs(a, b, table, bones, grow, group, material, end, capped=False, make="mesh"):
    zs, rs = zip(*table)
    for side in ("left", "right"):
        for (z0, z1), bone in zip([(0, table[1][0]), (table[1][0], table[2][0])], bones):
            if z0 >= end:
                continue
            z1 = min(z1, end)
            if make == "tube":
                shape = tube(z1 - z0, (float(np.interp(z0, zs, rs)) + grow, float(np.interp(z1, zs, rs)) + grow))
            else:
                shape = tube_mesh(lambda turn, z, z0=z0: np.interp(z + z0, zs, rs) + grow, z1 - z0, 32,
                                  max(6, int(60 * (z1 - z0) / 0.5)), capped)
            a.part(shape, group=group, material=material, on=b[f"{bone}_{side}"])


def figure(dress: str, grow: float, arms: str = "A", make: str = "mesh") -> Asset:
    """A body in a tee, long sleeves, a vest or trousers grown by `grow` from it."""
    a = Asset("figure")
    b = skeleton(a, arms)
    trunk(a, b, 0, "torso", "skin", capped=True)
    a.part(capsule(0.05, 0.16), group="neck", material="skin", on=b["neck"], at=(0, 0, -0.03))
    a.part(sphere(0.1), group="head", material="skin", on=b["head"], at=(0, 0, 0.1))
    limbs(a, b, ARM, ("ua", "la"), 0, "arm", "skin", 0.53, capped=True)
    limbs(a, b, LEG, ("ul", "ll"), 0, "leg", "skin", 0.84, capped=True)
    for side in ("left", "right"):
        a.part(box(0.06, 0.03, 0.1, at=(0, 0, 0.05)), group="hand", material="skin", on=b[f"ha_{side}"])
        a.part(box(0.09, 0.07, 0.2, at=(0, 0, 0.06)), group="foot", material="skin", on=b[f"ft_{side}"])
    if dress == "trousers":
        trunk(a, b, grow, "trousers", "denim", 0, 0.1)
        limbs(a, b, LEG, ("ul", "ll"), grow, "trousers", "denim", 0.8, make=make)
        a.inside(["torso", "leg"], "trousers", fit="worn")
        return a
    trunk(a, b, grow, "shirt", "cloth")
    if dress != "vest":
        limbs(a, b, ARM, ("ua", "la"), grow, "shirt", "cloth", {"tee": 0.2, "long": 0.48}[dress], make=make)
    a.inside(["torso", "arm"], "shirt", fit="worn")
    return a
