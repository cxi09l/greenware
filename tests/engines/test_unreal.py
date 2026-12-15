"""M0-04: the box bundle imports into Unreal 5.9 headless (UnrealEditor-Cmd -ExecutePythonScript) and reads
back into a receipt, with every import option set by greenware-unreal."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from engines.common import box_through

pytestmark = [pytest.mark.engine, pytest.mark.unreal]


def test_box_into_unreal(workspace):
    report = box_through("unreal", "M0-04")
    receipt = json.loads(Path(report["receipt"]).read_text(encoding="utf-8"))
    assert receipt["nanite"] is False
    (level0,) = receipt["objects"]
    assert level0["full_precision_uvs"] is True and level0["lightmap_uvs"] is False
    assert level0["uv_channels"] == 2  # UV0 and the value set holding `part`


def test_curved_roof_and_subpixel_metal_trim_in_the_native_sky(workspace):
    import shutil

    from helpers.three_ways import sdk

    program = Path(__file__).resolve().parents[2] / "examples" / "aurora_pass" / "shelter.gw.py"
    shutil.copyfile(program, workspace / program.name)
    model = sdk("build", program=program.name, params={"palette": "sunrise"})
    assert "bundle" in model, model
    report = sdk("matrix", bundle=model["bundle"], engines=["unreal"])
    entry, = report["engines"]
    assert not entry["error"], entry["error"]
    assert report["ok"] and entry["ok"], entry["mismatches"]
    receipt = json.loads(Path(entry["receipt"]).read_bytes())
    assert set(receipt["sheet_views"]) == {"front", "right", "top"}
    assert receipt["sheet_light"]["samples"] == 4
    assert receipt["sheet_light"]["reflection_samples"] > 0
