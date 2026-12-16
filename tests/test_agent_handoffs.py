"""A client should complete a handoff without weakening a constraint or approving code."""
import json
from pathlib import Path

import pytest

import greenware
from greenware.errors import GreenwareError
from greenware.ops import cli, trust
from greenware.ops.scene import _held_to_targets
from greenware.workspace import maintain


def test_parent_discovery_and_probe(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "studio space"
    greenware.init(path=str(root), skills=True)
    record = tmp_path / "operator" / "built.txt"
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(record))
    assert maintain(path=str(root), probe=True).ok
    assert not record.exists()
    capsys.readouterr()
    assert cli.main(["discover", "--capabilities", "--path", root.name, "--json"]) == 0
    assert Path(json.loads(capsys.readouterr().out)["capabilities"]["workspace"]["root"]) == root
    assert Path.cwd() == tmp_path
    assert cli.main(["discover", "--path", root.name, "--json"]) != 0
    assert cli.main(["discover", "--capabilities", "--path", "missing", "--json"]) != 0
    assert Path.cwd() == tmp_path
    assert cli.main(["discover", "--capabilities", "--path", "--json"]) != 0
    record.mkdir()
    bad = maintain(path=str(root), probe=True)
    assert not bad.ok and "local build record" in bad.issues[-1]


def test_private_record_with_home_blocked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(trust, "_built", set())
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(tmp_path / "operator" / "built.txt"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "blocked"))
    (tmp_path / "blocked").touch()
    assert trust.probe_record() is None
    assert not trust.remember("a" * 64)
    trust._built.clear()
    assert trust._built_here("a" * 64)
    assert not trust._built_here("b" * 64)


def test_scene_limits_are_optional_and_owned():
    side = dict(totals=dict(draw_calls=76, triangles=30400), assets=[])
    assert not _held_to_targets(side)
    side["targets"] = {"draw_calls": 64}
    with pytest.raises(GreenwareError) as exc:
        _held_to_targets(side)
    assert exc.value.code == "TARGET_FAILED"
    assert "owner" in exc.value.next and "Keep the existing limits" in exc.value.next
    assert side["targets"] == {"draw_calls": 64}


def test_study_and_preview_handoff(workspace):
    control = workspace / ".greenware"
    control.mkdir(exist_ok=True)
    (control / "workspace.json").write_text('{"greenware":"workspace-1","name":"studio"}')
    path = "programs/box.gw.py"
    first = greenware.build(program=path, params={"width": 0.45})
    greenware.picture(bundle=first.bundle, views=[{"eye": [2, -3, 2], "target": [0, 0, 0]}], name="detail")
    picture = Path(first.bundle) / "pictures/detail.png"
    saved = picture.read_bytes()
    other = greenware.build(program=path, params={"width": 0.8}, out="studies")
    read = greenware.source(program=path, params=True)
    assert read.source == other.source and first.source in read.edit_note
    assert greenware.source(program=first.bundle, params=True).source == first.source
    reply = greenware.edit(program=path, base=first.source, replacements=[
        {"old": 'material="wood"', "new": 'material="metal"'}])
    assert picture.read_bytes() == saved
    assert any("custom pictures: detail" in warning for warning in reply.warnings)
    assert json.loads(Path(first.bundle, "box.history.json").read_text())["entries"][-1]["parent"] == first.source


def test_bad_probe_state_and_untrusted_folder_names(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    record = tmp_path / "owner.txt"
    record.write_bytes(bytes([255]))
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(record))
    assert trust.probe_record()
    assert record.read_bytes() == bytes([255])
    root = tmp_path / "demo$(danger)"
    result = greenware.init(path=str(root), name="example")
    for line in result.text().splitlines():
        if "greenware workspace " in line or "greenware discover " in line:
            assert "$(" not in line
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(root / "built.txt"))
    assert trust.probe_record()
    marker = root / ".greenware/workspace.json"
    marker.write_text("[" * 4000 + "]" * 4000)
    capsys.readouterr()
    assert cli.main(["discover", "--capabilities", "--path", root.name, "--json"]) != 0
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "BAD_WORKSPACE"


def test_project_cannot_supply_its_own_redirected_trust_record(tmp_path, monkeypatch):
    root = tmp_path / "studio"
    greenware.init(path=str(root))
    fake = root / "built.txt"
    fake.write_text("a" * 64 + "\n", encoding="ascii")
    monkeypatch.setattr(trust, "_built", set())
    monkeypatch.chdir(root)
    for redirected in (str(fake), "built.txt"):
        monkeypatch.setenv("GREENWARE_BUILT_LIST", redirected)
        assert not trust._built_here("a" * 64)
        assert trust.probe_record()


def test_custom_camera_advice_is_bounded_and_leaves_user_files_alone(tmp_path):
    from greenware.ops.picture import CAMERAS, preview_warnings

    pics = tmp_path / "pictures"
    pics.mkdir()
    saved = json.dumps({"greenware": CAMERAS, "bundle_generation": "a" * 64})
    (pics / "overview.cameras.json").write_text(saved)
    assert not preview_warnings(tmp_path, "a" * 64)
    assert "overview" in preview_warnings(tmp_path, "b" * 64)[0]
    for i in range(70):
        (pics / f"angle{i}.cameras.json").write_text(saved)
    assert "64" in preview_warnings(tmp_path, "b" * 64)[-1]
    assert (pics / "overview.cameras.json").read_text() == saved
