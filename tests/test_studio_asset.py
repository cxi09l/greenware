"""An editable local Studio asset must retain all levels and its exact revision."""
import base64
import hashlib
import json
import re
from pathlib import Path

import pytest

from greenware import GreenwareError
from greenware.ops.roblox_native import _read_output, _finished
from helpers.three_ways import every_route, sdk


def test_constant_glow_has_a_single_neon_tint_and_preserves_more_complex_paint():
    from types import SimpleNamespace

    import numpy as np

    from greenware.ops.roblox_asset import _neon

    plain = dict(emissiveFactor=[1, .5, .25], pbrMetallicRoughness={"baseColorFactor": [0, 0, 0, 1]})
    unpainted = SimpleNamespace(material="sign", colors=np.ones((3, 4)), base_image=None)
    part, notes = {}, []
    _neon(plain, unpainted, part, notes)
    assert part["neon"] and 0 < part["color"][2] < part["color"][1] < part["color"][0] <= 1
    assert "Neon" in notes[0]
    off, notes = {}, []
    _neon(dict(plain, extensions={"KHR_materials_emissive_strength": {"emissiveStrength": 0}}),
          unpainted, off, notes)
    assert not off and not notes
    translucent = {"opacity": .5}
    _neon(plain, unpainted, translucent, notes)
    assert translucent == {"opacity": .5} and "sign glow" in notes[0]
    for mesh, mat in [(SimpleNamespace(material="sign", colors=None, base_image=b"opaque"), plain),
                      (SimpleNamespace(material="sign", colors=np.full((3, 4), .5), base_image=None), plain),
                      (unpainted, dict(plain, alphaMode="BLEND"))]:
        part, notes = {"color": [.12, .31, .47]}, []
        _neon(mat, mesh, part, notes)
        assert part == {"color": [.12, .31, .47]} and "sign glow" in notes[0]


def test_editable_asset_carries_game_data_as_inert_lossless_json(workspace):
    from greenware.bundle.read import read_bundle
    from greenware.ops.roblox_asset import asset_plan, verify

    data = {"surface": {"body": "wood"}, "mass_kg": 27.5,
            "project": {"mail": {"label": "Pêche ]=] 🥝", "missing": None,
                                 "manifest": [{}, [], 9007199254740993]}}}
    built = sdk("build", program="programs/parcel.gw.py", text=f"""
from greenware import Asset, box
def build(p):
    a = Asset("parcel")
    a.part(box(1, 1, 1), group="body", material="wood", at=(0, 0, .5))
    a.gameplay(**{data!r})
    return a
""")
    assert "bundle" in built, built
    result = every_route("roblox", bundle=built["bundle"], editable=True)
    script = Path(result["script"]).read_text(encoding="utf8")
    payload = re.search(r"local payload = \[(=*)\[(.*?)\]\1\]\n", script, re.DOTALL)[2]
    plan = asset_plan(read_bundle(built["bundle"]))
    assert json.loads(payload) == plan
    assert json.loads(plan["gameplay_json"]) == data
    assert "project:mail" in plan["skipped"]
    assert not any("gameplay" in reason for reason in plan["skipped"])
    report = dict(schema="greenware-studio-receipt-1", asset=plan["asset"], placement="placed",
                  engine_version="test", bundle_generation=plan["generation"], skipped=plan["skipped"],
                  plan_sha256=hashlib.sha256(payload.encode()).hexdigest())
    for stale in ({}, {"gameplay_sha256": hashlib.sha256(b"{}").hexdigest()}):
        with pytest.raises(GreenwareError, match="gameplay"):
            verify(plan, report | stale)


def test_editable_base_colour_uses_top_left_pixels_once_and_keeps_opaque_packing():
    from io import BytesIO
    from PIL import Image
    from greenware.ops.roblox_asset import _base_map

    raw = BytesIO()
    image = Image.new("RGBA", (2, 1))
    image.putdata([(1, 2, 3, 255), (5, 6, 7, 0)])
    image.save(raw, "PNG")
    maps, omitted = {}, []
    expected = bytes([1, 2, 3, 255, 5, 6, 7, 255])
    tag = "2x1/" + hashlib.sha256(expected).hexdigest()
    for name in ("lettering", "sign"):
        assert _base_map(raw.getvalue(), {"name": name}, maps, omitted) == tag
    assert len(maps) == 1 and not omitted
    assert base64.b64decode(maps[tag]["rgba"], validate=True) == expected
    assert (maps[tag]["width"], maps[tag]["height"]) == (2, 1)
    alpha = []
    for mode in ("BLEND", "MASK"):
        assert _base_map(raw.getvalue(), {"name": "silk", "alphaMode": mode}, maps, alpha) is None
    assert len(alpha) == 2 and all("silk" in reason and "opaque" in reason for reason in alpha)
    raw = BytesIO()
    Image.new("RGB", (1, 2049)).save(raw, "PNG")
    assert _base_map(raw.getvalue(), {"name": "banner"}, maps, omitted) is None
    assert len(maps) == 1 and "banner" in omitted[0] and "2048" in omitted[0]
    with pytest.raises(GreenwareError, match="sign"):
        _base_map(b"broken", {"name": "sign"}, maps, omitted)


def test_preview_and_editable_delivery_distinguish_maps_on_every_route(workspace):
    import shutil

    program = Path(__file__).resolve().parents[1] / "examples/pipit/pipit.gw.py"
    shutil.copyfile(program, workspace / "programs/pipit.gw.py")
    built = sdk("build", program="programs/pipit.gw.py")
    preview = every_route("roblox", bundle=built["bundle"])
    assert any("base colour" in item and "--editable" in item for item in preview["skipped"])
    delivery = every_route("roblox", bundle=built["bundle"], editable=True)
    assert not any("base colour" in item for item in delivery["skipped"])
    script = Path(delivery["script"]).read_text(encoding="utf8")
    payload = json.loads(re.search(r"local payload = \[(=*)\[(.*?)\]\1\]\n", script, re.DOTALL)[2])
    tag, = payload["base_maps"]
    assert tag.startswith("512x256/")
    for level in payload["levels"]:
        assert {p.get("base_map") for p in level["primitives"] if p["material"] == "lettering"} == {tag}


def test_editable_asset_uses_stable_keys_and_no_uploads(workspace):
    built = sdk("build", program="programs/potted.gw.py")
    result = every_route("roblox", bundle=built["bundle"], editable=True)
    assert not result["model"] and result["editable"] and result["levels"] > 1
    script = Path(result["script"]).read_text(encoding="utf8")
    payload = re.search(r"local payload = \[(=*)\[(.*?)\]\1\]\n", script, re.DOTALL)
    plan = json.loads(payload[2])
    assert plan["generation"] == result["bundle_generation"] == built["bundle_generation"]
    assert "game.PlaceId == 0" in script and "game.GameId == 0" in script
    assert all(x not in script for x in ("PostAsync", "GetAsync", "CreateAssetAsync", "loadstring", "PublishAsync"))
    assert len(set(p["key"] for v in plan["levels"] for p in v["primitives"])) == result["mesh_parts"]
    assert sum(len(p["indices"]) for v in plan["levels"] for p in v["primitives"]) == result["triangles"]*3
    assert all(v["bundle_generation"] == plan["generation"] for v in plan["levels"])
    assert plan["sockets"] and all(v["detail_m"] for v in plan["levels"][:-1])
    bad = every_route("roblox", bundle=built["bundle"], level=1, editable=True)
    assert bad["error"]["code"] == "BAD_ARGUMENT" and "level" in bad["error"]["next"]


def test_failed_native_run_publishes_no_model_and_keeps_prior_files(workspace, monkeypatch):
    from greenware.ops import roblox_native

    folder = sdk("build", program="programs/frame.gw.py")["bundle"]
    prior = Path(sdk("roblox", bundle=folder, editable=True)["script"])
    original = prior.read_bytes()

    def fail(plan, work):
        (work / "asset.rbxm").write_bytes(b"truncated")
        raise GreenwareError("ENGINE_FAILED", "invalid Studio snapshot", "check the editor")

    monkeypatch.setattr(roblox_native, "observe", fail)
    err = sdk("roblox", bundle=folder, editable=True, run=True)["error"]
    assert err["code"] == "ENGINE_FAILED"
    assert list(prior.parent.iterdir()) == [prior] and prior.read_bytes() == original


def test_output_needs_matching_complete_native_blocks(tmp_path):
    path = tmp_path / "script.log"
    raw = b"a binary model\x00\xff"
    b64 = base64.b64encode(raw)
    header = b'print("GW_FINISHED test")\r\n'
    block = b"GW_OUT model "+b64+b"\r\n"
    tail = b"GW_END model "+hashlib.sha256(b64).hexdigest().encode()+b"\r\n"
    for incomplete in (b"", block, tail, block+tail+block, block+block+tail, block+tail+tail, block+tail+b"GW_ERROR oops\n"):
        path.write_bytes(header+incomplete)
        assert not _finished(path, b"GW_FINISHED test")
        with pytest.raises(GreenwareError):
            _read_output(path)
    path.write_bytes(header+block+tail+b"GW_FINISHED test\r\n")
    assert _finished(path, b"GW_FINISHED test") and _read_output(path) == {"model": raw}


def test_editable_saved_data_fence_cannot_be_closed_by_names():
    from greenware.ops.roblox import _literal

    for text in ("]=]", "x]=", "]===]", "]===]=]=]===]", "][", "end="):
        script = _literal(text)
        fence = re.match(r"\[(=*)\[", script)
        at = script.find("]"+fence[1]+"]")
        assert script[fence.end():at] == text and at + len(fence[1]) + 2 == len(script)


@pytest.mark.parametrize("fault", ["missing", "truncated", "hits", "repeated", "missing_far"])
def test_studio_must_supply_every_actual_camera(tmp_path, fault):
    from greenware.ops.roblox_native import _pictures
    from greenware.matrix.sheet import SIZE

    rows = {k: bytes([140, 170, 185, 255]) * SIZE**2 for k in ("picture", "front", "right", "top", "far1")}
    measurements = [dict(name=k, rays=SIZE**2, hits=SIZE**2) for k in rows]
    if fault == "missing":
        del rows["front"]
    elif fault == "missing_far":
        del rows["far1"]
    elif fault == "truncated":
        rows["right"] = rows["right"][:-1]
    elif fault == "repeated":
        measurements[3] = measurements[1]
    else:
        measurements[3]["hits"] = 0
    with pytest.raises(GreenwareError, match="Studio"):
        _pictures(rows, tmp_path, measurements, 2)


def test_studio_only_recovery_names_an_executable_choice(workspace, monkeypatch):
    root = workspace / "game"
    result = sdk("init", path=str(root), harness="claude-code", targets=["roblox"])
    assert "error" not in result
    program = workspace / "programs/box.gw.py"
    monkeypatch.chdir(root)
    folder = sdk("build", program="programs/box.gw.py", text=program.read_text())["bundle"]
    refused = sdk("matrix", bundle=folder)
    assert "engines=['roblox']" in refused["error"]["next"]
    monkeypatch.setenv("GREENWARE_ROBLOX", str(root / "missing-editor.exe"))
    taken = sdk("matrix", bundle=folder, engines=["roblox"])
    assert not taken["ok"] and taken["engines"][0]["error"]["code"] == "ENGINE_NOT_FOUND"


def test_same_outline_still_requires_the_correct_native_mesh_and_triangle_count():
    import numpy as np
    from greenware.ops.roblox_native import _compare_far, _verify_draws

    level = lambda name, faces: {"primitives": [{"role": "beam", "key": name, "indices": [0,1,2]*faces, "opacity": 1.}]}
    plan = {"levels": [level("0/beam", 10), level("1/beam", 8)]}
    row = {"name": "far1", "triangles": {"mesh/1/beam": 8}, "parts": 1}
    _verify_draws([row], plan)
    for wrong in ({"mesh/0/beam": 10}, {"mesh/1/beam": 10}, {"mesh/1/beam": 8, "mesh/0/beam": 10}):
        with pytest.raises(GreenwareError, match="wrong meshes"):
            _verify_draws([{**row, "triangles": wrong}], plan)
    alpha = np.array([[0,255],[255,255]], dtype=np.uint8)
    same = {0: alpha>127, 1: alpha>127}
    ties = _compare_far(alpha, same, 1)
    assert json.loads(json.dumps(ties)) == ties
    assert ties["passed"] and not ties["outline_matched_uniquely"] and ties["identical_masks"] == [0,1]
    assert not _compare_far(255-alpha, same, 1)["passed"]
    assert not _compare_far(alpha, {0: alpha>127, 1: alpha<127}, 1)["passed"]


def test_retry_discards_the_failed_process_and_keeps_one_deadline(monkeypatch):
    from greenware.ops import roblox_native as native

    calls = []

    def once(script, *, deadline, **kwargs):
        calls.append((script, deadline))
        if len(calls) == 2:
            return {"new": b"whole"}
        raise native._ShutdownFailure()

    monkeypatch.setattr(native, "_once", once)
    with pytest.warns(RuntimeWarning, match="fresh local place"):
        assert native._execute("abc") == {"new": b"whole"}
    assert calls[0] == calls[1]
    with pytest.warns(RuntimeWarning, match="fresh local place"), pytest.raises(GreenwareError, match="shutdown"):
        native._execute("xyz")
    assert len(calls) == 4
