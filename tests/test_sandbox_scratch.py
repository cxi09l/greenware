"""Restricted Windows sessions must be able to write and clean up their own scratch."""
from pathlib import Path

import pytest

from greenware import scratch


@pytest.mark.parametrize("restricted", [False, True])
@pytest.mark.parametrize("local", [False, True])
def test_scratch_parent_and_cleanup(tmp_path, monkeypatch, restricted, local):
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: restricted)
    monkeypatch.setattr(scratch.tempfile, "tempdir", str(tmp_path))
    target = tmp_path / "out"
    target.mkdir()
    parent = target if local else None
    (tmp_path / ".greenware").mkdir()
    (tmp_path / ".greenware/workspace.json").write_text("{}")
    if restricted:
        def denied(*args, **kwargs):
            pytest.fail("owner-only temp directory would deny the restricted token")
        monkeypatch.setattr(scratch.tempfile, "TemporaryDirectory", denied)
    with pytest.raises(RuntimeError, match="stop"):
        with scratch.scratch_directory("gw-run-", parent=parent, program=None if local else target / "model.gw.py") as directory:
            assert directory.parent == (parent or tmp_path)
            (directory / "params.json").write_text("{}")
            raise RuntimeError("stop")
    assert not directory.exists()


def test_scratch_does_not_reuse_or_remove_existing_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    fixed = scratch.uuid.uuid4()
    monkeypatch.setattr(scratch.uuid, "uuid4", lambda: fixed)
    with scratch.scratch_directory(".gw-stage-", parent=tmp_path) as first:
        marker = Path(first, "existing")
        marker.write_bytes(b"intact")
        with pytest.raises(FileExistsError):
            with scratch.scratch_directory(".gw-stage-", parent=tmp_path):
                pytest.fail("reused an existing directory")
        assert marker.read_bytes() == b"intact"


def test_restricted_loose_source_keeps_private_temporary_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    monkeypatch.setattr(scratch.tempfile, "tempdir", str(tmp_path))
    owner = tmp_path / "private"
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(owner / "built.txt"))
    program = tmp_path / "source" / "model.gw.py"
    program.parent.mkdir()
    with scratch.scratch_directory("gw-run-", program=program) as folder:
        assert folder.resolve().is_relative_to(owner.resolve())
        assert not folder.resolve().is_relative_to(program.parent.resolve())
        (folder / "params.json").write_text("{}")
        with scratch.scratch_directory("gw-run-", program=program) as other:
            assert other.resolve().is_relative_to(owner.resolve())
            assert other != folder
        assert not other.exists()
        assert (folder / "params.json").read_text() == "{}"
    assert not folder.exists()
