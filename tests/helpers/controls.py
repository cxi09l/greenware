"""The five-engine comparison's negative controls.

Each control spoils one level's corners in a receipt the way a broken importer could, and the comparison must
name it; each legal change is one an engine may make, and the comparison must accept it. The same controls run
on a perfect receipt made from the bundle (the fast tests) and on fresh native receipts (the engine tests).
"""
from __future__ import annotations

import copy

import numpy as np

from greenware.matrix.compare import compare
from greenware.matrix.corners import FACING, bundle_corners
from greenware.matrix.engines import FRAMES


def _fields(raw: dict) -> list[list]:
    """The lists that hold one entry a corner."""
    return [raw["position"], raw["normal"], *raw["uv"].values()]


def _missing_uv0(raw):
    del raw["uv"]["0"]


def _flat_uv0(raw):
    raw["uv"]["0"] = [[0.0, 0.0] for _ in raw["uv"]["0"]]


def _duplicate_adjacent_face(raw):
    for f in _fields(raw):
        f[3:6] = copy.deepcopy(f[0:3])
    raw["material"][1] = raw["material"][0]


def _omitted_face(raw):
    for f in _fields(raw):
        del f[3:6]
    del raw["material"][1]


def _flipped_face(raw):
    for f in _fields(raw):
        f[1], f[2] = f[2], f[1]


def _exchanged_materials(raw):
    names = raw["material"]
    j = next(j for j in range(1, len(names)) if names[j] != names[0])
    names[0], names[j] = names[j], names[0]


def _welded_seam(raw):
    """Two corners at one place with different UV0, made one: the seam between them lost."""
    pos = np.asarray(raw["position"], dtype=np.float64)
    uv = np.asarray(raw["uv"]["0"], dtype=np.float64)
    scale = max(float(np.abs(pos).max()), 1e-9)
    keys: dict[tuple, int] = {}
    for i, k in enumerate(map(tuple, np.rint(pos / (scale * 1e-6)).astype(np.int64))):
        j = keys.setdefault(k, i)
        if j != i and np.abs(uv[i] - uv[j]).max() > 1e-3:
            raw["uv"]["0"][i] = list(raw["uv"]["0"][j])
            return
    raise AssertionError("no UV seam in this level: two corners at one place with different UV0")


CONTROLS = {
    "missing_uv0": (_missing_uv0, "UV0: missing"),
    "flat_uv0": (_flat_uv0, "triangles:"),
    "duplicate_adjacent_face": (_duplicate_adjacent_face, "triangles:"),
    "omitted_face": (_omitted_face, "triangles:"),
    "flipped_face": (_flipped_face, "triangles:"),
    "exchanged_materials": (_exchanged_materials, "material:"),
    "welded_seam": (_welded_seam, "triangles:"),
}


def _rotated_corners(raw):  # each face starts one corner later, turning the same way
    for f in _fields(raw):
        f[:] = [x for t in range(0, len(f), 3) for x in (f[t + 1], f[t + 2], f[t])]


def _reversed_order(raw):  # the faces listed backwards
    for f in _fields(raw):
        f[:] = [x for t in range(len(f) - 3, -1, -3) for x in f[t:t + 3]]
    raw["material"].reverse()


LEGAL = {"rotated_corners": _rotated_corners, "reversed_order": _reversed_order}


def level_raw(receipt: dict, level: int) -> dict:
    if level == 0:
        return receipt["corners"]
    return next(lv for lv in receipt["levels"] if lv["level"] == level)["corners"]


def run_controls(engine: str, receipt: dict, bundle, check=compare) -> dict:
    """{(level, case): mismatches} for every control and legal change at every level, and the receipt untouched
    under ("all", "baseline"). `check` is the whole comparison, or only its corners part for a receipt that
    reports nothing else."""
    out = {("all", "baseline"): check(engine, receipt, bundle)[0]}
    for level in range(len(bundle.sidecar["levels"])):
        for name, change in [*((n, c) for n, (c, _) in CONTROLS.items()), *LEGAL.items()]:
            spoiled = copy.deepcopy(receipt)
            change(level_raw(spoiled, level))
            out[(level, name)] = check(engine, spoiled, bundle)[0]
    return out


def assert_controls(engine: str, receipt: dict, bundle, check=compare) -> int:
    """Every control at every level fails with its own mismatch, on that level; every legal change and the
    receipt itself pass. Returns how many controls failed as they should."""
    seen = run_controls(engine, receipt, bundle, check)
    assert seen[("all", "baseline")] == [], (engine, seen[("all", "baseline")])
    caught = 0
    for (level, name), mismatches in seen.items():
        if level == "all":
            continue
        if name in LEGAL:
            assert mismatches == [], (engine, level, name, mismatches)
            continue
        prefix = f"level {level} " if level else ""
        word = CONTROLS[name][1]
        assert any(m.startswith(prefix + word) for m in mismatches), (engine, level, name, mismatches)
        caught += 1
    return caught


def perfect_receipt(engine: str, bundle, built: dict) -> dict:
    """What a faultless engine would report for every level: the bundle's corners in the engine's frame and
    winding, with each triangle's material."""
    frame = FRAMES[engine]
    reverse = int(np.sign(np.linalg.det(frame.axes))) != FACING[engine]

    def corners(level: int) -> dict:
        c = bundle_corners(bundle, level)
        pos, nrm = frame.scale * (c.position @ frame.axes.T), c.normal @ frame.axes.T
        uv = dict(c.uv)
        if reverse:
            pos = pos.reshape(-1, 3, 3)[:, [0, 2, 1]].reshape(-1, 3)
            nrm = nrm.reshape(-1, 3, 3)[:, [0, 2, 1]].reshape(-1, 3)
            uv = {s: a.reshape(-1, 3, 2)[:, [0, 2, 1]].reshape(-1, 2) for s, a in uv.items()}
        return {"level": level, "position": pos.tolist(), "normal": nrm.tolist(),
                "uv": {str(s): a.tolist() for s, a in uv.items()}, "material": c.material.tolist()}

    levels = []
    for k, lv in enumerate(built["levels"]):
        entry = {"level": k, "triangles": lv["triangles"], "materials": sorted({p.material for p in bundle.levels[k][1]})}
        if k:
            entry["corners"] = corners(k)
        levels.append(entry)
    return {"asset": built["asset"], "levels": levels, "corners": corners(0), "picture": "picture.png"}
