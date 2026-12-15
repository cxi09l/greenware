"""Preparing a local Studio import is a separate operation from running an engine."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pytest

from helpers.three_ways import sdk, three_ways


def read_plan(result):
    script = Path(result["script"]).read_text(encoding="utf-8")
    match = re.search(r"local payload = \[(=*)\[(.*?)\]\1\]\n", script, re.DOTALL)
    assert match
    return json.loads(match[2])


def test_frame_through_sdk_cli_mcp(workspace):
    build = sdk("build", program="programs/frame.gw.py")
    result = three_ways("roblox", bundle=build["bundle"])
    plan = read_plan(result)
    assert result["mesh_parts"] == 4 and result["triangles"] == 48
    assert result["bundle_generation"] == build["bundle_generation"] == plan["bundle_generation"]
    glb = workspace / build["bundle"] / "frame.glb"
    assert plan["glb_sha256"] == hashlib.sha256(glb.read_bytes()).hexdigest()
    assert plan["metres_per_stud"] == 0.28
    parts = {p["material"]: p for p in plan["primitives"]}
    nose = np.asarray(parts["roof"]["positions_m"])
    assert nose.min(axis=0) == pytest.approx([-0.03, 0.02, 0.15])
    assert nose.max(axis=0) == pytest.approx([0.03, 0.08, 0.27])
    assert len(parts["roof"]["indices"]) == 36
    assert len(parts["roof"]["normals"]) == len(parts["roof"]["uv0"]) == len(nose)
    assert parts["roof"]["color"][0] == pytest.approx(1.055 * 0.45 ** (1 / 2.4) - 0.055)


def test_revisions_leave_independently_runnable_scripts(workspace):
    build = sdk("build", program="programs/box.gw.py")
    first = sdk("roblox", bundle=build["bundle"])
    sdk("build", program="programs/box.gw.py", params={"width": 0.7})
    revised = sdk("roblox", bundle=build["bundle"])
    assert first["script"] != revised["script"]
    assert read_plan(first)["size_studs"] == pytest.approx([0.4 / 0.28, 0.2 / 0.28, 0.3 / 0.28])
    assert read_plan(revised)["size_studs"][0] == pytest.approx(2.5)


def test_refuses_missing_level_and_damaged_bundle_three_ways(workspace):
    build = sdk("build", program="programs/box.gw.py")
    bundle = Path(build["bundle"])
    assert three_ways("roblox", bundle=str(bundle), level=-1)["error"]["code"] == "BAD_ARGUMENT"
    assert three_ways("roblox", bundle=str(bundle), level=1)["error"]["code"] == "BAD_ARGUMENT"
    with (bundle / "box.glb").open("ab") as file:
        file.write(b"changed")
    assert three_ways("roblox", bundle=str(bundle))["error"]["code"] == "BAD_BUNDLE"
    assert not (bundle / "roblox").exists()


def test_articulated_mesh_prepares_at_rest_and_reports_omissions(workspace):
    from greenware.bundle.read import read_bundle

    build = sdk("build", program="programs/bracket.gw.py")
    result = sdk("roblox", bundle=build["bundle"])
    plan = read_plan(result)
    assert any("attachment" in item for item in result["skipped"])
    assert any("joint" in item for item in result["skipped"])
    assert result["skipped"] == plan["skipped"]
    points = np.concatenate([p["positions_m"] for p in plan["primitives"]])
    expected = np.concatenate([p for _, p, _ in read_bundle(build["bundle"]).at_rest()])
    np.testing.assert_allclose(points, expected)


def test_overlarge_mesh_fails_before_writing(workspace):
    build = sdk("build", program="programs/box.gw.py", params={"width": 600})
    result = sdk("roblox", bundle=build["bundle"])
    assert result["error"]["code"] == "ROBLOX_MESH_LIMIT"
    assert not (Path(build["bundle"]) / "roblox").exists()


def test_explicit_far_level_uses_its_own_geometry_and_digest(workspace):
    from greenware.bundle.write import make_bundle, write_bundle
    from greenware.draw.merge import Level
    from greenware.ops.build import build_bundle

    source = Path("programs/frame.gw.py")
    record, levels, _ = build_bundle(str(source))
    far = Level(1, levels[0].primitives[:1])
    folder = workspace / "two-level" / "frame"
    write_bundle(make_bundle(record, [levels[0], far], source.read_text()), folder)
    result = sdk("roblox", bundle=str(folder), level=1)
    plan = read_plan(result)
    assert result["mesh_parts"] == 1 and result["triangles"] == 12
    assert plan["file"] == "frame.1.glb" and plan["level"] == 1
    assert plan["glb_sha256"] == hashlib.sha256((folder / plan["file"]).read_bytes()).hexdigest()
    assert "automatic far-level switching" in result["skipped"]


def test_edited_script_survives_retry(workspace):
    bundle = sdk("build", program="programs/box.gw.py")["bundle"]
    script = Path(sdk("roblox", bundle=bundle)["script"])
    script.write_text("-- personal changes", encoding="utf-8")
    assert sdk("roblox", bundle=bundle)["error"]["code"] == "BUNDLE_FILE_CONFLICT"
    assert script.read_text(encoding="utf-8") == "-- personal changes"


def test_run_requires_the_configured_editor_three_ways(workspace, monkeypatch):
    monkeypatch.setenv("GREENWARE_ROBLOX", str(workspace / "missing-editor.exe"))
    bundle = sdk("build", program="programs/box.gw.py")["bundle"]
    assert three_ways("roblox", bundle=bundle, run=True)["error"]["code"] == "ENGINE_NOT_FOUND"
    assert not list((Path(bundle) / "roblox").glob("*.receipt.json"))


def test_output_distinguishes_studio_script_echo_and_actual_print(tmp_path):
    from greenware import GreenwareError
    from greenware.ops.roblox_studio import RECEIPT_TAG, _read_receipt

    log = tmp_path / "output.log"
    echo = 'print("GREENWARE_ROBLOX_RECEIPT " .. json:JSONEncode(receipt))\n'
    emitted = RECEIPT_TAG + '{"schema":"greenware-roblox-receipt-1"}\n'
    log.write_text(echo + emitted, encoding="utf-8-sig")
    assert _read_receipt(log) == {"schema": "greenware-roblox-receipt-1"}
    for ambiguous in (echo, echo + emitted * 2, RECEIPT_TAG + "invalid"):
        log.write_text(ambiguous, encoding="utf-8")
        with pytest.raises(GreenwareError, match="ENGINE_FAILED"):
            _read_receipt(log)


@pytest.fixture
def frame_run(workspace, monkeypatch):
    from greenware.ops import roblox_studio, roblox_studio_path

    bundle = sdk("build", program="programs/frame.gw.py")["bundle"]
    monkeypatch.setattr(roblox_studio_path, "studio_path", lambda: Path("fake-editor"))
    plan = read_plan(sdk("roblox", bundle=bundle))
    evidence = Path(__file__).resolve().parents[1] / "tests/fixtures/roblox_frame/frame.studio.json"
    receipt = json.loads(evidence.read_bytes())
    # A fresh build on a different Python can carry a different recipe identity.
    receipt.update(bundle_generation=plan["bundle_generation"], glb_sha256=plan["glb_sha256"])
    monkeypatch.setattr(roblox_studio, "run_studio", lambda studio, script: receipt)
    return bundle, receipt


def test_native_run_rejects_receipt_from_another_generation(frame_run):
    bundle, receipt = frame_run
    passed = sdk("roblox", bundle=bundle, run=True)
    assert json.loads(Path(passed["native_receipt"]).read_text(encoding="utf-8")) == receipt
    receipt["bundle_generation"] = "older"
    assert sdk("roblox", bundle=bundle, run=True)["error"]["code"] == "ENGINE_FAILED"
    assert list((Path(bundle) / "roblox").glob("*.receipt.json")) == [Path(passed["native_receipt"])]


def test_native_run_rejects_mirrored_mesh_part_three_ways(frame_run, capsys):
    from greenware.ops.cli import main
    from helpers.three_ways import mcp

    bundle, receipt = frame_run
    nose = next(part for part in receipt["parts"] if part["material"] == "roof")
    # Reverse the off-centre nose. Counts, extents and aggregate bounds in the receipt stay the same.
    nose["min_studs"][2], nose["max_studs"][2] = -nose["max_studs"][2], -nose["min_studs"][2]
    expected = sdk("roblox", bundle=bundle, run=True)
    assert expected["error"]["code"] == "ENGINE_FAILED"
    assert "roof" in expected["error"]["message"] and "min_studs" in expected["error"]["message"]
    assert main(["roblox", "--bundle", bundle, "--run", "--json"]) == 2
    assert json.loads(capsys.readouterr().out) == expected
    assert mcp("roblox", bundle=bundle, run=True) == expected
    assert not list((Path(bundle) / "roblox").glob("*.receipt.json"))


@pytest.mark.parametrize(("field", "invalid"), [
    ("min_studs", None), ("max_studs", [0, 0, 0]), ("size_studs", [False, 1, 1]),
    ("max_position_error_m", -0.001), ("max_position_error_m", 0.00011),
    ("max_normal_error", 0.0011), ("max_normal_error", float("nan")),
    ("max_uv0_error", 0.00011), ("max_uv0_error", float("inf")), ("max_uv0_error", False),
    ("max_uv0_error", None),
])
def test_native_run_rejects_missing_or_invalid_geometry_metrics(frame_run, field, invalid):
    bundle, receipt = frame_run
    record = receipt["parts"][0] if "error" in field else receipt
    if invalid is None:
        del record[field]
    else:
        record[field] = invalid
    failed = sdk("roblox", bundle=bundle, run=True)
    assert failed["error"]["code"] == "ENGINE_FAILED"
    assert field in failed["error"]["message"]
    assert not list((Path(bundle) / "roblox").glob("*.receipt.json"))
