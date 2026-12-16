"""A larger comparison explains sampling sensitivity without erasing failures."""
import importlib
from types import SimpleNamespace

import numpy as np
import pytest

from greenware.matrix import sheet

matrix = importlib.import_module("greenware.ops.matrix")


@pytest.mark.parametrize("outcome", ["ok", "mismatch", "unavailable", "structural"])
def test_three_sampling_is_secondary(monkeypatch, tmp_path, outcome):
    pixels = np.zeros((16, 16, 4), dtype=np.uint8)
    pixels[4:12, :, 3] = 255
    view = sheet.compare_view(np.roll(pixels, 5, axis=0), pixels, np.zeros((16, 16), int), {0: "beam"})
    faults = sheet.view_faults("right", "three", view)
    assert faults
    if outcome == "structural":
        faults.append("missing material")
    original = matrix.EngineReport(engine="three", ok=False, checks={"pictures": {"views": {"right": view}}},
                                   mismatches=faults, picture="first.png", timing_s=1)
    bundle = SimpleNamespace(sidecar={})
    calls = []

    def retry(engine, b, work, out, roles, cache):
        assert engine == "three" and b is bundle and roles == {"wood": "oak"}
        assert work.parent == tmp_path and not cache and sheet._size(b) == 1024
        calls.append(work)
        if outcome == "unavailable":
            raise OSError("unavailable")
        return matrix.EngineReport(engine=engine, ok=outcome == "ok", timing_s=2,
                                   mismatches=[] if outcome == "ok" else ["still differs"]), None

    monkeypatch.setattr(matrix, "_checked_report", retry)
    matrix._sampling_recheck(original, bundle, tmp_path, {"wood": "oak"})
    assert sheet._size(bundle) == 256 and not original.ok
    assert original.picture == "first.png" and original.mismatches == faults
    if outcome == "structural":
        assert not calls and "sampling_recheck" not in original.checks
    else:
        assert len(calls) == 1 and not calls[0].exists()
        info = original.checks["sampling_recheck"]
        assert info["ok"] is (None if outcome == "unavailable" else outcome == "ok")
        assert "1024" in info["message"]


def test_hue_reports_only_the_intersection():
    ref = np.full((16, 16, 4), (255, 0, 0, 255), dtype=np.uint8)
    got = np.full_like(ref, (0, 0, 255, 255))
    got[:4, :, 3] = 0
    view = sheet.compare_view(got, ref, np.zeros((16, 16), int), {0: "base"})
    assert view["parts"]["base"]["sample_pixels"] == 11 * 14
    assert "154 shared pixels" in " ".join(sheet.view_faults("right", "three", view))
