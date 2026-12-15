"""Check the native engine's final surface direction as well as texture bindings."""
from pathlib import Path

import numpy as np
import pytest

import greenware
from greenware.bundle.read import read_bundle
from greenware.matrix.compare import compare_materials
from greenware.matrix.run import run_engine

PANEL = """
import numpy as np
from greenware import Asset, box


def build(p):
    a = Asset("panel")
    n = np.full((8, 8, 3), (128, 205, 230), dtype=np.uint8)
    packed = np.full((8, 8, 3), (158, 192, 15), dtype=np.uint8)
    a.material("weave", normal_map=n, normal_scale=.8, mr_map=packed, occlusion_map=packed,
               occlusion_strength=.65, base_color=(.38, .29, .27))
    a.part(box(.4, .06, .4), group="face", material="weave")
    return a
"""


@pytest.mark.engine
@pytest.mark.unreal
def test_unreal_detail_direction_and_material_bindings(workspace, monkeypatch):
    monkeypatch.setenv("GREENWARE_UNREAL_NORMAL_PROBE", "1")
    result = greenware.build(program="panel.gw.py", text=PANEL)
    panel = read_bundle(Path(result.bundle))
    receipt, _ = run_engine("unreal", panel.path, workspace / "engine")
    errors, _ = compare_materials(receipt, panel)
    assert not errors, (errors, receipt["materials"])
    material = receipt["materials"]["weave"]
    assert material["normal_map"] and material["occlusion_map"]
    assert material["normal_scale"] == pytest.approx(.8)
    assert material["occlusion_strength"] == pytest.approx(.65)

    # The front face in the GLB faces +Z. The engine maps it to its +Y.
    p = panel.levels[0][1][0]
    idx = np.flatnonzero(p.normals[:, 2] > .99)[0]
    n, t = p.normals[idx], p.tangents[idx]
    b = np.cross(n, t[:3]) * t[3]
    v = (np.array([128, 205, 230]) / 127.5 - 1.) * [.8, .8, 1.]
    direction = v @ np.stack([t[:3], b, n])
    expected = direction[[0, 2, 1]] / np.linalg.norm(direction)
    # Normal compression and the render target have finite precision.
    np.testing.assert_allclose(receipt["normal_probe"]["world"], expected, atol=.03)
