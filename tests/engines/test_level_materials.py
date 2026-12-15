"""A far level that loses a material, in all five engines (MATRIX-TRIANGLES, 30 November 2026).

Three materials; the middle one's group drops at level 1, so level 1 draws two, and Unreal's second section draws
the third slot. Unreal's receipt listed all three for level 1, from the mesh's slot list, and the comparison
named it. Each level's materials now come from the triangles the engine draws. Every engine's own receipt
also passes every negative control at both levels."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from greenware.bundle.read import read_bundle
from helpers.controls import CONTROLS, assert_controls
from helpers.three_ways import sdk

pytestmark = [pytest.mark.engine]

SLOTS = '''"""Three materials; the middle one's group drops at level 1."""
from greenware import Asset, box, drop


def build(p):
    a = Asset("slots")
    base = a.part(box(0.4, 0.3, 0.1, at=(0, 0, 0.05)), group="base", material="stone")
    a.part(box(0.1, 0.1, 0.1, at=(-0.1, 0, 0.15)), group="mid", material="bark", on=base)
    a.part(box(0.06, 0.06, 0.2, at=(0.12, 0.05, 0.2)), group="top", material="metal", on=base)
    a.levels(count=2, mid=drop(from_level=1))
    return a
'''


def test_a_far_level_that_loses_a_material_lists_only_what_it_draws(workspace):
    (workspace / "programs" / "slots.gw.py").write_text(SLOTS, encoding="utf-8")
    built = sdk("build", program="programs/slots.gw.py")
    assert [lv["triangles"] for lv in built["levels"]] == [36, 24]
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    assert sorted(e["engine"] for e in result["engines"]) == ["blender", "godot", "three", "unity", "unreal"]
    b = read_bundle(workspace / built["bundle"])
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        receipt = json.loads(Path(e["receipt"]).read_text(encoding="utf-8"))
        assert [sorted(lv["materials"]) for lv in receipt["levels"]] == [["bark", "metal", "stone"], ["metal", "stone"]]
        assert assert_controls(e["engine"], receipt, b) == len(CONTROLS) * 2
