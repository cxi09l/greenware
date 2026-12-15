"""Identify a garment by its named mesh even when it has the same shape as another."""
from itertools import groupby
from pathlib import Path

import numpy as np
import pytest

from greenware.bundle.read import read_bundle, parse_glb
from greenware.matrix.skin import _vertex_slots, compare_skin
from helpers.three_ways import sdk
from test_skin_compare import _receipt
from test_swap_slots_scene import ALONE, ALL_SLOTTED


def _parts(bundle):
    reference = [part.swap_slot for part in bundle.levels[0][1] for _ in part.positions]
    receipt = _receipt(bundle)
    order = np.random.default_rng(7).permutation(len(reference))
    receipt["skin"]["vertex_ranges"] = [{"slot": name, "count": len(list(rows))}
                                        for name, rows in groupby(reference[i] for i in order)]
    return receipt


def _make(source):
    Path("programs/dummy.gw.py").write_text(source, encoding="utf-8")
    built = sdk("build", program="programs/dummy.gw.py")
    assert "error" not in built, built
    return read_bundle(Path(built["bundle"]))


def test_wholly_slotted_asset_does_not_require_an_additional_body(workspace):
    bundle = _make(ALL_SLOTTED)
    receipt = _parts(bundle)
    bad, checks = compare_skin("three", receipt, bundle)
    assert not bad, bad
    assert set(checks["slots_pose_worst_mm"]) == {"upper", "lower"}
    for row in receipt["skin"]["vertex_ranges"]:
        row["slot"] = "upper" if row["slot"] == "lower" else "lower"
    bad, _ = compare_skin("three", receipt, bundle)
    assert any("matching engine trajectory" in issue for issue in bad), bad


TWINS = ALL_SLOTTED.replace('a.slot("upper", groups=["torso"])', '''a.part(box(0.2, 0.12, 0.1), group="second", material="cloth", on=hips)
    a.slot("body", groups=["second"])''').replace('"lower"', '"mesh"')


def test_swappable_twins_and_the_body_have_distinct_correspondences(workspace):
    bundle = _make(TWINS)
    receipt = _parts(bundle)
    bad, checks = compare_skin("three", receipt, bundle)
    assert not bad, bad
    assert set(checks["slots_pose_worst_mm"]) == {"body", "<body>", "mesh"}
    del receipt["skin"]["vertex_ranges"]
    assert any("vertex ranges" in issue for issue in compare_skin("three", receipt, bundle)[0])
    Path("programs/stand.scene.gw.py").write_text(ALONE, encoding="utf-8")
    answer = sdk("build", program="programs/stand.scene.gw.py")
    assert "error" not in answer, answer
    doc, _ = parse_glb((Path(answer["bundle"]) / "stand.scene.glb").read_bytes())
    roots = [doc["nodes"][i]["name"] for i in doc["scenes"][0]["nodes"]]
    assert len(roots) == len(set(roots)) and "dummy.0.slot.mesh" in roots, roots


@pytest.mark.parametrize("row", [None, {}, {"slot": [], "count": 2}, {"slot": "x", "count": False},
                                 {"slot": "x", "count": -1}, {"slot": "x", "count": 2 ** 60}])
def test_malformed_vertex_ranges_are_rejected_before_expansion(row):
    assert _vertex_slots([row], 2) is None
