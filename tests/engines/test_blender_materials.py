"""Blender keeps each asset's leaf as it asked for it, in one project, whatever came first.

The frame asks for a one-sided `leaf` and the plant for a two-sided one. Blender used to give the second asset the
first one's `leaf`, so the plant's leaves culled their backs when the frame came first. Each role now has one
material for each sidedness asked for (`leaf`, `leaf_TwoSided`), made once and reused, and a project's own `leaf`
stays bound. Every case runs in fresh Blender processes, saved and reopened where it says."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from greenware.matrix.engines import engine_path
from helpers.three_ways import sdk

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.blender]


def _blender(workspace: Path, name: str, *steps: str) -> dict:
    out = workspace / f"{name}.json"
    proc = subprocess.run([str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
                           "--python", str(ROOT / "tests" / "engines" / "blender_materials.py"), "--",
                           str(ROOT), str(out), *steps], capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0 and out.exists(), (name, proc.returncode, proc.stdout[-3000:], proc.stderr[-3000:])
    return json.loads(out.read_text(encoding="utf-8"))


def _leaf(report: dict, i: int) -> dict:
    """The one material the i-th imported asset's leaf polygons draw with."""
    (leaf,) = report["assets"][i]["roles"]["leaf"]
    return leaf


@pytest.fixture
def bundles(workspace):
    return {a: str(workspace / sdk("build", program=f"programs/{a}.gw.py")["bundle"]) for a in ("frame", "plant")}


@pytest.mark.parametrize("order", [("frame", "plant"), ("plant", "frame")])
def test_each_asset_keeps_its_leaf_in_either_order_saved_and_reopened(workspace, bundles, order):
    blend = workspace / f"{order[0]}-first.blend"
    first = _blender(workspace, "first", *(f"import:{bundles[a]}" for a in order), f"import:{bundles[order[0]]}",
                     f"save:{blend}")
    wants = {"frame": False, "plant": True}
    for i, asset in enumerate([*order, order[0]]):
        assert _leaf(first, i)["draws_both_faces"] is wants[asset], (order, i, asset, first["assets"][i])
    assert _leaf(first, 0)["material"] != _leaf(first, 1)["material"]
    assert _leaf(first, 2) == _leaf(first, 0)  # the same asset again: the same material, none new
    assert not [m for m in first["materials"] if "." in m], first["materials"]  # no leaf.001
    # a fresh process opens the saved project, finds the same bindings, and imports the plant once more
    again = _blender(workspace, "again", f"open:{blend}", f"import:{bundles['plant']}")
    for i, asset in enumerate([*order, order[0], "plant"]):
        assert _leaf(again, i)["draws_both_faces"] is wants[asset], (order, i, asset, again["assets"][i])
    assert _leaf(again, 3) == _leaf(again, order.index("plant"))
    made = [sorted(n for n, m in r["materials"].items() if m["role"]) for r in (first, again)]
    assert made[0] == made[1] and "leaf" in made[0] and "leaf_TwoSided" in made[0], made  # Blender's own unused
    # default materials are not saved, so only Greenware's are compared: the plant found its saved one


def test_a_projects_own_leaf_stays_bound_and_unchanged(workspace, bundles):
    blend = workspace / "project.blend"
    first = _blender(workspace, "project", "project-leaf", f"import:{bundles['frame']}", f"import:{bundles['plant']}",
                     f"save:{blend}")
    again = _blender(workspace, "reopened", f"open:{blend}")
    for report in (first, again):
        own = report["materials"]["leaf"]
        assert own["role"] is None and own["color"] == [0.9, 0.1, 0.1, 1.0] and not own["draws_both_faces"], own
        assert _leaf(report, 0)["material"] == "leaf"  # the frame's one-sided leaf: the project's
        plant = _leaf(report, 1)  # the plant asked for both faces, which the project's leaf does not draw
        assert plant["draws_both_faces"] and plant["material"] != "leaf", plant



PAIR = {
    # asset: (shape, role, draws both faces)
    "leafcard": ("ribbon(0.3, 0.08)", "leaf", True),
    "leafsolid": ("box(0.3, 0.2, 0.1)", "leaf_TwoSided", False),
    "upper": ("box(0.2, 0.2, 0.2)", "Leaf", False),
    "lower": ("box(0.2, 0.2, 0.2)", "leaf", False),
}


@pytest.fixture
def pair(workspace):
    out = {}
    for asset, (shape, role, _) in PAIR.items():
        (workspace / "programs" / f"{asset}.gw.py").write_text(
            f"from greenware import Asset, box, ribbon\n\n\ndef build(p):\n    a = Asset('{asset}')\n"
            f"    a.part({shape}, group='g', material='{role}')\n    return a\n", encoding="utf-8")
        out[asset] = str(workspace / sdk("build", program=f"programs/{asset}.gw.py")["bundle"])
    return out


def _bound(report: dict, i: int, asset: str) -> dict:
    """The one material the i-th imported asset's polygons draw with, checked against what it asked for."""
    _, role, both = PAIR[asset]
    assert list(report["assets"][i]["roles"]) == [role], report["assets"][i]
    seen = _leaf_of(report, i, role)
    assert seen["draws_both_faces"] is both, (asset, seen)
    return seen


def _leaf_of(report: dict, i: int, role: str) -> dict:
    (seen,) = report["assets"][i]["roles"][role]
    return seen


@pytest.mark.parametrize("order", [("leafcard", "leafsolid"), ("leafsolid", "leafcard")])
def test_a_two_sided_leaf_and_a_role_named_leaf_twosided_each_keep_their_own(workspace, pair, order):
    blend = workspace / f"{order[0]}-first.blend"
    first = _blender(workspace, "first", *(f"import:{pair[a]}" for a in (*order, *order)), f"save:{blend}")
    bound = [_bound(first, i, a) for i, a in enumerate((*order, *order))]
    assert bound[0]["material"] != bound[1]["material"], bound
    assert bound[2] == bound[0] and bound[3] == bound[1]  # imported again: the same materials, none new
    names = {a: b["material"] for a, b in zip(order, bound)}
    assert names == {"leafcard": "leaf_TwoSided", "leafsolid": "leaf_TwoSided_OneSided"}, names
    assert not [m for m in first["materials"] if "." in m], first["materials"]
    again = _blender(workspace, "again", f"open:{blend}", *(f"import:{pair[a]}" for a in order))
    for i, a in enumerate((*order, *order, *order)):
        assert _bound(again, i, a)["material"] == names[a], (i, a, again["assets"][i])
    made = {n: (m["role"], m["made_for"]) for n, m in again["materials"].items() if m["role"]}
    assert made == {"leaf_TwoSided": ("leaf", True), "leaf_TwoSided_OneSided": ("leaf_TwoSided", False)}, made


def test_a_projects_untagged_leaf_twosided_binds_the_two_sided_leaf(workspace, pair):
    blend = workspace / "project.blend"
    first = _blender(workspace, "project", "project:leaf_TwoSided:two", f"import:{pair['leafsolid']}",
                     f"import:{pair['leafcard']}", f"save:{blend}")
    again = _blender(workspace, "reopened", f"open:{blend}")
    for report in (first, again):
        own = report["materials"]["leaf_TwoSided"]
        assert own["role"] is None and own["color"] == [0.1, 0.2, 0.9, 1.0], own  # the project's, unchanged
        assert _bound(report, 0, "leafsolid")["material"] == "leaf_TwoSided_OneSided"
        assert _bound(report, 1, "leafcard")["material"] == "leaf_TwoSided"


def test_a_material_made_for_another_request_is_refused_not_shared(workspace, pair):
    """An importer before this change made `leaf_TwoSided` for the one-sided role `leaf_TwoSided`. A two-sided
    `leaf` asks for that name now: the import is refused, naming both, rather than drawing one-sided."""
    report = _blender(workspace, "refused", "tagged:leaf_TwoSided:leaf_TwoSided:one",
                      f"try-import:{pair['leafcard']}", f"import:{pair['leafsolid']}")
    (refusal,) = report["refused"]
    assert refusal["bundle"] == "leafcard" and refusal["new_collections"] == [], refusal
    assert "leaf_TwoSided" in refusal["message"] and "'leaf'" in refusal["message"], refusal["message"]
    assert _bound(report, 0, "leafsolid")["material"] == "leaf_TwoSided_OneSided"
    assert report["materials"]["leaf_TwoSided"]["role"] == "leaf_TwoSided"  # left as it was


def test_roles_that_differ_only_in_case_keep_their_own_in_blender(workspace, pair):
    """Blender's names keep case, so `Leaf` and `leaf` are two materials (Unreal's are not: see
    test_unreal_role_names.py)."""
    report = _blender(workspace, "case", f"import:{pair['upper']}", f"import:{pair['lower']}")
    assert _bound(report, 0, "upper")["material"] == "Leaf" and _bound(report, 1, "lower")["material"] == "leaf"
