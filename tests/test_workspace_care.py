"""Keep the owner's local work while repairing a moved workspace or handing off a build."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib

import pytest

import greenware
from greenware.errors import GreenwareError
from greenware.workspace import maintain, stamp


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in root.rglob("*") if p.is_file()}


def cli(*args, expected=0):
    proc = subprocess.run([sys.executable, "-m", "greenware", *args, "--json"], timeout=120,
                          capture_output=True, text=True)
    assert proc.returncode == expected, (proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


@pytest.mark.parametrize("targets,expected", [
    (None, "greenware"), (["godot", "roblox"], "greenware"),
    (["godot", "three"], "greenware[three]"),
])
def test_new_workspace_requests_the_browser_driver_only_for_an_explicit_three_target(tmp_path, targets, expected):
    project = tmp_path / "workspace"
    greenware.init(path=str(project), targets=targets)
    path = project / "pyproject.toml"
    initial = path.read_bytes()
    assert tomllib.loads(initial.decode())["project"]["dependencies"] == [expected]
    assert maintain(path=str(project)).ok
    path.unlink()
    assert maintain(path=str(project), action="repair").ok
    assert path.read_bytes() == initial


def test_changing_targets_leaves_custom_extras_alone(tmp_path, monkeypatch):
    project = tmp_path / "workspace"
    greenware.init(path=str(project), targets=["godot"])
    path = project / "pyproject.toml"
    monkeypatch.chdir(project)
    from greenware.ops.targets import targets

    original = path.read_bytes()
    targets(use=["godot", "three"])
    assert path.read_bytes() == original
    assert maintain(path=".").outdated == ["pyproject.toml"]
    assert maintain(path=".", action="upgrade").changed == ["pyproject.toml"]
    upgraded = path.read_bytes()
    assert b'"greenware[three]"' in upgraded
    owner = upgraded.replace(b"[three]", b"[three,skin]")
    path.write_bytes(owner)
    targets(use=["godot"])
    assert "pyproject.toml" in maintain(path=".", action="upgrade").kept
    assert path.read_bytes() == owner


def test_moved_workspace_refresh_keeps_owner_work(tmp_path):
    old, new = tmp_path / "base", tmp_path / "moved"
    greenware.init(path=str(old), harness="codex", targets=["godot", "three"])
    assert maintain(path=str(old)).ok
    old.rename(new)
    source = new / "programs/bench.gw.py"
    source.write_text("this source must never be executed")
    for name in ["AGENTS.md", ".greenware/notes.md", "out/model.txt"]:
        (new / name).write_text("owned")
    card = new / ".agents/skills/GRAMMAR.md"
    card.unlink()
    before = snapshot(new)
    report = maintain(path=str(new))
    assert not report.ok and ".codex/config.toml" in report.outdated
    assert ".agents/skills/GRAMMAR.md" in report.missing and "AGENTS.md" in report.kept
    assert snapshot(new) == before
    repaired = maintain(path=str(new), action="repair")
    assert card.is_file() and not repaired.ok
    assert repaired.outdated == [".codex/config.toml"]
    upgraded = maintain(path=str(new), action="upgrade")
    assert upgraded.ok
    assert upgraded.changed == [".codex/config.toml"]
    cfg = tomllib.loads((new / ".codex/config.toml").read_text())
    assert cfg["mcp_servers"]["greenware"]["args"][-1] == str(new)
    after = snapshot(new)
    assert {n for n in before if before[n] != after[n]} == {".greenware/workspace.json", ".codex/config.toml"}
    assert not maintain(path=str(new), action="upgrade").changed
    assert after == snapshot(new)


@pytest.mark.parametrize("harness", ["claude-code", "codex", "cursor", "opencode", "copilot", "antigravity"])
def test_legacy_project_is_upgraded_without_assuming_ownership(tmp_path, harness):
    original = tmp_path / "legacy"
    greenware.init(path=str(original), harness=harness, targets=["blender"])
    descriptor = original / ".greenware/workspace.json"
    data = json.loads(descriptor.read_bytes())
    data.pop("setup")
    data["owner"] = {"keep": "this"}
    descriptor.write_text(json.dumps(data), encoding="utf-8")
    custom = original / "AGENTS.md"
    custom.write_text("Project-specific art guide")
    original.rename(project := tmp_path / "current")
    observed = maintain(path=str(project))
    assert not observed.ok and observed.harness == harness and observed.legacy
    result = maintain(path=str(project), action="upgrade")
    assert result.ok and not result.legacy and result.changed
    assert (project / "AGENTS.md").read_text() == "Project-specific art guide"
    updated = json.loads((project / descriptor.relative_to(original)).read_bytes())
    assert {k: updated[k] for k in data} == data
    assert maintain(path=str(project)).ok


def test_managed_guides_refresh_and_custom_configs_are_reported(tmp_path):
    greenware.init(path=str(tmp_path), harness="claude-code")
    card = tmp_path / ".agents/skills/GRAMMAR.md"
    latest = card.read_bytes()
    card.write_text("old card")
    path = tmp_path / ".greenware/workspace.json"
    data = json.loads(path.read_bytes())
    data["setup"]["files"][".agents/skills/GRAMMAR.md"] = digest(card)
    path.write_text(json.dumps(data))
    custom = tmp_path / ".mcp.json"
    custom.write_text('{"mcpServers":{"project":{}}}')
    answer = maintain(path=str(tmp_path), action="upgrade")
    assert ".mcp.json" in answer.kept and not answer.ok
    assert custom.read_text() == '{"mcpServers":{"project":{}}}'
    assert card.read_bytes() == latest
    assert not maintain(path=str(tmp_path)).ok


def test_malformed_or_linked_settings_never_write(tmp_path):
    project = tmp_path / "project"
    greenware.init(path=str(project), harness="codex")
    marker = project / ".greenware/workspace.json"
    first = marker.read_bytes()
    missing = project / "out/.gitignore"
    missing.unlink()
    for bad in ([], {"greenware": "new-format", "name": "project"}, {"greenware": "workspace-1", "name": "project", "setup": {"files": []}}):
        marker.write_text(json.dumps(bad))
        with pytest.raises(GreenwareError):
            maintain(path=str(project), action="upgrade")
        assert not missing.exists()
    marker.write_bytes(first)
    outside = tmp_path / "personal"
    outside.write_text("mine")
    target = project / "AGENTS.md"
    target.unlink()
    try:
        target.symlink_to(outside)
    except OSError:
        target.mkdir()
    with pytest.raises(GreenwareError):
        maintain(path=str(project), action="upgrade")
    assert not missing.exists() and outside.read_text() == "mine"


def test_failed_repair_rolls_back_created_and_replaced_files(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    greenware.init(path=str(root), harness="codex")
    root.rename(root := tmp_path / "elsewhere")
    (root / "out/.gitignore").unlink()
    before = snapshot(root)
    replace = os.replace

    def fail_marker(src, dest, *args, **kwargs):
        if Path(dest) == root / ".greenware/workspace.json":
            raise OSError("simulate storage full")
        return replace(src, dest, *args, **kwargs)

    monkeypatch.setattr(os, "replace", fail_marker)
    with pytest.raises(GreenwareError, match="workspace"):
        maintain(path=str(root), action="upgrade")
    assert snapshot(root) == before


@pytest.mark.parametrize("edited", [False, True])
def test_opencode_v1_migrates_only_an_untouched_template(tmp_path, edited):
    old = tmp_path / "v1"
    greenware.init(path=str(old), harness="opencode")
    marker = old / ".greenware/workspace.json"
    data = json.loads(marker.read_bytes())
    data.pop("setup")
    marker.write_text(json.dumps(data))
    legacy = {"$schema": "https://opencode.ai/config.json", "mcp": {"greenware": {
        "type": "local", "command": [sys.executable, "-m", "greenware", "mcp", "--workspace", str(old)],
        "enabled": True,
    }}}
    if edited:
        legacy["mcp"]["other"] = {"type": "local", "command": ["my-server"]}
    raw = (json.dumps(legacy, indent=2) + "\n").encode()
    (old / "opencode.json").write_bytes(raw)
    old.rename(root := tmp_path / "current")
    file = root / "opencode.json"
    assert not maintain(path=str(root)).ok
    assert file.read_bytes() == raw
    report = maintain(path=str(root), action="upgrade")
    if edited:
        assert not report.ok and "opencode.json" in report.kept
        assert file.read_bytes() == raw
    else:
        assert report.ok and "opencode.json" in report.changed
        config = json.loads(file.read_bytes())["mcp"]["servers"]["greenware"]
        assert config == {"type": "local", "command": [sys.executable, "-m", "greenware", "mcp", "--workspace", str(root)],
                          "protocol": "legacy", "codemode": False}
        assert maintain(path=str(root)).ok


def test_opencode_preserves_and_reports_an_intentionally_disabled_server(tmp_path):
    root = tmp_path / "project"
    greenware.init(path=str(root), harness="opencode")
    file = root / "opencode.json"
    cfg = json.loads(file.read_bytes())
    cfg["mcp"]["servers"]["greenware"]["disabled"] = True
    file.write_text(json.dumps(cfg))
    before = file.read_bytes()
    result = maintain(path=str(root), action="upgrade")
    assert not result.ok and "opencode.json" in result.kept
    assert file.read_bytes() == before


def test_commands_report_work_and_deliver_a_stamped_game_copy(workspace):
    project = workspace / "modeling"
    greenware.init(path=str(project), harness="opencode")
    (project / "programs/.gitkeep").unlink()
    assert not cli("workspace", "--path", str(project), expected=2)["ok"]
    assert cli("workspace", "--path", str(project), "--action", "repair")["ok"]
    model = greenware.build(program="programs/box.gw.py")
    bundle = Path(model.bundle)
    before = snapshot(bundle)
    results = cli("stamp", "--bundle", str(bundle), "--out", "finish", "--runtime")
    dest = Path("finish")
    receipt = json.loads((dest / "stamp.json").read_bytes())
    from datetime import datetime
    assert datetime.fromisoformat(receipt["created"]).utcoffset().total_seconds() == 0
    assert receipt["version"] == greenware.__version__
    assert len(receipt["implementation"]) == 64
    assert receipt["fingerprint"] == model.fingerprint and receipt["source"] == model.source
    assert receipt["files"] == snapshot(dest / "bundle")
    assert results["bundle_generation"] == receipt["bundle_generation"]
    assert not list(dest.rglob("*.py"))
    stamped = snapshot(dest)
    assert cli("stamp", "--bundle", str(bundle), "--out", "finish", expected=2)["error"]["code"] == "DESTINATION_EXISTS"
    assert snapshot(dest) == stamped and snapshot(bundle) == before
    with pytest.raises(GreenwareError):
        stamp(bundle=str(bundle), out=str(bundle / "child"))
    assert snapshot(bundle) == before


def test_scene_copy_has_one_stamp_for_every_asset(workspace):
    (workspace / "programs/pair.scene.gw.py").write_text(
        'from greenware import Scene\ndef build(p):\n    s=Scene("pair")\n'
        '    a=s.asset("box.gw.py")\n    s.place(a,key="a")\n'
        '    s.place(a,key="b",at=(3,0,0))\n    return s\n')
    scene = greenware.build(program="programs/pair.scene.gw.py")
    result = stamp(bundle=scene.bundle, out="session")
    assert result.fingerprint == scene.fingerprint
    receipt = json.loads(Path("session/stamp.json").read_bytes())
    assert receipt["files"] == snapshot(Path("session/bundle"))
    assert "assets/box/box.glb" in receipt["files"]
    assert greenware.check(bundle=result.bundle).ok


def test_failed_stamp_never_publishes_a_partial_copy(workspace, monkeypatch):
    box = greenware.build(program="programs/box.gw.py")
    old = Path.write_bytes

    def no_room(self, data):
        if self.name == "stamp.json":
            raise OSError("simulate a full disk")
        return old(self, data)

    monkeypatch.setattr(Path, "write_bytes", no_room)
    with pytest.raises(GreenwareError):
        stamp(bundle=box.bundle, out="partial")
    assert not Path("partial").exists()


@pytest.mark.parametrize("custom", ["comment", "other-python"])
def test_legacy_launcher_ownership_survives_a_move(tmp_path, custom):
    old = tmp_path / "legacy"
    greenware.init(path=str(old), harness="codex")
    marker = old / ".greenware/workspace.json"
    record = json.loads(marker.read_bytes())
    record.pop("setup")
    marker.write_text(json.dumps(record))
    config = old / ".codex/config.toml"
    mine = config.read_bytes()
    if custom == "comment":
        mine += b"# Owner note\n"
    else:
        mine = mine.replace(json.dumps(sys.executable).encode(), b'"custom-python"')
    config.write_bytes(mine)
    newer = tmp_path / "new"
    old.rename(newer)
    for action in ("check", "repair", "upgrade", "check"):
        report = maintain(path=str(newer), action=action)
        assert ".codex/config.toml" in report.kept and not report.ok
        assert (newer / ".codex/config.toml").read_bytes() == mine


def test_an_existing_owner_guide_gains_no_pointer(tmp_path):
    (tmp_path / "AGENTS.md").write_text("The local instructions stay private")
    original = greenware.init(path=str(tmp_path), harness="claude-code")
    assert "CLAUDE.md" not in original.files
    before = snapshot(tmp_path)
    for action in ("check", "repair", "upgrade"):
        report = maintain(path=str(tmp_path), action=action)
        assert report.ok and not report.missing
        assert not (tmp_path / "CLAUDE.md").exists()
    assert snapshot(tmp_path) == before


def test_no_silent_fallback_to_the_placeholder_or_a_missing_wheel(tmp_path, monkeypatch):
    from greenware.ops import init
    import greenware.workspace as care

    local = tmp_path / "greenware.whl"
    local.write_bytes(b"local")
    monkeypatch.setattr(init, "_greenware_source", lambda: ("greenware", local))
    monkeypatch.setattr(care, "_greenware_source", init._greenware_source)
    root = tmp_path / "project"
    greenware.init(path=str(root))
    saved = (root / "pyproject.toml").read_bytes()
    assert maintain(path=str(root)).ok
    local.unlink()
    assert not maintain(path=str(root)).ok
    monkeypatch.setattr(care, "_greenware_source", lambda: ("greenware==0.0.0", None))
    report = maintain(path=str(root), action="upgrade")
    assert not report.ok and report.issues
    assert (root / "pyproject.toml").read_bytes() == saved


def test_stamp_keeps_the_actual_builder_and_rejects_a_stale_recipe(workspace, monkeypatch):
    from greenware.run import recipe

    monkeypatch.setattr(recipe, "_compiler_digest", lambda: "a" * 64)
    made = greenware.build(program="programs/box.gw.py")
    monkeypatch.setattr(recipe, "_compiler_digest", lambda: "b" * 64)
    stamped = stamp(bundle=made.bundle, out="hand-off")
    detail = json.loads(Path(stamped.receipt).read_bytes())
    assert detail["implementation"] == "b" * 64
    assert detail["built_with"][made.source]["implementation"] == "a" * 64

    folder = Path(made.bundle)
    source = folder / "box.recipe.json"
    data = json.loads(source.read_bytes())
    data["toolchain"]["greenware"] = "9.9"
    source.write_text(json.dumps(data))
    index = folder / "box.files.json"
    files = json.loads(index.read_bytes())
    files["files"][source.name] = digest(source)
    index.write_text(json.dumps(files))
    with pytest.raises(GreenwareError) as refusal:
        stamp(bundle=made.bundle, out="bad")
    assert refusal.value.code == "BAD_BUNDLE"
    assert not Path("bad").exists()


@pytest.mark.parametrize(("field", "value"), [("protocol", "other"), ("codemode", True), ("codemode", None)])
def test_opencode_reports_edited_direct_tool_settings_without_rewriting_them(tmp_path, field, value):
    root = tmp_path / "modeling"
    greenware.init(path=str(root), harness="opencode")
    file = root / "opencode.json"
    config = json.loads(file.read_bytes())
    entry = config["mcp"]["servers"]["greenware"]
    if value is None:
        del entry[field]
    else:
        entry[field] = value
    file.write_text(json.dumps(config))
    before = file.read_bytes()
    for action in ("check", "upgrade"):
        result = maintain(path=str(root), action=action)
        assert not result.ok and file.name in result.kept
        assert any("protocol" in issue and "codemode" in issue for issue in result.issues)
        assert file.read_bytes() == before


def test_opencode_preserves_unrelated_servers_when_the_greenware_entry_is_current(tmp_path):
    root = tmp_path / "modeling"
    greenware.init(path=str(root), harness="opencode")
    file = root / "opencode.json"
    config = json.loads(file.read_bytes())
    config["mcp"]["servers"]["project"] = {"type": "local", "command": ["project-tools"]}
    file.write_text(json.dumps(config))
    before = file.read_bytes()
    result = maintain(path=str(root), action="upgrade")
    assert result.ok and file.name in result.kept and file.read_bytes() == before
