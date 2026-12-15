"""Exercise the matrix at its native process and browser boundaries using retained box readbacks."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

import greenware
from conftest import ROOT
from greenware.matrix import contact, run, three
from helpers.stand_in import native_paths, vouch


EVIDENCE = {
    "blender": ROOT / "tests/fixtures/box_readbacks/blender",
    "unreal": ROOT / "tests/fixtures/box_readbacks/unreal",
    "unity": ROOT / "tests/fixtures/box_readbacks/unity",
    "three": ROOT / "tests/fixtures/box_readbacks/three",
}


def write_readback(engine, out, bundle):
    """Give the real comparator the same files the native engine produced for this fixture, with the GLB files
    the engine loaded from `bundle`, as a real importer reports them."""
    source = EVIDENCE[engine] / f"box.{engine}"
    shutil.copyfile(Path(f"{source}.receipt.json"), out / "receipt.json")
    vouch(out / "receipt.json", bundle)
    shutil.copyfile(Path(f"{source}.png"), out / "picture.png")
    if engine == "three":
        shutil.copyfile(Path(f"{source}.plain.png"), out / "plain.png")


def native_readback(engine, cmd, kwargs):
    """A stand-in engine writes where its command tells it to, as the real one does."""
    bundle, out = native_paths(cmd, kwargs.get("env"))
    write_readback(engine, out, bundle)
    return out


@pytest.fixture
def box(workspace, monkeypatch):
    built = greenware.build("programs/box.gw.py")
    monkeypatch.setattr(run, "engine_path", lambda engine: Path(engine))
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(workspace / "engine-projects"))
    return built


def valid_browser(exe, bundle, out, root, log):
    write_readback("three", out, bundle)


def check_mixed_result(result, engine, survivor):
    assert not result.ok
    failed, passed = result.engines
    assert not failed.ok and failed.engine == engine
    assert failed.error and failed.error["code"] == "ENGINE_FAILED", failed
    assert not failed.picture
    assert passed.ok and passed.engine == survivor and passed.error is None, passed
    assert json.loads(Path(passed.receipt).read_text(encoding="utf-8"))["bundle_generation"] == result.bundle_generation
    for path in (passed.picture, result.sheet):
        with Image.open(path, formats=["PNG"]) as image:
            image.load()
    return failed


@pytest.mark.parametrize(("engine", "stage"), [
    ("blender", "import"), ("unreal", "import"), ("unity", "import"), ("unity", "create"),
])
def test_nonzero_process_status_fails_even_with_native_outputs(box, monkeypatch, engine, stage):
    out = Path(box.bundle).resolve() / "matrix" / engine
    stages = []

    def editor(cmd, **kwargs):
        if "-createProject" in cmd:
            stages.append("create")
            project = Path(cmd[cmd.index("-createProject") + 1])
            (project / "ProjectSettings").mkdir(parents=True)
            (project / "Packages").mkdir()
            (project / "Packages/manifest.json").write_text("{}", encoding="utf-8")
        else:
            stages.append("import")
            native_readback(engine, cmd, kwargs)
        code = 17 if stages[-1] == stage else 0
        return subprocess.CompletedProcess(cmd, code, "native output", "")

    monkeypatch.setattr(run.subprocess, "run", editor)
    monkeypatch.setattr(three, "run_three", valid_browser)
    failed = check_mixed_result(greenware.matrix(box.bundle, [engine, "three"]), engine, "three")
    assert "17" in failed.error["message"]
    assert stages == (["create", "import"] if engine == "unity" and stage == "import" else [stage])
    assert "native output" in (out / "log.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("damage", [
    "missing picture", "invalid PNG", "truncated JSON", "JSON array", "nested level",
    "wrong engine", "wrong receipt version", "missing engine version", "missing asset", "nonfinite value",
    "importer error",
])
def test_bad_native_output_is_an_engine_error_and_the_next_engine_still_runs(box, monkeypatch, damage):
    out = Path(box.bundle).resolve() / "matrix/blender"
    # A previous successful run cannot supply the missing or corrupt evidence for this run.
    out.mkdir(parents=True)
    write_readback("blender", out, box.bundle)

    def editor(cmd, **kwargs):
        native = native_readback("blender", cmd, kwargs)
        path = native / "receipt.json"
        if damage == "missing picture":
            (native / "picture.png").unlink()
        elif damage == "invalid PNG":
            (native / "picture.png").write_bytes(b"not a PNG")
        elif damage == "truncated JSON":
            path.write_text('{"asset":', encoding="utf-8")
        elif damage == "JSON array":
            path.write_text("[]", encoding="utf-8")
        elif damage == "importer error":
            (native / "error.txt").write_text("native importer failed after capture", encoding="utf-8")
        else:
            receipt = json.loads(path.read_text(encoding="utf-8"))
            if damage == "nested level":
                receipt["levels"] = [None]
            elif damage == "wrong engine":
                receipt["engine"] = "unity"
            elif damage == "wrong receipt version":
                receipt["receipt"] = "receipt-99"
            elif damage == "missing engine version":
                del receipt["engine_version"]
            elif damage == "missing asset":
                del receipt["asset"]
            elif damage == "nonfinite value":
                receipt["bounds"]["min"][0] = float("nan")
            path.write_text(json.dumps(receipt), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "editor finished", "")

    monkeypatch.setattr(run.subprocess, "run", editor)
    monkeypatch.setattr(three, "run_three", valid_browser)
    check_mixed_result(greenware.matrix(box.bundle, ["blender", "three"]), "blender", "three")
    if damage == "importer error":
        assert "native importer failed after capture" in (out / "log.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("damage", ["missing plain picture", "browser exception after capture"])
def test_failed_browser_capture_preserves_the_following_native_result(box, monkeypatch, damage):
    folder = Path(box.bundle).resolve() / "matrix"
    out = folder / "three"
    out.mkdir(parents=True)
    write_readback("three", out, box.bundle)

    def browser(exe, bundle, out, root, log):
        if damage == "missing plain picture":
            # The browser writes a normal native receipt and styled picture, but the second capture fails.
            shutil.copyfile(EVIDENCE["three"] / "box.three.receipt.json", out / "receipt.json")
            shutil.copyfile(EVIDENCE["three"] / "box.three.png", out / "picture.png")
        else:
            write_readback("three", out, bundle)
            raise RuntimeError("browser closed after capture")

    def blender(cmd, **kwargs):
        native_readback("blender", cmd, kwargs)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(three, "run_three", browser)
    monkeypatch.setattr(run.subprocess, "run", blender)
    check_mixed_result(greenware.matrix(box.bundle, ["three", "blender"]), "three", "blender")
    if damage == "browser exception after capture":
        assert "browser closed after capture" in (out / "log.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("sheet_error", [None, OSError, ValueError], ids=["success", "sheet-write-error", "sheet-decode-error"])
def test_each_requested_engine_runs_once_and_results_survive_a_sheet_failure(box, monkeypatch, sheet_error):
    folder = Path(box.bundle) / "matrix"
    visited = []

    def browser(exe, bundle, out, root, log):
        visited.append("three")
        write_readback("three", out, bundle)

    def blender(cmd, **kwargs):
        visited.append("blender")
        native_readback("blender", cmd, kwargs)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def failed_sheet(items, out):
        out.write_bytes(b"incomplete image")
        raise sheet_error("could not finish the PNG")

    monkeypatch.setattr(three, "run_three", browser)
    monkeypatch.setattr(run.subprocess, "run", blender)
    if sheet_error:
        monkeypatch.setattr(contact, "contact_sheet", failed_sheet)
    result = greenware.matrix(box.bundle, ["three", "blender", "three"])
    assert visited == ["three", "blender"]
    assert [r.engine for r in result.engines] == visited and all(r.ok for r in result.engines)
    if sheet_error:
        assert not result.ok and not result.sheet and result.sheet_error
        assert result.pictures == [r.picture for r in result.engines]
        assert all(Path(path).is_file() for path in result.pictures)
        assert not (folder / "matrix.png").exists()
    else:
        assert result.ok and not result.sheet_error and result.pictures == [result.sheet]
        with Image.open(result.sheet, formats=["PNG"]) as image:
            image.load()


def test_native_decoder_failure_keeps_the_next_engine(box, monkeypatch):
    folder = Path(box.bundle) / "matrix"
    original_loads = json.loads

    def decode(data, **kwargs):
        if data == "interrupted nesting":
            raise RecursionError("decoder nesting limit")
        return original_loads(data, **kwargs)

    def blender(cmd, **kwargs):
        (native_paths(cmd)[1] / "receipt.json").write_text("interrupted nesting", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(json, "loads", decode)
    monkeypatch.setattr(run.subprocess, "run", blender)
    monkeypatch.setattr(three, "run_three", valid_browser)
    check_mixed_result(greenware.matrix(box.bundle, ["blender", "three"]), "blender", "three")
