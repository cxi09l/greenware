"""Regression cases from a scene author following the actual next steps."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

from greenware.bundle.scene import scene_fingerprint
from helpers import three_ways as tw
from test_scene_ops import FOLDER, SCENE, good, sidecar, street, tree  # noqa: F401


def test_reproduce_the_placed_asset_with_its_actual_values(workspace):
    program = Path("programs/stand.scene.gw.py")
    part = Path("programs/kit/tray.gw.py")
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_text("""from greenware import Asset, box
PARAMS = {"n": 1, "space": 0.5}

def build(p):
    a = Asset("tray")
    for i in range(p.n):
        a.part(box(.1, .1, .1), group=f"piece{i}", material="wood", at=(i * p.space, 0, .05))
    a.targets(triangles={0: 60})
    return a
""", encoding="utf-8")
    program.write_text("""from greenware import Scene

def build(p):
    s = Scene("stand")
    s.shared(space=0.3)
    s.place(s.asset("kit/tray.gw.py"), params={"n": 10})
    return s
""", encoding="utf-8")
    err = tw.three_ways("build", program=program.as_posix())["error"]
    assert err["code"] == "TARGET_FAILED" and "120 triangles" in err["message"]
    assert "programs/kit/tray.gw.py" in err["next"]
    params = json.JSONDecoder().raw_decode(err["next"].split("params=", 1)[1])[0]
    assert params == {"n": 10, "space": 0.3}
    repeated = tw.sdk("build", program=part.as_posix(), params=params)["error"]
    assert repeated["code"] == "TARGET_FAILED" and "120 triangles" in repeated["message"]
    assert Path("out/tray.failed/tray.glb").is_file()


def _replace_side(side: dict):
    """Make a self-consistent set of file digests from an untrusted producer."""
    inventory = FOLDER / "market_street.scene.files.json"
    doc = json.loads(inventory.read_bytes())
    name = FOLDER / "market_street.scene.gw.json"
    side["fingerprint"] = scene_fingerprint(side)
    raw = json.dumps(side).encode()
    name.write_bytes(raw)
    old = doc["files"][name.name]
    new = doc["files"][name.name] = hashlib.sha256(raw).hexdigest()
    glb = FOLDER / "market_street.scene.glb"
    data = glb.read_bytes()
    assert old.encode() in data
    data = data.replace(old.encode(), new.encode())
    glb.write_bytes(data)
    doc["files"][glb.name] = hashlib.sha256(data).hexdigest()
    inventory.write_text(json.dumps(doc), encoding="utf-8")


def test_a_matching_manifest_does_not_allow_a_scene_to_open_other_folders(street):
    good(tw.sdk("build", program=SCENE))
    outside = shutil.copytree(FOLDER / "assets/house", Path("out/elsewhere"))
    before = tree(outside)
    side = sidecar()
    for path in ["../elsewhere", "assets/../../elsewhere", "assets/house.2"]:
        side["assets"][1]["bundle"] = path
        _replace_side(side)
        for op in ["measure", "picture"]:
            error = tw.sdk(op, bundle=FOLDER.as_posix())["error"]
            assert error["code"] == "BAD_BUNDLE" and "assets/house" in error["message"], error
    # Rebuilding cannot read or retire a folder outside the scene either.
    side["assets"][1]["bundle"] = "assets/../../elsewhere"
    _replace_side(side)
    error = tw.sdk("build", program=SCENE)["error"]
    assert error["code"] == "BAD_BUNDLE" and "another out" in error["next"], error
    assert tree(outside) == before


def test_check_names_unexpected_geometry_and_nested_damage_but_keeps_notes_and_pictures(street):
    good(tw.sdk("build", program=SCENE))
    folder = FOLDER / "assets/house"
    (folder / "mine.txt").write_text("keep this")
    answer = good(tw.three_ways("picture", bundle=FOLDER.as_posix(), size=160))
    assert answer["triangles"] == 3740 and len(answer["views"]) == 8
    assert good(tw.sdk("check", bundle=FOLDER.as_posix()))["ok"]
    for name in ["extra.glb", "assets/house/extra.GLB", "assets/house/house.parts.json"]:
        path = FOLDER / name
        path.write_bytes(b"unexpected")
        check = good(tw.sdk("check", bundle=FOLDER.as_posix()))
        assert not check["ok"] and check["integrity"] == "changed", check
        assert name in check["changed_files"], check
        assert path.read_bytes() == b"unexpected"
        if name.startswith("assets/"):
            assert not next(r["ok"] for r in check["assets"] if r["asset"] == "house")
        path.unlink()
    assert (folder / "mine.txt").read_text() == "keep this"


def test_copied_inputs_needing_repair_do_not_send_the_author_in_a_circle(street):
    good(tw.sdk("build", program=SCENE))
    path = FOLDER / "house.gw.py"
    path.write_bytes(path.read_bytes() + b"# local edit\n")
    error = tw.sdk("check", bundle=FOLDER.as_posix())["error"]
    assert "check it first" not in error["next"] and "original" in error["next"]


def test_scene_totals_must_agree_with_the_meshes_and_placements(street):
    good(tw.sdk("build", program=SCENE))
    side = sidecar()
    side["totals"]["triangles"] = 1
    _replace_side(side)
    error = tw.sdk("measure", bundle=FOLDER.as_posix())["error"]
    assert error["code"] == "BAD_BUNDLE" and "totals" in error["message"]


def test_a_missing_inventory_row_is_refused_before_check_runs_anything(street, monkeypatch):
    from importlib import import_module

    good(tw.sdk("build", program=SCENE))
    manifest = FOLDER / "market_street.scene.files.json"
    original = json.loads(manifest.read_bytes())

    def must_not_run(*args, **kwargs):
        raise AssertionError("a damaged scene must not run")

    monkeypatch.setattr(import_module("greenware.ops.build"), "run_checked", must_not_run)
    for suffix in ["glb", "gw.json", "gw.py", "json"]:
        name = "market_street.scene." + suffix
        files = {k: v for k, v in original["files"].items() if k != name}
        assert name in original["files"]
        manifest.write_text(json.dumps({**original, "files": files}), encoding="utf-8")
        error = tw.sdk("check", bundle=FOLDER.as_posix())["error"]
        assert error["code"] == "BAD_BUNDLE" and "another out" in error["next"], error


def test_boolean_placement_advice_is_a_working_python_call(workspace):
    import ast

    program = Path("programs/stand.scene.gw.py")
    part = Path("programs/tray.gw.py")
    part.write_text("""from greenware import Asset, box
PARAMS = {"wide": False}
def build(p):
    a = Asset("tray")
    for n in range(2 if p.wide else 1):
        a.part(box(1,1,1), group="crate", material="wood", at=(2*n,0,0))
    a.targets(triangles={0: 12})
    return a
""", encoding="utf-8")
    program.write_text("""from greenware import Scene
def build(p):
    s = Scene("stand")
    s.place(s.asset("tray.gw.py"), params={"wide": True})
    return s
""", encoding="utf-8")
    error = tw.three_ways("build", program=program.as_posix())["error"]
    args = error["next"].split("greenware.build(", 1)[1].split("). Look in", 1)[0]
    call = ast.parse(f"build({args})", mode="eval").body
    keywords = {arg.arg: ast.literal_eval(arg.value) for arg in call.keywords}
    assert keywords["params"] == {"wide": True}
    repeated = tw.sdk("build", **keywords)["error"]
    assert repeated["code"] == "TARGET_FAILED" and "24 triangles" in repeated["message"]
