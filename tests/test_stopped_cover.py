"""A wetland tree can reach its cover limit before its cones would have dropped."""
import json
from pathlib import Path

import numpy as np
import pytest

from greenware.draw.growing import curve
from greenware.ops.discover import discover
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways


PROGRAM = """from greenware import Asset, drop, show_from, stem, ribbon

PARAMS = {"required": False}

def build(p):
    a = Asset("marsh")
    a.part(stem(1.4, 0.01), group="shaft", material="bark")
    for i in range(6):
        a.part(ribbon(0.12, 0.07), at=(0, 0, 0.2*i), group="leaf", material="leaf")
    a.part(stem(.1, .02), at=(0, 0, 1.4), group="tip", material="bark")
    a.part(stem(.1, .01), at=(0, 0, 1.4), group="proxy", material="bark")
    a.levels(3, leaf="thin", tip=drop(2), proxy=show_from(2))
    a.targets(cover_by_band=0.01, **({"triangles": {1: 500}} if p.required else {}))
    return a
"""


def test_measure_still_reads_the_level_that_met_its_budget(workspace):
    program = Path("programs/marsh.gw.py")
    program.write_text(PROGRAM, encoding="utf-8")
    result = sdk("build", program=str(program))
    assert "error" not in result, result
    good = Path(result["bundle"])
    assert len(result["levels"]) == 1
    before = {file.name: file.read_bytes() for file in good.iterdir() if file.is_file()}
    raw = json.loads(before["marsh.parts.json"])
    why = raw["levels"]["calibrated"]["stopped"]
    assert "height band" in why
    gap = three_ways("measure", bundle=str(good), gap=["0", "1"])
    assert gap["gap"]["metres"] == pytest.approx(0, abs=1e-6)
    assert why in sdk("sheet", bundle=str(good))["notes"]
    # A received record cannot bypass the original reachability check by claiming a stop.
    raw["levels"]["rules"]["leaf"] = "keep"
    with pytest.raises(ValueError, match="without an omitted level|never reached"):
        PartsRecord.model_validate(raw)

    error = sdk("build", program=str(program), params={"required": True})["error"]
    assert error["code"] == "TARGET_FAILED" and "level absent" in error["message"]
    assert why in error["next"]
    failed = "out/marsh.failed"
    detail = three_ways("measure", bundle=failed, detail="full")
    cover, = [row for row in detail["targets"] if row["name"] == "cover_by_band"]
    assert not cover["judged"] and why in cover["message"]
    assert {file.name: file.read_bytes() for file in good.iterdir() if file.is_file()} == before


def test_the_growing_guide_points_bends_to_the_same_side_as_the_geometry():
    for kind in ("ribbon", "stem", "tube"):
        entry = discover(ids=["kind:" + kind]).text()
        assert "Positive bends toward local -Y, negative toward local +Y" in entry
    for degrees, sign in ((90, -1), (-90, 1)):
        tip, _ = curve(1.0, degrees, np.array([1.0]))
        assert tip[0] == pytest.approx([0, sign * 2/np.pi, 2/np.pi])
