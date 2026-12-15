"""M0-05: the box bundle imports into Unity 6000.3 in batch mode through glTFast, and reads back into a
receipt, with the UV sets kept as 32-bit floats."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from engines.common import box_through

pytestmark = [pytest.mark.engine, pytest.mark.unity]


def test_box_into_unity(workspace):
    report = box_through("unity", "M0-05")
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    assert receipt["engine_version"] == "6000.3.29f1"
    assert "glTFast 6.21.0" in receipt["importer"]
    assert receipt["color_space"] == "Linear"
    (level0,) = receipt["objects"]
    assert level0["uv_sets"] == ["UV0:Float32x2", "UV1:Float32x2"]


def test_diagonal_edges_and_nonemissive_colours_use_the_sheet_light(workspace):
    from PIL import Image

    from engines.common import through

    report = through("unity", "programs/bracket.gw.py", "M2-08/bracket")
    source = Path(report["receipt"])
    receipt = json.loads(source.read_text(encoding="utf-8"))
    with Image.open(source.parent / receipt["sheet_views"]["top"]) as top:
        # Two samples lose narrow diagonal details even when the target asks for four.
        assert {64, 127, 191, 255} <= set(top.getchannel("A").tobytes())
    assert "neutral" in receipt["sheet_light"]["tone"].lower()
    assert receipt["sheet_light"]["samples"] == 4
    assert "probe and reflections" in receipt["sheet_light"]["sky"]
