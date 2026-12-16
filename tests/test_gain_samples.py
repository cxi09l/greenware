"""A single antialiased sample must not decide a whole view's exposure."""
import numpy as np
import pytest

from greenware.matrix.sheet import compare_view, view_faults


def _image():
    ids = np.ones((128, 128), dtype=np.int32)
    ids[8:24, 8:24] = 2
    ids[8:24, 96:112] = 3
    groups = {1: "body", 2: "left", 3: "right"}
    sheet = np.full((128, 128, 4), (108, 108, 108, 255), dtype=np.uint8)
    engine = sheet.copy()
    sheet[ids != 1, :3] = 50
    engine[ids != 1, :3] = 80
    return engine, sheet, ids, groups


@pytest.mark.parametrize("bright", [False, True])
def test_whole_view_verdict_survives_one_partial_pixel(bright):
    engine, sheet, ids, groups = _image()
    if bright:
        engine[ids == 1, :3] = 173
    for alpha in (255, 250, 249, 255):
        sheet[64, 64, 3] = alpha
        report = compare_view(engine, sheet, ids, groups, engine="three")
        body = report["parts"]["body"]
        faults = view_faults("top", "three", report)
        assert any("draws the whole view" in fault for fault in faults) == bright
        assert report["light_gain"] == (0.624 if bright else 0.995)
        assert body["sample_pixels"] == 15236
        assert body["solid"] == (alpha >= 250)
        assert body["gain_pixels"] == 15236 - int(alpha < 250)
        assert body["raw_off"] == (65 if bright else 0)
        assert body["cover"] == 1
        assert report["parts"]["left"]["raw_off"] == 30


def test_gain_uses_only_the_opaque_samples_and_preserves_local_differences():
    engine, sheet, ids, groups = _image()
    # Only the bottom half is solid. A large RGB change above it is a local error.
    sheet[:64, :, 3] = np.where(ids[:64] == 1, 180, 255)
    engine[:64, :, :3][ids[:64] == 1] = 240
    result = compare_view(engine, sheet, ids, groups)
    body = result["parts"]["body"]
    assert body["gain_pixels"] == 63 * 126
    assert body["sample_pixels"] > body["gain_pixels"]
    assert body["raw_off"] > 60
    assert body["off"] > 60
    weight = body["gain_pixels"] * 108**2
    tabs = 2 * 14**2
    assert result["light_gain"] == round((weight + tabs * 50 * 80) / (weight + tabs * 80**2), 3)


@pytest.mark.parametrize("omit", [
    {"metal": frozenset({"left", "right"})},
    {"see_through": {"left": .85, "right": .85}},
    {"project_ids": frozenset({2, 3})},
])
def test_a_single_eligible_group_cannot_fit_away_its_own_error(omit):
    engine, sheet, ids, groups = _image()
    engine[ids == 1, :3] = 190
    report = compare_view(engine, sheet, ids, groups, **omit)
    assert report["light_gain"] is None
    assert report["parts"]["body"]["off"] == 82
    for name in ("left", "right"):
        assert report["parts"][name]["gain_pixels"] == 0


@pytest.mark.parametrize("count", [29, 30])
def test_only_shared_opaque_samples_count_towards_the_minimum(count):
    engine, sheet, ids, groups = _image()
    sheet[ids == 1, 3] = 180
    sheet[64, 32:33 + count, 3] = 255
    engine[64, 32, 3] = 0
    report = compare_view(engine, sheet, ids, groups)
    body = report["parts"]["body"]
    assert body["sample_pixels"] == 15235
    assert body["gain_pixels"] == (0 if count == 29 else 30)
    assert report["outline_pixels"] == 1
    assert (report["light_gain"] == 0.625) == (count == 29)


@pytest.mark.parametrize("gain, fails", [(0.70, False), (0.699, True), (0.624, True)])
def test_light_gain_lower_bound_allows_0_70_and_rejects_below(gain, fails):
    report = {"outline": 0.0, "outline_where": {}, "light_gain": gain, "parts": {}}
    faults = view_faults("front", "godot", report)
    assert any("draws the whole view" in fault for fault in faults) == fails
    if fails:
        assert any("allowed 0.62 to 1.43" in fault for fault in faults)
