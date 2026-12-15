"""M0-19: the matrix's compare of collision and gameplay data catches each way an engine could get them wrong.

A receipt is made by hand from the crate's sidecar, in each engine's own frame and units, as a correct importer
would report it: it must pass. Each spoil changes one thing an importer could get wrong, and must be named."""
from __future__ import annotations

import copy
from types import SimpleNamespace

import numpy as np
import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.compare import compare_collision, compare_gameplay
from greenware.matrix.engines import FRAMES
from helpers.three_ways import sdk

CRATE = "programs/crate.gw.py"
ENGINES = ["unreal", "unity", "godot", "blender", "three"]


def _bundle(workspace):
    return read_bundle(workspace / sdk("build", program=CRATE)["bundle"])


@pytest.mark.parametrize(("received", "expected"), [
    ({"size": [1, 1.616], "open": True}, "project.mail.size[1] is 1.616, expected 1.6159999999999999"),
    ({"size": [1], "open": True}, "project.mail.size has length 1, expected 2"),
    ({"open": True}, "project.mail.size is missing"),
    ({"size": [1, 1.6159999999999999], "open": 1}, "project.mail.open has type"),
    ({"size": [1., 1.6159999999999999], "open": True}, None),
])
def test_project_mismatch_points_to_the_exact_game_field(received, expected):
    original = {"mail": {"size": [1, 1.6159999999999999], "open": True}}
    bundle = SimpleNamespace(sidecar={"gameplay": {"project": original}})
    receipt = {"gameplay": {"project": {"mail": received}}, "skipped": ["project:mail"]}
    errors, _ = compare_gameplay("godot", receipt, bundle)
    if expected is None:
        assert not errors
    else:
        assert len(errors) == 1 and expected in errors[0]


def _to_engine(engine: str, points) -> list:
    """Program-frame points (metres, Z up) into the engine's frame and units: the inverse of Frame.to_program."""
    f = FRAMES[engine]
    return (f.scale * (np.asarray(points, dtype=np.float64) @ f.axes.T)).tolist()


def _box_corners(s: dict) -> list:
    out = []
    for x in (-1, 1):
        for y in (-1, 1):
            for z in (-1, 1):
                out.append(np.asarray(s["center"]) + sum(sign * size / 2 * np.asarray(axis) for sign, size, axis
                                                        in zip((x, y, z), s["size"], s["axes"])))
    return out


def _capsule_ends(s: dict, stretch: float = 0.0) -> list:
    c, a, h = np.asarray(s["center"]), np.asarray(s["axis"]), s["length"] / 2 + stretch
    return [c - h * a, c + h * a]


def _receipt(engine: str, side: dict) -> dict:
    """What a correct importer reports for the crate."""
    g = side["gameplay"]
    shapes = []
    for s in g["collision"]:
        e = {"group": s["group"], "shape": s["shape"]}
        if s["shape"] == "box":
            e["corners"] = _to_engine(engine, _box_corners(s))
        elif s["shape"] == "capsule":
            e["ends"] = _to_engine(engine, _capsule_ends(s))
            e["radius"] = s["radius"] * FRAMES[engine].scale
        else:
            e["points"] = _to_engine(engine, s["points"])
        pts = np.asarray(_box_corners(s) if s["shape"] == "box" else _capsule_ends(s) if s["shape"] == "capsule"
                         else s["points"], dtype=np.float64)
        grow = s["radius"] if s["shape"] == "capsule" else 0.0
        ends = np.asarray(_to_engine(engine, [pts.min(axis=0) - grow, pts.max(axis=0) + grow]))
        e["bounds"] = {"min": ends.min(axis=0).tolist(), "max": ends.max(axis=0).tolist()}  # as physics reports
        shapes.append(e)
    return {"collision": shapes,
            "gameplay": {"surface": dict(g["surface"]), "mass_kg": g["mass_kg"],
                         "project": copy.deepcopy(g["project"])},
            "skipped": ["project:studio"]}


def _shape(r: dict, group: str) -> dict:
    (s,) = [s for s in r["collision"] if s["group"] == group]
    return s


def _spoil(name: str, engine: str, r: dict, side: dict) -> str:
    """Spoil the receipt one way; returns what the mismatch must say."""
    want = {s["group"]: s for s in side["gameplay"]["collision"]}
    if name == "a capsule as long as its whole height":  # Godot's height and Unity's include both caps
        _shape(r, "handle")["ends"] = _to_engine(engine, _capsule_ends(want["handle"], want["handle"]["radius"]))
        return "handle's ends off by"
    if name == "a capsule along the wrong axis":
        s = want["handle"]
        across = np.cross(s["axis"], [0, 0, 1])
        across /= np.linalg.norm(across)
        c, h = np.asarray(s["center"]), s["length"] / 2
        _shape(r, "handle")["ends"] = _to_engine(engine, [c - h * across, c + h * across])
        return "handle's ends off by"
    if name == "a capsule's radius in the wrong units":
        _shape(r, "handle")["radius"] = want["handle"]["radius"]
        return "handle's radius off by" if FRAMES[engine].scale != 1 else ""
    if name == "a box turned the other way":
        s = dict(want["body"])
        s["axes"] = np.asarray(s["axes"]).T.tolist()  # the transpose of a turn turns back
        _shape(r, "body")["corners"] = _to_engine(engine, _box_corners(s))
        return "body's corners off by"
    if name == "a box 2 mm too wide":
        s = dict(want["body"])
        s["size"] = [s["size"][0] + 0.002, *s["size"][1:]]
        _shape(r, "body")["corners"] = _to_engine(engine, _box_corners(s))
        return "body's corners off by"
    if name == "physics bounds 2 mm too large":
        b = _shape(r, "body")["bounds"]
        b["max"] = [v + 0.002 * FRAMES[engine].scale for v in b["max"]]
        return "body's bounds in the engine off by"
    if name == "a capsule without bounds":
        del _shape(r, "handle")["bounds"]
        return "handle gives no bounds"
    if name == "a hull missing a corner":
        _shape(r, "lid")["points"] = _shape(r, "lid")["points"][1:]
        return "lid's points off by"
    if name == "a shape missing":
        r["collision"] = [s for s in r["collision"] if s["group"] != "lid"]
        return "lid missing from the engine"
    if name == "a shape the bundle does not have":
        r["collision"].append({**_shape(r, "lid"), "group": "extra"})
        return "['extra'] are not in the bundle"
    if name == "a box made a hull":
        _shape(r, "body")["shape"] = "hull"
        return "body is a hull, expected a box"
    if name == "no collision reported":
        del r["collision"]
        return "collision: missing from the receipt"
    if name == "a surface lost":
        del r["gameplay"]["surface"]["lid"]
        return "gameplay: surface"
    if name == "the mass off by a gram":
        r["gameplay"]["mass_kg"] += 0.001
        return "gameplay: mass_kg"
    if name == "no mass":
        del r["gameplay"]["mass_kg"]
        return "gameplay: mass_kg None"
    if name == "the project's data changed":
        r["gameplay"]["project"]["studio"]["breakable"] = False
        return "the project's own data differs"
    if name == "the project not reported as skipped":
        r["skipped"] = []
        return "['project:studio'] not reported"
    raise KeyError(name)


SPOILS = ["a capsule as long as its whole height", "a capsule along the wrong axis",
          "a capsule's radius in the wrong units", "a box turned the other way", "a box 2 mm too wide",
          "physics bounds 2 mm too large", "a capsule without bounds", "a hull missing a corner", "a shape missing",
          "a shape the bundle does not have", "a box made a hull",
          "no collision reported", "a surface lost", "the mass off by a gram", "no mass",
          "the project's data changed", "the project not reported as skipped"]


def _mismatches(engine: str, r: dict, b) -> list[str]:
    return compare_collision(engine, r, b)[0] + compare_gameplay(engine, r, b)[0]


@pytest.mark.parametrize("engine", ENGINES)
def test_a_correct_receipt_passes_in_every_engines_frame(workspace, engine):
    b = _bundle(workspace)
    r = _receipt(engine, b.sidecar)
    assert _mismatches(engine, r, b) == []
    checks = compare_collision(engine, r, b)[1]
    assert checks["shapes"] == 3 and checks["worst_mm"] < 1e-6, checks


@pytest.mark.parametrize("engine", ["unreal", "godot"])  # centimetres with a mirrored frame; metres, Y up
@pytest.mark.parametrize("spoil", SPOILS)
def test_each_spoil_is_named(workspace, engine, spoil):
    b = _bundle(workspace)
    r = _receipt(engine, b.sidecar)
    says = _spoil(spoil, engine, r, b.sidecar)
    found = _mismatches(engine, r, b)
    if not says:  # a spoil that is not one in this engine's units
        assert found == [], found
        return
    assert any(says in m for m in found), (spoil, found)


def test_an_asset_without_collision_must_report_none(workspace):
    b = read_bundle(workspace / sdk("build", program="programs/box.gw.py")["bundle"])
    assert compare_collision("godot", {"collision": []}, b)[0] == []
    assert compare_collision("godot", {}, b)[0] == []  # importers not yet taught collision say nothing
    shape = {"group": "body", "shape": "box", "corners": [[0, 0, 0]] * 8}
    (m,) = compare_collision("godot", {"collision": [shape]}, b)[0]
    assert "the engine reports 1 shapes, the bundle has none" in m
    assert compare_gameplay("godot", {"gameplay": {"mass_kg": 3.0}}, b)[0] == ["gameplay: mass_kg 3.0, the bundle "
                                                                               "has none"]
