"""Compare the actual render regions, decoded RGB samples and the device that drew each sheet."""
from io import BytesIO
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image, PngImagePlugin
import pytest

from scripts.compare_sheet_devices import compare_images, qualify, require_device

ROOT = Path(__file__).resolve().parents[1]
RECTS = [(0, 0, 10, 10), (10, 0, 20, 10)]


def patterned():
    grid = np.indices((10, 20)).sum(axis=0) % 2
    return np.repeat((grid.astype("uint8") + 50)[:, :, None], 3, axis=2)


def compare(a, b):
    return compare_images(Image.fromarray(a), Image.fromarray(b), RECTS)


def test_metrics_are_decoded_rgb_with_strict_per_tile_and_whole_sheet_limits():
    a = patterned()
    b = a.copy()
    b[0, 0] += 51
    measures, diff = compare(a, b)
    assert measures["passed"]
    assert measures["mean_percent"] == pytest.approx(0.10)
    assert measures["tiles_percent"] == pytest.approx([0.20, 0.0])
    assert diff.getpixel((0, 0)) == (255, 255, 255) and diff.getpixel((1, 0)) == (0, 0, 0)
    b = a.copy()
    b[:, :10] += 6
    assert not compare(a, b)[0]["passed"]  # Global mean > 1%, neither tile reaches 4%.
    big_a = np.tile(a, (1, 5, 1))
    big_b = big_a.copy()
    big_b[:, :10] += 11
    rects = [(10*i, 0, 10*i+10, 10) for i in range(10)]
    result, _ = compare_images(Image.fromarray(big_a), Image.fromarray(big_b), rects)
    assert result["mean_percent"] < 1 and result["tiles_percent"][0] > 4 and not result["passed"]


def test_values_at_either_limit_fail():
    base = np.tile(patterned(), (1, 5, 1))
    boxes = [(10*i, 0, 10*i+10, 10) for i in range(10)]
    for indices, whole, worst in ((range(0, 100, 10), 1.0, 1.0), (range(4), 0.4, 4.0)):
        a = base.copy()
        a[0, indices] = 0
        b = a.copy()
        b[0, indices] = 255
        metrics, _ = compare_images(Image.fromarray(a), Image.fromarray(b), boxes)
        assert metrics["mean_percent"] == pytest.approx(whole)
        assert max(metrics["tiles_percent"]) == pytest.approx(worst)
        assert not metrics["passed"]


def test_metadata_and_compression_do_not_change_the_verdict():
    image = Image.fromarray(patterned())
    blobs = []
    for level in (0, 9):
        stream = BytesIO()
        info = PngImagePlugin.PngInfo()
        info.add_text("encoder note", str(level))
        image.save(stream, format="PNG", compress_level=level, pnginfo=info)
        blobs.append(stream.getvalue())
    assert blobs[0] != blobs[1]
    result, diff = compare_images(*(Image.open(BytesIO(raw)) for raw in blobs), RECTS)
    assert result["passed"] and result["mean_percent"] == 0 and diff.getbbox() is None


def test_rejects_a_resized_image_a_blank_tile_and_an_outside_rectangle():
    valid = Image.fromarray(patterned())
    with pytest.raises(ValueError, match="dimensions"):
        compare_images(valid, valid.resize((19, 10)), RECTS)
    blank = valid.copy()
    blank.paste((20, 20, 20), RECTS[0])
    with pytest.raises(ValueError, match="blank"):
        compare_images(blank, blank, RECTS)
    with pytest.raises(ValueError, match="rectangle"):
        compare_images(valid, valid, [(15, 0, 21, 10)])


def test_device_label_requires_real_adapter_name_type_and_backend():
    nvidia = {"name":"NVIDIA GeForce GTX 1660 Ti with Max-Q Design", "type":"DiscreteGPU", "backend":"Vulkan"}
    require_device("gtx1660ti", nvidia)
    for label in ("vega10", "rtx3070", "warp"):
        with pytest.raises(ValueError, match="adapter"):
            require_device(label, nvidia)
    warp = {"name":"Microsoft Basic Render Driver", "type":"CPU", "backend":"D3D12"}
    require_device("warp", warp)
    with pytest.raises(ValueError, match="adapter"):
        require_device("warp", {**warp, "backend":"Vulkan"})


@pytest.mark.parametrize(("defect", "reason"), [
    ("source", "different source"),
    ("adapter", "unexpected adapter"),
    ("picture", "capture digest mismatch"),
    ("missing route", "missing interface evidence"),
])
def test_mixed_or_incomplete_capture_is_rejected(tmp_path, defect, reason):
    inputs = tmp_path / "devices"
    shutil.copytree(ROOT / "tests/fixtures/device_captures", inputs)
    folder = inputs / "gtx1660ti"
    receipt = folder / "capture.json"
    data = json.loads(receipt.read_bytes())
    if defect == "source":
        data["source"] = "0" * 64
    elif defect == "adapter":
        data["adapter"] = json.loads((inputs / "rtx3070/capture.json").read_bytes())["adapter"]
    elif defect == "picture":
        (folder / "sheet.png").write_bytes((folder / "wind.png").read_bytes())
    else:
        data["routes"].remove("mcp")
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=reason):
        qualify(inputs, tmp_path / "out")


def test_the_four_captured_devices_agree_on_each_sheet_and_each_tile(tmp_path):
    result = qualify(ROOT / "tests/fixtures/device_captures", tmp_path)
    assert result["passed"] and len(result["pairs"]) == 6
    for pair in result["pairs"].values():
        assert set(pair) == {"sheet.png", "values.png", "wind.png"}
        assert [len(pair[p]["tiles_percent"]) for p in ("sheet.png","values.png","wind.png")] == [10,6,4]
        for metrics in pair.values():
            assert metrics["mean_percent"] < 1 and max(metrics["tiles_percent"]) < 4
            assert (tmp_path / metrics["difference"]).is_file()


@pytest.mark.parametrize("levels", [2, 3, 6])
def test_every_rig_level_gets_its_own_rest_and_pose_comparison(levels):
    from greenware.view.sheets import sheet_layout
    from scripts.compare_sheet_devices import layout, TILE_KINDS

    base = [{"kind": kind} for kind in ["side"] * 6 + ["distance"] * (levels - 1) + ["scale"]]
    rest = [{"kind": "side", "pose": "rest", "level": k} for k in range(levels)]
    bent = [{"kind": "pose", "pose": "test", "level": k} for k in range(levels)]
    assert "pose" in TILE_KINDS["sheet.png"]
    expected = sheet_layout(len(base) + 2 * levels, levels, 2 * levels)
    assert layout("sheet.png", base + rest + bent) == expected
    with pytest.raises(ValueError, match="pose"):
        layout("sheet.png", base + rest + bent[:-1])
    with pytest.raises(ValueError, match="pose"):
        layout("sheet.png", base + rest + bent[::-1])


def test_clay_is_separate_and_cannot_satisfy_the_surface_checks(tmp_path):
    original = ROOT / "tests/fixtures/device_captures"
    with pytest.raises(ValueError, match="clay"):
        qualify(original, tmp_path / "requested", clay=True)
    inputs = tmp_path / "devices"
    shutil.copytree(original, inputs)
    receipt = inputs / "vega10/capture.json"
    record = json.loads(receipt.read_bytes())
    record["clay"] = True
    del record["pictures"]["values.png"]
    receipt.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="clay"):
        qualify(inputs, tmp_path / "rejected")


@pytest.mark.parametrize("change", ["added", "renamed"])
def test_a_tile_kind_unknown_to_all_captures_cannot_be_ignored(tmp_path, change):
    inputs = tmp_path / "devices"
    shutil.copytree(ROOT / "tests/fixtures/device_captures", inputs)
    for receipt in inputs.glob("*/capture.json"):
        record = json.loads(receipt.read_bytes())
        if change == "added":
            record["tiles"].append({"kind": "extra"})
        else:
            # Five named tiles still give the same grid dimensions as six.
            values = [t for t in record["tiles"] if t["kind"] == "value"]
            values[5]["kind"] = "future_value"
        receipt.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="unassigned tile"):
        qualify(inputs, tmp_path / "rejected")
    assert not (tmp_path / "rejected/comparison.json").exists()
