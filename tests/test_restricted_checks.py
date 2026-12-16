"""Exercise the real rebuild and rollback paths, including the nested runner."""
import tempfile
from pathlib import Path

import pytest

from greenware import scratch
from helpers.three_ways import sdk
from test_trust_gate import home, received


def restrict(monkeypatch):
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    original = tempfile.TemporaryDirectory.__init__

    def guard(self, *args, **kwargs):
        if kwargs.get("prefix") in ("gw-run-", "gw-check-", ".gw-edit-"):
            raise PermissionError("owner-only temporary directory denied to restricted token")
        original(self, *args, **kwargs)

    monkeypatch.setattr(tempfile.TemporaryDirectory, "__init__", guard)


@pytest.fixture
def client(tmp_path, monkeypatch):
    owner = tmp_path / "owner"
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(owner / "built.txt"))
    project = tmp_path / "studio"
    assert "error" not in sdk("init", path=str(project))
    monkeypatch.chdir(project)
    (project / "programs/dial.gw.py").write_text(
        'from greenware import Asset, box\n'
        'def build(p):\n'
        '    a = Asset("dial")\n'
        '    a.part(box(.3, .4, .2), group="body", material="wood")\n'
        '    return a\n', encoding="utf8")
    (project / "programs/display.scene.gw.py").write_text(
        'from greenware import Scene\n'
        'def build(p):\n'
        '    s = Scene("display")\n'
        '    s.place(s.asset("dial.gw.py"), key="gauge", at=(0, 0, 0))\n'
        '    return s\n', encoding="utf8")
    return owner


@pytest.mark.parametrize("name", ["dial", "display.scene"])
def test_restricted_check_rebuilds_verified_snapshot(client, name, monkeypatch):
    result = sdk("build", program=f"programs/{name}.gw.py")
    assert "error" not in result, result
    restrict(monkeypatch)
    checked = sdk("check", bundle=result["bundle"])
    assert checked.get("ok"), checked
    for root in (client, Path.cwd()):
        assert not list(root.rglob("gw-check-*"))
        assert not list(root.rglob("gw-run-*"))


def test_restricted_check_keeps_foreign_code_untrusted(received, monkeypatch):
    from greenware.bundle.storage import path_lock

    bundle, marker = received
    (bundle.parent / ".greenware").mkdir()
    (bundle.parent / ".greenware/workspace.json").write_text("{}")
    # The bundle lock always retains its parent folders after releasing the file.
    with path_lock(bundle, "bundle"):
        pass
    restrict(monkeypatch)
    before = set(bundle.parent.rglob("*"))
    result = sdk("check", bundle=str(bundle))
    assert result["error"]["code"] == "UNTRUSTED_PROGRAM", result
    assert not marker.exists()
    assert set(bundle.parent.rglob("*")) == before


def test_restricted_edit_restores_the_original_bytes_on_failure(client, monkeypatch):
    program = "programs/dial.gw.py"
    source = Path(program).read_bytes()
    first = sdk("build", program=program)
    restrict(monkeypatch)
    failed = sdk("edit", program=program, base=first["source"],
                 replacements=[{"old": "return a", "new": "raise ValueError('broken dial')"}])
    assert "The edit was not kept" in failed["error"]["message"], failed
    assert Path(program).read_bytes() == source
    assert not list(Path("programs").glob(".gw-edit-*"))
    changed = sdk("edit", program=program, base=first["source"],
                  replacements=[{"old": "box(.3,", "new": "box(.5,"}])
    assert changed["source"] != first["source"], changed
    assert sdk("check", bundle=changed["bundle"])["ok"]


def test_restricted_snapshot_scope_does_not_extend_to_other_programs(client, monkeypatch):
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    loose = client.parent / "other/model.gw.py"
    loose.parent.mkdir()
    with scratch.restricted_check_directory() as snapshot:
        assert snapshot.parent == client.resolve()
        with scratch.scratch_directory("gw-run-", program=snapshot / "parts/model.gw.py") as runner:
            assert runner.parent == client.resolve()
        with scratch.scratch_directory("gw-run-", program=loose) as unrelated:
            assert unrelated.parent != client.resolve()
    assert not snapshot.exists()
    with scratch.scratch_directory("gw-run-", program=snapshot / "old.gw.py") as later:
        assert later.parent != client.resolve()


def test_unwritable_owner_storage_returns_a_useful_error(client, monkeypatch):
    first = sdk("build", program="programs/dial.gw.py")
    blocked = client / "file"
    blocked.write_bytes(b"original")
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(blocked / "built.txt"))
    restrict(monkeypatch)
    error = sdk("check", bundle=first["bundle"])["error"]
    assert error["code"] == "WORKSPACE_WRITE_FAILED"
    assert "private" in error["next"]
    assert blocked.read_bytes() == b"original"
