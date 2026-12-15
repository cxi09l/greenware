"""M0-06: the box bundle loads into three.js through greenware-three in the installed Chrome, headless,
and box.glb alone loads in a plain GLTFLoader viewer at the same size."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from engines.common import box_through, keep

pytestmark = [pytest.mark.engine, pytest.mark.three]


def test_box_into_three(workspace):
    report = box_through("three", "M0-06")
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    assert receipt["engine_version"] == "three.js r187"
    assert receipt["objects"][0]["uv_sets"] == ["uv:Float32Arrayx2", "uv1:Float32Arrayx2"]
    plain = receipt["plain"]
    assert plain["triangles"] == 12 and plain["file"] == "box.glb"
    keep("M0-06", {"box.three.plain.png": Path(report["receipt"]).parent / "plain.png"})
