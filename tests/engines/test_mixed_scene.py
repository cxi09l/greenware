"""A character and moving parts share a saved Godot scene. The game's edits must survive a revision."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from engines.common import keep
from greenware.matrix.engines import engine_path
from helpers.three_ways import sdk

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.godot]

PORTER = '''from greenware import Asset, box

PARAMS = {"size": .24, "change": False}

def build(p):
    a = Asset("porter")
    hips = a.bone("hips", at=(0, 0, .5))
    spine = a.bone("spine", on=hips, length=.4 if p.change else .3)
    hand = a.bone("hand", on=spine, length=.2)
    a.material("coat", base_color="#207962")
    a.part(box(.24, .18, .2), group="belt", material="leather", on=hips)
    a.part(box(p.size, .2, .35), group="jacket", material="coat", on=spine)
    grip = a.part(box(.09, .12, .1), group="hand", material="skin", on=hand)
    a.attach("grip", on=grip, at=(.02, 0, 0))
    a.slot("coat", groups=["jacket"])
    return a
'''

DEPOT = '''from greenware import Scene

PARAMS = {"new": False, "change": False}

def build(p):
    s = Scene("depot")
    person = s.asset("porter.gw.py")
    s.place(s.asset("cabinet.gw.py"), key="desk", turn=22, params={"width": 1.15 if p.new else .8})
    for k in (["claude", "milo"] if p.new else ["milo", "claude"]):
        j = int(k == "claude")
        s.place(person, key=k, at=(j*2-1, -.4, 0), turn=j*15, params={
            "size": .33 if p.new else .24, "change": p.change})
    if p.new:
        s.place(s.asset("cabinet.gw.py"), key="door", at=(0, 1.2, 0), params={"width": 1.15})
    return s
'''


def test_two_skeletons_coats_sockets_and_hinges_survive_a_saved_revision(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    shutil.copy(ROOT / "tests/programs/cabinet.gw.py", tmp_path)
    Path("porter.gw.py").write_text(PORTER)
    Path("depot.scene.gw.py").write_text(DEPOT)
    versions = []
    for key in ("before", "after", "incompatible"):
        built = sdk("build", program="depot.scene.gw.py", out=key,
                    params={"new": key != "before", "change": key == "incompatible"})
        assert "error" not in built, built
        versions.append(tmp_path / built["bundle"])
    project = tmp_path / "project"
    shutil.copytree(ROOT / "importers/greenware-godot", project)
    shutil.copy(ROOT / "tests/engines/mixed_scene.gd", project)
    (project / "project.godot").write_text('config_version=5\n[application]\nconfig/name="depot"\n')
    evidence = {}
    for phase in ("place", "update", "reopen"):
        out = tmp_path / f"{phase}.json"
        proc = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project), "--script",
                               "res://mixed_scene.gd", "--", phase, *map(str, versions), str(out)],
                              text=True, capture_output=True, timeout=35)
        assert proc.returncode == 0 and out.exists(), (proc.stdout[-900:], proc.stderr[-2200:])
        assert "SCRIPT ERROR" not in proc.stderr, proc.stderr
        evidence[phase] = data = json.loads(out.read_bytes())
        assert data["shared"] and data["linked"] and data["socket"] and data["hinge"], data
        assert data["pivot"] and data["added"] == (phase != "place"), data
        assert data["overrides"] and data["width"] == pytest.approx(.24 if phase == "place" else .33, abs=.001)
        if phase == "update":
            assert data["independent"] and data["refused"] and data["retry"] and data["kept"], (data, proc.stderr)
        if phase != "reopen":
            assert data["saved"] == data["packed"] == 0
    assert len({p["pid"] for p in evidence.values()}) == 3
    keep("mixed-scene/saved", {"readback.json": evidence})
    answer = sdk("matrix", bundle=str(versions[1]), engines=["godot"])
    assert "error" not in answer, answer
    report, = answer["engines"]
    folder = versions[1] / "matrix" / "godot"
    assert report["error"] is None, (report["error"], (folder / "log.txt").read_text()[-1800:])
    receipt = json.loads((folder / "receipt.json").read_bytes())
    keep("mixed-scene/matrix", {"result.json": answer, "receipt.json": receipt,
                                **{p.name: p for p in folder.glob("*.png")}})
    assert answer["ok"], report["mismatches"]
    desk, right, left, added = receipt["placements"]
    assert added["name"] == "door" and added["geometry"] == desk["geometry"]
    assert len(desk["meshes"]) == 6
    assert left["geometry"] == right["geometry"]
    assert left["slots"]["coat"]["rig"] != right["slots"]["coat"]["rig"]
