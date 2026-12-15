"""A refused native receipt leaves diagnostics; successful matrix pictures have checkable hashes."""
import hashlib
import json
from pathlib import Path
import subprocess

import pytest

import greenware
from greenware.matrix import run, three
from helpers.three_ways import cli, mcp, sdk
from test_matrix_failure_recovery import native_readback, valid_browser
from test_matrix_same_bundle import stand_in


@pytest.mark.parametrize("saved", [False, True], ids=["editor_failed", "reopen_failed"])
def test_unverified_unreal_map_cannot_survive_a_failed_run(tmp_path, saved):
    folder = tmp_path / "unreal"
    folder.mkdir()
    with run.report_workspace(folder) as work:
        (work / "unreal-scene-map.json").write_bytes(b"verified")
    assert (folder / "unreal-scene-map.json").read_bytes() == b"verified"
    (folder / "map.json").write_bytes(b"unrelated")
    with pytest.raises(OSError, match="editor failed"), run.report_workspace(folder) as work:
        if saved:
            (work / "unreal-scene-map.json").write_bytes(b"unverified")
        (work / "error.txt").write_bytes(b"diagnostic")
        raise OSError("editor failed")
    assert not (folder / "unreal-scene-map.json").exists()
    assert (folder / "map.json").read_bytes() == b"unrelated"
    assert (folder / "error.txt").read_bytes() == b"diagnostic"


def test_invalid_native_report_removes_results_and_stale_scratch(workspace, monkeypatch):
    bundle = greenware.build("programs/box.gw.py").bundle
    monkeypatch.setattr(run, "engine_path", lambda engine: Path(engine))
    monkeypatch.setattr(three, "run_three", valid_browser)

    def native(cmd, **kwargs):
        out = native_readback("blender", cmd, kwargs)
        path = out / "receipt.json"
        receipt = json.loads(path.read_bytes())
        receipt["levels"] = [None]
        path.write_text(json.dumps(receipt), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "editor finished", "")

    monkeypatch.setattr(run.subprocess, "run", native)
    out = Path(bundle) / "matrix" / "blender"
    stale = out / ".run-leftover"
    stale.mkdir(parents=True)
    (stale / run._SCRATCH_MARK).write_bytes(b"matrix run 1")
    (stale / "partial.png").write_bytes(b"partial")
    unrelated = out / ".run-not-owned"
    unrelated.mkdir()
    previous = out / "plain.png"
    previous.write_bytes(b"previous")
    result = greenware.matrix(bundle, ["blender", "three"])
    failed, other = result.engines
    assert failed.error["code"] == "ENGINE_FAILED" and "invalid receipt" in failed.error["message"]
    assert other.ok and not result.ok
    assert not stale.exists() and unrelated.is_dir()
    assert not any((out / name).exists() for name in ("picture.png", "receipt.json", "plain.png"))
    assert "Invalid native receipt" in (out / "log.txt").read_text(encoding="utf-8")
    assert result.sheet_sha256 == hashlib.sha256(Path(result.sheet).read_bytes()).hexdigest()


@pytest.mark.parametrize("held", ["picture.png", "receipt.json"])
def test_reader_denial_names_the_matrix_file(workspace, monkeypatch, held):
    from greenware.bundle import storage

    bundle = greenware.build("programs/box.gw.py").bundle
    monkeypatch.setattr(run, "engine_path", lambda engine: Path(engine))
    monkeypatch.setattr(three, "run_three", valid_browser)
    out = Path(bundle).resolve() / "matrix" / "three"
    out.mkdir(parents=True)
    (out / held).write_bytes(b"held original")
    original = storage._replace
    unlink = Path.unlink

    def viewer_holds_original(path, *args, **kwargs):
        if path == out / held:
            raise PermissionError(path)
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", viewer_holds_original)

    def viewer_holds_picture(source, destination):
        if destination == out / held:
            raise PermissionError(destination)
        original(source, destination)

    monkeypatch.setattr(storage, "_replace", viewer_holds_picture)
    result = greenware.matrix(bundle, ["three"])
    error = result.engines[0].error
    assert not result.ok and error["code"] == "ENGINE_FAILED"
    assert held in error["message"] and "close" in error["next"]
    assert (out / held).read_bytes() == b"held original"
    assert not any((out / name).exists() for name in ("receipt.json", "picture.png", "plain.png") if name != held)
    assert not (out / ".receipt.json.partial").exists()

@pytest.mark.parametrize("stand_in", [0.0], indirect=True)
def test_contact_sheet_hash_matches_the_published_bytes_on_every_route(stand_in, monkeypatch, tmp_path):
    monkeypatch.setenv("GREENWARE_GODOT", str(tmp_path / "missing-godot"))
    for call in (sdk, cli, mcp):
        answer = call("matrix", bundle=stand_in.bundle, engines=["blender", "godot"])
        good, missing = answer["engines"]
        assert good["ok"] and missing["error"]["code"] == "ENGINE_NOT_FOUND"
        assert answer["sheet_sha256"] == hashlib.sha256(Path(answer["sheet"]).read_bytes()).hexdigest()


def test_contact_sheet_replacement_denial_names_destination(workspace, monkeypatch, tmp_path):
    from greenware.bundle import storage

    bundle = greenware.build("programs/box.gw.py").bundle
    monkeypatch.setattr(run, "engine_path", lambda engine: tmp_path / f"missing-{engine}")
    monkeypatch.setattr(three, "run_three", valid_browser)
    target = Path(bundle).resolve() / "matrix" / "matrix.png"
    replace = storage._replace

    def deny_sheet(source, destination):
        if destination.resolve() == target:
            raise PermissionError(destination)
        return replace(source, destination)

    monkeypatch.setattr(storage, "_replace", deny_sheet)
    result = greenware.matrix(bundle, ["three", "godot"])
    assert not result.ok and not result.sheet and not result.sheet_sha256
    assert "matrix.png" in result.sheet_error and "Close" in result.sheet_error
    assert result.engines[0].ok and Path(result.engines[0].picture).is_file()
