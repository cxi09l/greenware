"""MATRIX-TRIANGLES: the five-engine comparison checks every triangle.

Regression checks showed the comparison accepted a receipt with no UV0, with UV0 flattened, and with a face
replaced by its neighbour, in all five engines: each engine corner only had to match some bundle corner. It now
matches triangles one to one, by place, turning, normal, UV0 and material, at every level.

These fast tests run every control on a faultless receipt made from the bundle, in each engine's frame and
winding: the four-level potted reeds and the lopsided four-material frame. The engine tests run the same controls
on each engine's own fresh receipts (`test_frame.py`, `test_levels.py`)."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.corners import Corners, _one_to_one, compare_corners, compare_triangles
from helpers.controls import CONTROLS, assert_controls, perfect_receipt
from helpers.three_ways import sdk

ENGINES = ["unreal", "unity", "godot", "blender", "three"]


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("program", ["potted", "frame"])
def test_every_control_fails_and_every_legal_change_passes(workspace, program, engine):
    built = sdk("build", program=f"programs/{program}.gw.py")
    b = read_bundle(workspace / built["bundle"])
    caught = assert_controls(engine, perfect_receipt(engine, b, built), b, check=compare_corners)
    assert caught == len(CONTROLS) * len(built["levels"])


def test_a_receipt_must_name_each_triangles_material_and_report_every_level(workspace):
    built = sdk("build", program="programs/potted.gw.py")
    b = read_bundle(workspace / built["bundle"])
    receipt = perfect_receipt("blender", b, built)
    assert compare_corners("blender", receipt, b)[0] == []
    no_material = copy.deepcopy(receipt)
    del no_material["corners"]["material"]
    assert any(m.startswith("material: the receipt names no material") for m in
               compare_corners("blender", no_material, b)[0])
    no_middle = copy.deepcopy(receipt)
    del no_middle["levels"][2]["corners"]
    mismatches, summary = compare_corners("blender", no_middle, b)
    assert "level 2 corners: missing from the receipt" in mismatches
    assert sorted(summary["levels"]) == ["1", "3"] and summary["far"]["level"] == 3


def _one(position, uv=((0, 0), (1, 0), (0, 1)), material="wood") -> Corners:
    p = np.asarray(position, dtype=np.float64)
    n = np.tile(np.cross(p[1] - p[0], p[2] - p[0]) / np.linalg.norm(np.cross(p[1] - p[0], p[2] - p[0])), (3, 1))
    return Corners(p, n, {0: np.asarray(uv, dtype=np.float64)}, np.array([material], dtype=object))


def _join(*cs: Corners) -> Corners:
    return Corners(np.concatenate([c.position for c in cs]), np.concatenate([c.normal for c in cs]),
                   {0: np.concatenate([c.uv[0] for c in cs])}, np.concatenate([c.material for c in cs]))


A = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
B = [(1, 0, 0), (1, 1, 0), (0, 1, 0)]


def test_a_repeated_face_cannot_borrow_its_twins_match():
    bundle = _join(_one(A), _one(B))
    assert compare_triangles("blender", _join(_one(B), _one(A)), bundle)[0] == []
    mismatches, summary = compare_triangles("blender", _join(_one(A), _one(A)), bundle)
    assert summary["matched"] == 1
    assert any("1 extra in the engine, 1 missing from it" in m for m in mismatches), mismatches
    assert any("1 repeat a bundle face" in m for m in mismatches), mismatches
    # two faces genuinely in one place (both in the bundle) pass only when the engine also has both
    twice = _join(_one(A), _one(A))
    assert compare_triangles("blender", twice, twice)[0] == []
    assert any("1 missing from it" in m for m in compare_triangles("blender", _one(A), twice)[0])


def test_a_face_in_its_place_with_other_uv0_or_material_is_named():
    bundle = _one(A)
    uv = compare_triangles("blender", _one(A, uv=((0, 0), (1, 0), (0, 0.5))), bundle)[0]
    assert any(m.startswith("UV0: 1 triangles sit where a bundle triangle does") for m in uv), uv
    mat = compare_triangles("blender", _one(A, material="metal"), bundle)[0]
    assert any("'metal' where the bundle has 'wood'" in m for m in mat), mat


def test_pairing_finds_every_match_a_first_come_choice_would_miss():
    # engine 0 fits bundle 0 or 1, engine 1 fits only bundle 0: the full pairing moves engine 0 to bundle 1
    owner = _one_to_one([[0, 1], [0]], 2)
    assert sorted(owner.tolist()) == [0, 1] and owner[0] == 1 and owner[1] == 0
