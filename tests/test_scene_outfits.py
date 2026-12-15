"""Checks across an author's saved bundle, its scene and its next revision."""
from __future__ import annotations

from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
import shutil

import numpy as np
import pytest

from greenware import Asset, box, mesh
from greenware.bundle.diff import moved
from greenware.bundle.read import read_bundle
from greenware.ops.build import record_warnings
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

FIXTURES = Path(__file__).parent / "fixtures"


def test_materials_already_drawn_separately_do_not_cost_another_draw(workspace):
    program = "programs/skier.gw.py"
    shutil.copyfile(FIXTURES / "slots/skier.gw.py", program)
    normal = sdk("build", program=program, out="normal")
    grouped = sdk("build", program=program, merge="group")
    base, more = normal["levels"][0], grouped["levels"][0]
    assert (base["draw_calls"], more["draw_calls"]) == (4, 11)
    assert more["draw_calls_added"] == more["draw_calls"] - base["draw_calls"]
    bundle = read_bundle(normal["bundle"])
    prims = bundle.levels[0][1]
    coat, = (p for p in prims if p.swap_slot == "jacket_b")
    after = [replace(p, positions=p.positions + [0.01, 0, 0]) if p is coat else p for p in reversed(prims)]
    row, = moved([prims], [after], bundle.sidecar["values"])
    assert (row["value"], row["node"], row["material"]) == ("position", "jacket_b", "jacket")


def test_a_shared_image_names_only_the_groups_affected_and_bounds_the_list():
    a = Asset("painted")
    a.material("paint", base_map=np.zeros((4, 4, 3), np.uint8))
    a.part(box(1, 1, 1), group="body", material="paint")
    a.part(mesh([(0, 0, 0), (1, 0, 0), (1, 0, 1)], [(0, 1, 2)], uv0=[(0, 0), (1, 0), (1, 1)]),
           group="authored", material="paint")
    for i in range(500):
        a.part(box(.1, .1, .1), group=f"tile_{i:03d}_" + "n" * 54, material="paint")
    a.unwrap(["body"], texels_per_metre=64)
    warning, = record_warnings(PartsRecord.model_validate(a.to_record(source="x", params={})))
    assert "authored" not in warning and "488 more" in warning and len(warning) < 1050


@pytest.mark.skipif(find_spec("igl") is None, reason="fit needs the optional skin extra")
def test_a_scene_reports_the_bad_fit_once_and_identifies_the_variant(workspace):
    shutil.copyfile(FIXTURES / "field_guide.gw.py", "programs/field_guide.gw.py")
    program = Path("programs/hikers.scene.gw.py")
    program.write_text("""from greenware import Scene

def build(p):
    s = Scene("hikers")
    guide = s.asset('field_guide.gw.py')
    for n in range(3):
        s.place(guide, at=(n*2, 0, 0), params={"transfer": n == 0})
    return s
""", encoding="utf-8")
    result = three_ways("build", program=program.as_posix())
    assert "error" not in result, result
    assert [a["placed"] for a in result["assets"]] == [1, 2]
    faults = [w for w in result["warnings"] if "of the test clip" in w]
    assert faults and len(set(faults)) == len(faults)
    assert all("assets/field_guide.2" in w for w in faults)
    assert all(any(coat in w for w in faults) for coat in ["jacket", "trousers"]), faults
