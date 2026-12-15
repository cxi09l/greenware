"""A normal pip install needs no local copy of the distribution."""
import pytest

import greenware
import greenware.workspace as care
from greenware.ops import init, trust


def install(monkeypatch, path=None):
    def source():
        return ("greenware", path) if path else (f"greenware=={greenware.__version__}", None)

    monkeypatch.setattr(init, "_greenware_source", source)
    monkeypatch.setattr(care, "_greenware_source", source)


@pytest.mark.parametrize("harness", [None, "opencode", "claude-code", "antigravity"])
def test_index_install_keeps_its_own_project(tmp_path, monkeypatch, harness):
    install(monkeypatch)
    root = tmp_path / "studio"
    greenware.init(path=str(root), harness=harness, skills=True, targets=["three"])
    project = root / "pyproject.toml"
    saved = project.read_bytes()
    assert f"greenware[three]=={greenware.__version__}".encode() in saved
    for action in ("check", "repair", "upgrade"):
        report = care.maintain(path=str(root), action=action)
        assert report.ok and not report.changed
    project.unlink()
    assert care.maintain(path=str(root), action="repair").ok
    assert project.read_bytes() == saved
    project.write_bytes(saved + b"\n# owner\n")
    report = care.maintain(path=str(root), action="upgrade")
    assert report.ok and "pyproject.toml" in report.kept
    assert project.read_bytes().endswith(b"# owner\n")


def test_index_does_not_replace_a_local_source(tmp_path, monkeypatch):
    old = tmp_path / "old.whl"
    old.touch()
    install(monkeypatch, old)
    root = tmp_path / "studio"
    greenware.init(path=str(root))
    project = root / "pyproject.toml"
    saved = project.read_bytes()
    install(monkeypatch)
    assert not care.maintain(path=str(root), action="upgrade").ok
    old.unlink()
    assert not care.maintain(path=str(root), action="upgrade").ok
    assert project.read_bytes() == saved
    new = tmp_path / "new.whl"
    new.touch()
    install(monkeypatch, new)
    assert care.maintain(path=str(root), action="upgrade").ok
    assert b"new.whl" in project.read_bytes()


def test_no_durable_proof_warns_and_still_refuses_in_next_process(tmp_path, monkeypatch):
    blocked = tmp_path / "file"
    blocked.touch()
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(blocked / "built.txt"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(trust, "_built", set())
    digest = "a" * 64
    warning, = trust.remember(digest)
    assert "local build record" in warning
    trust._built.clear()
    assert not trust._built_here(digest)
