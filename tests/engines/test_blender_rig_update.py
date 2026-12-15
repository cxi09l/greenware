"""M2-02. The saved file and the artist's project data always belong to the artist."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from engines.common import keep, ROOT
from greenware import build
from greenware.matrix.engines import engine_path
from helpers.three_ways import cli, mcp, sdk

pytestmark = [pytest.mark.engine, pytest.mark.blender]


def _artist(file, original=None, *, hook=False):
    report = file.with_suffix(".artist.json")
    script = Path(__file__).with_name("blender_rig_update.py")
    args = [str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
            "--python", str(script), "--", str(ROOT / "importers/greenware-blender"), str(file.resolve()), str(report)]
    if original:
        args.append(str(Path(original).resolve()))
    if hook:
        args.append("hook")
    r = subprocess.run(args, capture_output=True, text=True, timeout=180)
    assert r.returncode == 0 and report.is_file(), r.stdout[-2800:] + r.stderr[-900:]
    return json.loads(report.read_bytes())


def _hash(file):
    return sha256(file.read_bytes()).hexdigest()


def _preserved(old, revised):
    assert old["artist"] == revised["artist"]
    assert old["other"] == revised["other"]
    assert old["artist"]["flags"][:3] == [True, True, True]
    assert old["artist"]["control"][:3] == ["IK", "Look here", 2]
    assert old["artist"]["material"] == ["OBJECT", "Fitted wool"]
    assert old["artist"]["patina"] == "Artist patina"
    for obj in ("Tailor's cut", "Window display"):
        assert revised["weights"][obj][0] == pytest.approx({"hip": .375, "torso": .625, "Mask": .63})


def test_update_a_saved_outfit_and_approve_only_the_seen_transfer(workspace):
    program = workspace / "outerwear.gw.py"
    shutil.copy(ROOT / "tests/fixtures" / program.name, program)
    original = build(str(program), params={"paint": True}, out="A")
    sizes = {"width": .18, "chest": .153, "paint": True}
    fitted = build(str(program), params=sizes, out="B")
    panels = build(str(program), params={**sizes, "panels": 24}, out="C")
    stale = build(str(program), params={**sizes, "panels": 32}, out="D")
    source = workspace / "store.blend"
    artist = _artist(source, original.bundle)
    before = _hash(source)
    request = {"scene": str(source), "engine": "blender", "placement": artist["placement"],
               "original": str(Path(original.bundle) / "outerwear.gw.json"), "bundle": fitted.bundle}
    result = sdk("update", **request, out="fitted")
    assert result.get("reopened"), result
    assert result["changes"]["rig"]["affected"] == 0
    file = Path(result["scene"])
    after = _artist(file)
    _preserved(artist, after)
    assert artist["weights"] == after["weights"]
    assert artist["meshes"]["Tailor's cut"] != after["meshes"]["Tailor's cut"]
    assert artist["meshes"]["Window display"] != after["meshes"]["Window display"]
    saved = _hash(file)
    request.update(scene=str(file), original=fitted.bundle, bundle=panels.bundle)
    refused = sdk("update", **request, out="unseen")
    assert "preview" in refused["error"]["message"] and not Path("unseen").exists()
    offer = cli("update", **request, preview=True, out="proposal")
    assert "error" not in offer and not offer["reopened"], offer
    assert Path(offer["scene"]).resolve() == file.resolve() and not list(Path("proposal").glob("*.blend"))
    rig = offer["changes"]["rig"]
    receipt = json.loads(Path(rig["report"]).read_bytes())
    token = rig["approval"]
    assert len(token) == 64 and receipt["approval"] == token and rig["affected"] > 0
    proposed = receipt["meshes"]["Tailor's cut"]
    assert proposed["affected"] and 0 not in proposed["affected"]
    assert _hash(Path(rig["before"])) != _hash(Path(rig["after"]))
    assert saved == _hash(file)  # stopping at the preview is cancellation
    hooked = workspace / "hooked.blend"
    _artist(hooked, fitted.bundle, hook=True)
    linked = _hash(hooked)
    refused = sdk("update", **{**request, "scene": str(hooked)}, preview=True, out="hook-preview")
    assert "a hook uses vertex numbers" in refused["error"]["message"], refused
    assert linked == _hash(hooked) and not Path("hook-preview").exists()
    wrong_scene = workspace / "changed.blend"
    wrong_scene.write_bytes(file.read_bytes() + b"\0")
    failures = {}
    for label, args in (("different-revision", {"bundle": stale.bundle}),
                        ("different-scene", {"scene": str(wrong_scene)}),
                        ("altered-token", {"approval": "1" * 64}),
                        ("wrong-original", {"original": original.bundle})):
        fail = sdk("update", **{**request, "approval": token, "out": label, **args})
        assert "error" in fail and not Path(label).exists(), fail
        if label != "wrong-original":
            assert "stale" in fail["error"]["message"], fail
        failures[label] = fail["error"]["message"]
        assert saved == _hash(file)
    approved = mcp("update", **request, approval=token, out="approved")
    assert approved.get("reopened"), approved
    assert approved["changes"]["rig"]["approval"] == token
    final = _artist(Path(approved["scene"]))
    _preserved(after, final)
    assert final["meshes"]["Tailor's cut"][1] > after["meshes"]["Tailor's cut"][1]
    assert final["weights"]["Window display"] == after["weights"]["Window display"]
    for name, row in receipt["meshes"].items():
        for v, weights in row["proposed"].items():
            assert final["weights"][name][int(v)] == pytest.approx(weights, abs=1e-7)
    repeat = sdk("update", **{**request, "scene": approved["scene"], "original": panels.bundle}, out="again")
    assert repeat.get("reopened") and repeat["changes"]["rig"]["affected"] == 0, repeat
    assert _artist(Path(repeat["scene"])) == final
    assert _hash(source) == before and _hash(file) == saved
    keep("M2-02", {"before.png": Path(rig["before"]), "after.png": Path(rig["after"]),
                    "preview.json": receipt, "artist-before.json": artist, "artist-after.json": final,
                    "revisions.json": {"source": before, "fitted": saved, "cancel": saved,
                                       "approved": _hash(Path(approved["scene"])), "repeated": _hash(Path(repeat["scene"])),
                                       "failures": failures, "approval": token}})
