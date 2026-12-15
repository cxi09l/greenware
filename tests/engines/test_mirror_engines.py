"""M1-52: the mirrored pair, read back and bent in Blender and three.js.

Each engine imports the pair (tests/test_mirror_bones.py: a left leg and arm authored as lopsided meshes, the right
side made by geom.mirror_bones and geom.mirror_mesh) as its own skeleton and skinned mesh. The matrix checks every
vertex at every sample of the test clip within 0.5 mm of Greenware's own pose. Then, from the engine's numbers
alone: when the clip bends the left elbow, only the left side moves; when it bends the right elbow, the right side
goes to the mirror of where the left went."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from engines.common import through
from greenware.matrix.engines import FRAMES
from test_mirror_bones import BONES, MIRROR, PAIR, PAIR_SOURCE

pytestmark = pytest.mark.engine

ENGINES = ("blender", "three")


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ENGINES])
def test_the_mirrored_pair_bends_as_its_mirror_in(workspace, engine):
    Path(PAIR).write_text(PAIR_SOURCE, encoding="utf-8")
    report = through(engine, PAIR, "M1-52")
    s = report["checks"]["skin"]
    assert s["skinned_by"] == "engine", s
    assert s["places_covered"] == s["places"] and s["vertices"] >= s["places"], s
    assert len(s["pose_worst_mm"]) == 2 * len(BONES) + 1 and max(s["pose_worst_mm"].values()) <= 0.5, s
    assert s["bone_rest_worst_mm"] <= 0.1 and s["bone_pose_worst_mm"] <= 0.5, s

    skin = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))["skin"]
    frame = FRAMES[engine]
    rest = frame.to_program(np.asarray(skin["rest"]["position"], np.float64))
    poses = {round(float(p["at"]), 6): frame.to_program(np.asarray(p["position"], np.float64)) for p in skin["poses"]}
    d = np.abs((rest @ MIRROR)[:, None, :] - rest[None, :, :]).max(axis=2)
    partner = d.argmin(axis=1)
    assert d[np.arange(len(rest)), partner].max() < 1e-4, "the engine's pair is not symmetric at rest"
    worst = 0.0
    for k in (1.0, 3.0):  # the top and the bottom of the elbow's range
        at_l = poses[4.0 * BONES.index("lower_arm_L") + k]
        at_r = poses[4.0 * BONES.index("lower_arm_R") + k]
        moved = np.abs(at_l - rest).max(axis=1) > 5e-4
        assert moved.any() and (rest[moved, 0] > 0.05).all(), "only the left arm moves"
        assert np.abs(at_r - rest).max() > 0.005  # the bottom of the range is -5 degrees: about 13 mm at the hand
        worst = max(worst, float(np.abs(at_r[partner] - at_l @ MIRROR).max()))
    assert worst < 1e-3, f"the right elbow's bend is {worst * 1000:.3f} mm from the mirror of the left's"


@pytest.mark.blender
def test_a_picture_of_the_pair_with_its_left_elbow_bent(workspace):
    """Blender at the top of the left elbow's range: the picture shows the bend, and only left vertices moved, to
    where Greenware's own pose puts them."""
    import subprocess

    from engines.common import ROOT, keep
    from greenware.bundle.frame import from_gltf
    from greenware.bundle.pose import posed
    from greenware.bundle.read import read_bundle
    from greenware.matrix.engines import engine_path
    from helpers.three_ways import sdk

    Path(PAIR).write_text(PAIR_SOURCE, encoding="utf-8")
    built = sdk("build", program=PAIR)
    assert "error" not in built, built
    t = 4.0 * BONES.index("lower_arm_L") + 1
    out = workspace / "bent"
    cmd = [str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1", "--python",
           str(Path(__file__).with_name("blender_mirror_pose.py")), "--", str(ROOT / "importers/greenware-blender"),
           str(workspace / built["bundle"]), str(t), str(out)]
    proc = subprocess.run(cmd, capture_output=True, timeout=300)
    assert proc.returncode == 0, (proc.stdout[-4000:], proc.stderr[-2000:])
    got = json.loads((out / "posed.json").read_text(encoding="utf-8"))
    frame = FRAMES["blender"]
    rest = frame.to_program(np.asarray(got["rest"], np.float64))
    bent = frame.to_program(np.asarray(got["posed"], np.float64))
    moved = np.abs(bent - rest).max(axis=1) > 5e-4
    assert moved.sum() > 20 and (rest[moved, 0] > 0.05).all(), "only the left arm moves"
    assert np.abs(bent - rest).max() > 0.1  # the hand swings a quarter of a metre: visible in the picture
    b = read_bundle(workspace / built["bundle"])
    prims = b.levels[0][1]
    want_rest = np.concatenate([from_gltf(np.asarray(p.positions, np.float64)) for p in prims])
    want = np.concatenate([from_gltf(posed(p, b.skin, t)) for p in prims])
    d = np.abs(rest[:, None, :] - want_rest[None, :, :]).max(axis=2)
    match = d.argmin(axis=1)
    assert d[np.arange(len(rest)), match].max() < 1e-4
    assert np.abs(bent - want[match]).max() < 5e-4
    assert Path(out / "posed.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    keep("M1-52", {"pair.blender.left-elbow-bent.png": out / "posed.png"})
