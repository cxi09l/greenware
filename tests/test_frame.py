"""M0-08: the frame lands right in every engine: metres, Z up, front along -Y.

The unit tests prove the checks catch what they must (a mirror, a turn, reversed winding); the engine
test runs the lopsided asset through all five targets, three ways.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.corners import FACING, bundle_corners, compare_corners
from greenware.matrix.engines import FRAMES
from helpers.three_ways import sdk

FRAME = "programs/frame.gw.py"


def _receipt_from_bundle(engine: str, bundle) -> dict:
    """What a perfect engine would report: the bundle's corners in the engine's frame and winding."""
    c = bundle_corners(bundle)
    frame = FRAMES[engine]
    pos = frame.scale * (c.position @ frame.axes.T)
    nrm = c.normal @ frame.axes.T
    if np.sign(np.linalg.det(frame.axes)) * 1 != FACING[engine]:
        # this engine's front faces wind the other way: reorder each triangle as its importer does
        pos = pos.reshape(-1, 3, 3)[:, [0, 2, 1]].reshape(-1, 3)
        nrm = nrm.reshape(-1, 3, 3)[:, [0, 2, 1]].reshape(-1, 3)
        uv = {str(s): a.reshape(-1, 3, 2)[:, [0, 2, 1]].reshape(-1, 2).tolist() for s, a in c.uv.items()}
    else:
        uv = {str(s): a.tolist() for s, a in c.uv.items()}
    return {"corners": {"position": pos.tolist(), "normal": nrm.tolist(), "uv": uv, "material": c.material.tolist()}}


@pytest.fixture
def frame_bundle(workspace):
    r = sdk("build", program=FRAME)
    return read_bundle(workspace / r["bundle"])


def test_frame_asset_in_gltf_frame(frame_bundle):
    """The nose (front, program -Y) lies toward glTF +Z; the mast (program +Z) toward glTF +Y."""
    c = bundle_corners(frame_bundle)
    part = frame_bundle.sidecar["values"]["part"]
    ids = np.rint(c.uv[part["set"]][:, "xy".index(part["channel"])]).astype(int)
    nose, mark, mast = (c.position[ids == i] for i in (1, 2, 3))
    assert nose[:, 1].min() == pytest.approx(-0.27, abs=1e-6)  # front: toward -Y
    assert mark[:, 0].max() == pytest.approx(0.28, abs=1e-6)  # +X
    assert mast[:, 2].max() == pytest.approx(0.40, abs=1e-6)  # up
    glb_doc, prims = frame_bundle.levels[0]
    gl = np.concatenate([p.positions for p in prims])
    assert gl[:, 2].max() == pytest.approx(0.27, abs=1e-6)  # the nose, in glTF, toward +Z


@pytest.mark.parametrize("engine", ["unreal", "unity", "godot", "blender", "three"])
def test_a_true_engine_passes(frame_bundle, engine):
    mismatches, checks = compare_corners(engine, _receipt_from_bundle(engine, frame_bundle), frame_bundle)
    assert mismatches == [] and checks["facing"] == 1.0


@pytest.mark.parametrize("engine", ["unreal", "unity", "godot", "blender", "three"])
def test_a_mirror_fails(frame_bundle, engine):
    r = _receipt_from_bundle(engine, frame_bundle)
    r["corners"]["position"] = [[-x, y, z] for x, y, z in r["corners"]["position"]]
    mismatches, _ = compare_corners(engine, r, frame_bundle)
    assert any("match no bundle corner" in m for m in mismatches)
    assert any(m.startswith("part ") for m in mismatches)


@pytest.mark.parametrize("engine", ["unreal", "unity", "godot", "blender", "three"])
def test_reversed_winding_fails(frame_bundle, engine):
    r = _receipt_from_bundle(engine, frame_bundle)
    for key in ("position", "normal"):
        arr = np.asarray(r["corners"][key]).reshape(-1, 3, 3)[:, [0, 2, 1]].reshape(-1, 3)
        r["corners"][key] = arr.tolist()
    mismatches, checks = compare_corners(engine, r, frame_bundle)
    assert checks["facing"] == 0.0
    assert any(m.startswith("facing:") for m in mismatches)


def test_a_quarter_turn_fails(frame_bundle):
    r = _receipt_from_bundle("blender", frame_bundle)
    r["corners"]["position"] = [[-y, x, z] for x, y, z in r["corners"]["position"]]
    mismatches, _ = compare_corners("blender", r, frame_bundle)
    assert mismatches


@pytest.mark.engine
def test_frame_lands_right_in_all_five(workspace):
    from engines.common import keep

    built = sdk("build", program=FRAME)
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        assert e["checks"]["unmatched"] == 0 and e["checks"]["facing"] == 1.0, e
        assert e["checks"]["part_bounds_worst_mm"] <= 0.1, e
    # Check each fault and each allowed change on the engine's own receipt.
    import json

    from helpers.controls import CONTROLS, assert_controls

    b = read_bundle(workspace / built["bundle"])
    for e in result["engines"]:
        receipt = json.loads(Path(e["receipt"]).read_text(encoding="utf-8"))
        assert assert_controls(e["engine"], receipt, b) == len(CONTROLS)
    keep("M0-08", {"frame.matrix.json": result, "frame.matrix.png": Path(result["sheet"])})
    for e in result["engines"]:
        keep("M0-08", {f"frame.{e['engine']}.receipt.json": Path(e["receipt"])})
