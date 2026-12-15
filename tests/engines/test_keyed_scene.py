"""A static scene revision in a real game scene. The persistent placement belongs to the game."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from engines.common import keep
from greenware.matrix.engines import engine_path
from helpers.three_ways import sdk

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.engine


@pytest.fixture
def revisions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    programs = tmp_path / "programs"
    programs.mkdir()
    (programs / "seat.gw.py").write_text("""from greenware import Asset, box
import numpy as np
PARAMS = {"width": .55}

def build(p):
    asset = Asset("seat")
    asset.material("ash", base_color="#996638" if p.width < .8 else "#b09040")
    asset.material("pad", base_color="#305588", base_map=np.full((8, 8, 3), 210, dtype=np.uint8))
    asset.part(box(p.width, .45, .4), group="seat", material="ash", at=(0, 0, .2))
    asset.part(box(p.width, .45, .04), group="pad", material="pad", at=(0, 0, .42))
    return asset
""")
    program = "programs/courtyard.scene.gw.py"
    Path(program).write_text("""from greenware import Scene
PARAMS = {"new": False}

def build(p):
    s = Scene("courtyard")
    seat = s.asset("seat.gw.py")
    keys = ["end", "near", "far"] if p.new else ["far", "near"]
    for i, k in enumerate(keys):
        s.place(seat, key=k, at=(2 * i, 0, 0), params={"width": .9 if p.new else .55})
    return s
""")
    versions = []
    for new in (False, True):
        result = sdk("build", program=program, params={"new": new}, out="after" if new else "before")
        assert "error" not in result, result
        versions.append(tmp_path / result["bundle"])
    damaged = tmp_path / "bad"
    shutil.copytree(versions[1], damaged)
    shutil.copyfile(versions[0] / "courtyard.scene.glb", damaged / "courtyard.scene.glb")
    source = programs / "seat.gw.py"
    source.write_text(source.read_text().replace("Asset, box", "Asset, box, hinge")
                      .replace('material="pad", at=', 'material="pad", moves=hinge("x", (0, 80)), at='))
    moving = sdk("build", program=program, params={"new": True}, out="moving")
    assert "error" not in moving, moving
    return versions, damaged


@pytest.mark.godot
def test_revision_after_reopen_keeps_identity_and_project_work(tmp_path, revisions):
    versions, damaged = revisions
    project = tmp_path / "project"
    shutil.copytree(ROOT / "importers/greenware-godot", project)
    shutil.copy(ROOT / "tests/engines/keyed_scene.gd", project)
    (project / "project.godot").write_text('config_version=5\n[application]\nconfig/name="courtyard"\n')
    evidence = {}
    for phase in ("place", "update", "reopen"):
        out = tmp_path / f"{phase}.json"
        proc = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project), "--script",
                               "res://keyed_scene.gd", "--", phase, *map(str, versions), str(damaged), str(out)],
                              text=True, capture_output=True, timeout=90)
        assert proc.returncode == 0 and out.exists(), (proc.stdout[-1600:], proc.stderr[-2200:])
        data = json.loads(out.read_bytes())
        assert "SCRIPT ERROR" not in proc.stderr, proc.stderr
        evidence[phase] = data
        assert data["kept"], data
        assert data["shared"] and data["width"] == pytest.approx(.55 if phase == "place" else .9)
        assert data["other_x"] == pytest.approx(0 if phase == "place" else 4)
        assert data["new_seat"] is (phase != "place")
        if phase == "update":
            assert data["refused"] and data["retry"] and data["same_node"] and data["protected_owned"]
            assert data["shared_edit"] and data["repaint"] and data["geometry"]
            assert "shared surface" in proc.stderr
            assert "Geometry on" in proc.stderr
            assert "different revisions" in proc.stderr
        if phase != "reopen":
            assert data["saved"] == 0 and data["packed"] == 0
    assert len({p["pid"] for p in evidence.values()}) == 3
    keep("terrain/godot-save", {"reopen.json": evidence})


@pytest.mark.three
def test_authorized_three_scene_changes_merge_into_a_persisted_instance(revisions):
    import os

    from greenware.matrix.three import _playwright, serve

    (before, after), broken = revisions
    server, port = serve({"/modules/": ROOT / "node_modules", "/app/": ROOT / "tests/engines",
                          "/importer/": ROOT / "importers/greenware-three", "/old/": before, "/new/": after,
                          "/broken/": broken, "/moving/": broken.parent / "moving/courtyard"})
    try:
        with _playwright()() as pw:
            browser = pw.chromium.launch(executable_path=str(engine_path("three")),
                                         headless=os.environ.get("GREENWARE_BROWSER_HEADED") != "1")
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/app/keyed_scene.html")
            page.wait_for_function("window.ready === true", timeout=30000)
            old = page.evaluate("() => window.place()")
            page.close()
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/app/keyed_scene.html")
            page.wait_for_function("window.ready === true", timeout=30000)
            updated = page.evaluate("loaded => window.revise(loaded)", old)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    keep("terrain/three-save", {"native.json": updated})
    assert updated["bad"] and updated["refused"] and updated["unchanged"] and updated["collision"]
    assert updated["movedRefusal"] and "geometry" in updated["custom"]
    assert updated["repeat"] == 3 and updated["newColour"] == "b09040"
    assert "static" in updated["moving"]
    assert updated["reopened"] and updated["identity"] and updated["shared"] and updated["kept"]
    assert updated["otherX"] == 4 and updated["added"]
    assert updated["before"] == pytest.approx(.55) and updated["after"] == pytest.approx(.9)
