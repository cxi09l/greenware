"""Exact masks, native pixels and failure evidence for thin projections."""
import hashlib

import numpy as np
from PIL import Image

from greenware.matrix.sampling import panel
from greenware.matrix.sheet import compare_view


def test_panel_shows_the_exact_compared_patch_and_outline(tmp_path):
    ids = np.zeros((32, 32), dtype=int)
    ids[4:22, 5:21] = 1
    a, b = (np.zeros((32, 32, 4), dtype=np.uint8) for _ in range(2))
    a[ids == 1] = [255, 60, 10, 255]
    b[ids == 1] = [10, 60, 255, 255]
    b[5, 7, :] = 0
    b[2, 10] = [15, 15, 15, 255]
    view = compare_view(b, a, ids, {1: "base"})
    path = tmp_path/"crop.png"
    info = panel(path, a, b, ids, {1: "base"}, frozenset(), view, "base")
    assert info["difference"] == 2 and info["common"] == 287
    assert info["sample_pixels"] == view["parts"]["base"]["sample_pixels"]
    assert info["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    x, y, w, h = info["crop_xywh"]
    with Image.open(path) as picture:
        data = np.array(picture)
    assert data.shape == (2*h, 2*w, 4)
    assert np.array_equal(data[:h,:w], a[y:y+h, x:x+w])
    assert np.array_equal(data[:h,w:], b[y:y+h, x:x+w])
    assert np.count_nonzero(data[h:,w:,0]) == info["sample_pixels"]
    assert data[h+5-y,7-x,:3].tolist() == [255, 0, 170]
    assert data[h+2-y,10-x,:3].tolist() == [0, 220, 255]


def test_empty_intersection_still_reports_a_single_missing_pixel(tmp_path):
    a, b = (np.zeros((8, 8, 4), dtype=np.uint8) for _ in range(2))
    a[0, 0, 3] = 255
    ids = np.zeros((8, 8), dtype=int)
    result = panel(tmp_path/"single.png", a, b, ids, {}, frozenset(), {}, None)
    assert (result["sheet"], result["engine"], result["difference"]) == (1, 0, 1)
    assert result["crop_xywh"][:2] == [0, 0]
    assert result["sample_pixels"] == 0


def test_locked_optional_panel_preserves_measured_output_and_retires_stale_panels(tmp_path):
    from greenware.matrix.run import report_workspace

    path = tmp_path / "three"
    path.mkdir()
    blocked = path/"sampling-right.png"
    blocked.mkdir()
    detail = {"message": "original failure", "original_panels": {"right": {"file": blocked.name}}}
    checks = {"sampling_recheck": detail}
    stale = path/"sampling-front-detail.png"
    stale.write_bytes(b"prior")
    with report_workspace(path, panels={"checks": checks}) as work:
        (work/"picture.png").write_bytes(b"original pixels")
        (work/"receipt.json").write_text("{}")
        (work/"sampling").mkdir()
        (work/"sampling"/blocked.name).write_bytes(b"new")
    assert (path/"picture.png").read_bytes() == b"original pixels"
    assert (path/"receipt.json").read_text() == "{}"
    assert checks["unretired_sampling_files"] == [blocked.name]
    assert "unavailable" in detail["original_panels"]["right"]
    assert detail["message"] == "original failure"
    assert not stale.exists()
    other = tmp_path/"blender"
    other.mkdir()
    unrelated = other/blocked.name
    unrelated.write_bytes(b"other")
    with report_workspace(other):
        pass
    assert unrelated.read_bytes() == b"other"
