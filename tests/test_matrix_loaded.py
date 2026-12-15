"""M1-09: each engine vouches for the GLB files it loaded, and matrix checks them (second review, N5).

A receipt's bundle_generation is written by Greenware, after it reads the engine's receipt. What the engine itself
vouches for is `loaded`: each GLB file its importer loaded, with the SHA-256 and byte length taken inside the engine.
matrix compares them with the bundle's own files; a stale file, a missing digest or a missing report is a mismatch,
named plainly, on every route. The importers' own side is held by the engine tests (a real import passes only when
its digests are the bundle's); here a stand-in engine, a real process the CLI runs too, plays the importer."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import greenware
from conftest import ROOT
from greenware.ops.matrix import check_loaded
from helpers.stand_in import blender_control, launcher
from helpers.three_ways import three_ways

STAND_IN = '''"""A stand-in Blender: copies the kept box receipt and reports, as `loaded`, what STAND_IN_LOADED says."""
import hashlib, json, os, shutil, sys
from pathlib import Path

bundle, out = Path(sys.argv[-2]), Path(sys.argv[-1])
receipt = json.loads(Path(os.environ["STAND_IN_KEPT"]).read_text(encoding="utf-8"))
for filename in receipt["sheet_views"].values():
    shutil.copyfile(Path(os.environ["STAND_IN_KEPT"]).parent / filename, out / filename)
how = os.environ["STAND_IN_LOADED"]
if how != "nothing":
    # "own": the bundle's box.glb; otherwise the path of another GLB, loaded in its place (a stale file)
    data = (bundle / "box.glb").read_bytes() if how == "own" else Path(how).read_bytes()
    entry = {"file": "box.glb", "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    if os.environ.get("STAND_IN_NO_DIGEST"):
        del entry["sha256"]
    receipt["loaded"] = [entry]
(out / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
shutil.copyfile(Path(os.environ["STAND_IN_PICTURE"]), out / "picture.png")
'''


@pytest.fixture
def stand_in(workspace, monkeypatch):
    script = workspace / "stand_in_blender.py"
    script.write_text(STAND_IN, encoding="utf-8")
    exe = launcher(workspace, script)
    monkeypatch.setenv("GREENWARE_BLENDER", str(exe))
    monkeypatch.setenv("STAND_IN_KEPT", str(ROOT / "tests" / "fixtures" / "box_readbacks" / "blender" / "box.blender.receipt.json"))
    monkeypatch.setenv("STAND_IN_PICTURE", str(ROOT / "tests" / "fixtures" / "box_readbacks" / "blender" / "box.blender.png"))
    built = greenware.build("programs/box.gw.py")
    blender_control(workspace, built.bundle, monkeypatch)
    stale = greenware.build("programs/box.gw.py", {"width": 0.5}, out="old")
    return built, Path(stale.bundle) / "box.glb"


def _blender(monkeypatch, built, how: str) -> dict:
    monkeypatch.setenv("STAND_IN_LOADED", how)
    answer = three_ways("matrix", bundle=built.bundle, engines=["blender"])
    (blender,) = answer["engines"]
    return answer, blender


def test_the_bundles_own_glb_passes_and_is_named_as_vouched(stand_in, monkeypatch):
    built, _ = stand_in
    answer, blender = _blender(monkeypatch, built, "own")
    assert answer["ok"] and blender["mismatches"] == [], blender["mismatches"]
    (row,) = blender["loaded"]
    assert row["file"] == "box.glb" and row["same_as_bundle"] is True and len(row["sha256"]) == 64


def test_a_stale_glb_fails_on_every_route(stand_in, monkeypatch):
    """The planted fault: the importer loads another build's box.glb. three_ways gives the same answer on the SDK,
    the CLI and MCP, so each route fails with the same named mismatch."""
    built, stale = stand_in
    answer, blender = _blender(monkeypatch, built, str(stale))
    assert not answer["ok"] and not blender["ok"]
    (wrong,) = [m for m in blender["mismatches"] if m.startswith("loaded")]
    assert wrong.startswith("loaded box.glb: the engine read SHA-256 ") and "the bundle's file is " in wrong, wrong
    assert blender["loaded"][0]["same_as_bundle"] is False


@pytest.mark.parametrize("how", ["nothing", "no digest"])
def test_an_engine_that_vouches_for_nothing_fails(stand_in, monkeypatch, how):
    built, _ = stand_in
    if how == "no digest":
        monkeypatch.setenv("STAND_IN_NO_DIGEST", "1")
    answer, blender = _blender(monkeypatch, built, "nothing" if how == "nothing" else "own")
    assert not answer["ok"]
    want = ("loaded: the engine did not report the SHA-256 of the GLB files it loaded (the bundle has box.glb)"
            if how == "nothing" else "loaded box.glb: the engine gave no SHA-256 for it")
    assert want in blender["mismatches"], blender["mismatches"]


def test_check_loaded_names_each_way_it_can_go_wrong():
    want = {"a.glb": ("1" * 64, 10), "a.1.glb": ("2" * 64, 5)}
    own = [{"file": "a.glb", "sha256": "1" * 64, "bytes": 10}, {"file": "a.1.glb", "sha256": "2" * 64, "bytes": 5}]
    assert check_loaded(own, want)[0] == []
    assert check_loaded(own[:1], want)[0] == ["loaded a.1.glb: not reported by the engine"]
    assert check_loaded(own + [{"file": "b.glb", "sha256": "3" * 64, "bytes": 1}], want)[0] == [
        "loaded: the engine loaded 'b.glb', which is not one of the bundle's level files (a.1.glb, a.glb)"]
    short = [own[0], {**own[1], "bytes": 4}]
    assert check_loaded(short, want)[0] == [
        "loaded a.1.glb: the engine read SHA-256 222222222222... (4 bytes), the bundle's file is 222222222222... "
        "(5 bytes)"]
    assert check_loaded(None, want)[0][0].startswith("loaded: the engine did not report")
    assert check_loaded([], want)[0][0].startswith("loaded: the engine did not report")
