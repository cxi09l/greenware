"""M0-20: the figure bends alike in every engine.

The figure (tests/programs/figure.gw.py) has a hip, spine and head and a left leg and arm only, the limbs leaving
at slants. Each engine imports its own skeleton and skinned mesh; its receipt gives the bones and the skin's
vertices at rest and at every sample of the test clip, as the engine bends them, in its own frame. The matrix
matches each vertex to the bundle by its rest place and checks it within 0.5 mm of the bundle's own pose at each
sample, and each bone's head likewise (matrix/skin.py)."""
from __future__ import annotations

import json
from pathlib import Path
from textwrap import dedent

import pytest

from engines.common import through

pytestmark = pytest.mark.engine

FIGURE = "programs/figure.gw.py"
ENGINES = ("unreal", "unity", "godot", "three", "blender")


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ENGINES])
def test_the_figure_bends_alike_in(workspace, engine):
    report = through(engine, FIGURE, "M0-20")
    s = report["checks"]["skin"]
    assert s["skinned_by"] == "engine", s
    assert s["places_covered"] == s["places"] and s["vertices"] >= s["places"], s
    assert len(s["pose_worst_mm"]) == 19 and max(s["pose_worst_mm"].values()) <= 0.5, s
    assert s["bone_rest_worst_mm"] <= 0.1 and s["bone_pose_worst_mm"] <= 0.5, s
    if engine == "unreal":
        # Unreal's own import makes the skeletal mesh: its slots must hold Greenware's role materials (a slot
        # left empty draws the default checker, which the corners cannot show), built with full-precision UVs.
        receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
        assert receipt["skin"]["vertex_reader"] == "USkinnedMeshComponent::GetCPUSkinnedVertices"
        (mesh,) = receipt["objects"]
        assert {k: v.split(".")[0] for k, v in mesh["bound"].items()} == {
            "cloth": "/Game/Greenware/Roles/MI_cloth", "skin": "/Game/Greenware/Roles/MI_skin"}, mesh
        assert mesh["full_precision_uvs"] is True, mesh


@pytest.mark.unreal
def test_unreal_preserves_diagonal_half_turn_keys(workspace):
    """Dropping quaternion W perturbs this diagonal thigh's rest-like keys."""
    program = "programs/diagonal_bind_skin.gw.py"
    Path(program).write_text(dedent("""\
        from greenware import Asset, box, tube
        from greenware.geom.curves import bone_toward, bone_world_frame

        PARAMS = {}

        def build(p):
            asset = Asset("diagonal_bind_skin")
            hips_at = (0, 0, 0.9)
            thigh_at = (0.10, 0, 0)
            thigh_dir = (0.06, 0, -1)
            shin_dir = (0, 0, -1)
            hips = asset.bone("hips", at=hips_at)
            thigh = asset.bone("thigh", on=hips, at=thigh_at, toward=thigh_dir, length=0.42)
            hips_frame = bone_world_frame(None, at=hips_at)
            thigh_frame = bone_world_frame(hips_frame, at=thigh_at, toward=thigh_dir)
            shin_toward = bone_toward(thigh_frame, shin_dir)
            shin = asset.bone("shin", on=thigh, toward=shin_toward, length=0.4)
            shin_frame = bone_world_frame(thigh_frame, parent_length=0.42, toward=shin_toward)
            foot = asset.bone("foot", on=shin, toward=bone_toward(shin_frame, (0, -1, 0)), length=0.16)
            asset.part(box(0.25, 0.15, 0.15), group="hips", material="cloth", on=hips)
            asset.part(tube(0.42, radius=0.08), group="thigh", material="cloth", on=thigh)
            asset.part(tube(0.40, radius=0.05), group="shin", material="cloth", on=shin)
            asset.part(box(0.15, 0.07, 0.14, at=(0, 0, 0.05)), group="foot", material="boots", on=foot)
            return asset
        """), encoding="utf-8")
    report = through("unreal", program, "M1-41-FULL-UNREAL-POSE")
    s = report["checks"]["skin"]
    assert s["skinned_by"] == "engine"
    assert s["places_covered"] == s["places"]
    assert len(s["pose_worst_mm"]) == 9
