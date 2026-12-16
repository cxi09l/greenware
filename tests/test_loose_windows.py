"""A restricted runner must never inherit permissions from a received directory."""
from pathlib import Path

import pytest

from greenware import scratch
from greenware.errors import GreenwareError
from helpers.three_ways import sdk


def test_restricted_build_and_check_of_a_loose_file(tmp_path, monkeypatch):
    owner = tmp_path / "private"
    source = tmp_path / "source"
    source.mkdir()
    monkeypatch.chdir(source)
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(owner / "built.txt"))
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    program = Path("dial.gw.py")
    program.write_text(
        'from greenware import Asset, box\n'
        'def build(p):\n'
        '    a = Asset("dial")\n'
        '    a.part(box(.3, .2, .1), group="dial", material="wood")\n'
        '    return a\n', encoding="utf8")
    before = program.read_bytes()
    build = sdk("build", program=str(program))
    assert "bundle" in build, build
    checked = sdk("check", bundle=build["bundle"])
    assert checked.get("ok"), checked
    assert before == program.read_bytes()
    assert not list(tmp_path.rglob("gw-run-*"))
    assert not list(tmp_path.rglob("gw-check-*"))


@pytest.mark.parametrize("location", ["blocked", "inside", "relative"])
def test_loose_scratch_rejects_invalid_state(tmp_path, monkeypatch, location):
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    source = tmp_path / "source"
    source.mkdir()
    blocked = tmp_path / "file"
    blocked.write_bytes(b"keep")
    state = {"blocked": blocked, "inside": source / "state", "relative": Path("state")}[location]
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(state / "built.txt"))
    with pytest.raises(GreenwareError) as error:
        with scratch.scratch_directory("gw-run-", program=source / "object.gw.py"):
            pytest.fail("used invalid state")
    assert error.value.code == "WORKSPACE_WRITE_FAILED"
    assert "private" in error.value.next
    assert not list(source.iterdir())
    assert blocked.read_bytes() == b"keep"


def test_loose_scratch_cleans_up_after_program_error(tmp_path, monkeypatch):
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(tmp_path / "private/built.txt"))
    with pytest.raises(PermissionError, match="program error"):
        with scratch.scratch_directory("gw-run-", program=tmp_path / "source/object.gw.py") as folder:
            (folder / "data").write_bytes(b"bytes")
            raise PermissionError("program error")
    assert not folder.exists()


def test_loose_scratch_cannot_be_a_sibling_of_the_program(tmp_path, monkeypatch):
    owner = tmp_path / "private"
    source = owner / "scratch"
    source.mkdir(parents=True)
    program = source / "model.gw.py"
    program.write_bytes(b"preserved")
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(owner / "built.txt"))
    with pytest.raises(GreenwareError) as error:
        with scratch.scratch_directory("gw-run-", program=program):
            pytest.fail("created a run directory beside the source")
    assert error.value.code == "WORKSPACE_WRITE_FAILED"
    assert list(source.iterdir()) == [program]
    assert program.read_bytes() == b"preserved"


@pytest.mark.parametrize("filename", ["scratch", "Scratch"])
def test_loose_scratch_leaves_the_record_filename_available(tmp_path, monkeypatch, filename):
    record = tmp_path / "private" / filename
    monkeypatch.setattr(scratch, "_restricted_windows_process", lambda: True)
    monkeypatch.setenv("GREENWARE_BUILT_LIST", str(record))
    with scratch.scratch_directory("gw-run-", program=tmp_path / "source/object.gw.py") as folder:
        assert folder.is_relative_to(record.parent)
        assert folder.parent.name.casefold() != filename.casefold()
        assert not record.exists()
        record.write_bytes(b"record")
    assert not folder.exists()
    assert record.read_bytes() == b"record"
