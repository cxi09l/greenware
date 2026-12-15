"""A renamed preview cannot replace a good placement, even when bypassing matrix."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from engines.common import keep
from engines.test_failed_bundle_engines import _bundles, _refusal, MISSED
from greenware.matrix.engines import engine_path

pytestmark = [pytest.mark.engine, pytest.mark.cold_editors]
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
IMPORTERS = ROOT / "importers"


def _make(workspace: Path) -> Path:
    failed, good = _bundles(workspace)
    cases = workspace / "cases"
    shutil.copytree(good, cases / "ready")
    shutil.copytree(workspace / "overfull", cases / "overfull")
    shutil.copytree(failed, cases / "renamed")
    broken = shutil.copytree(failed, cases / "broken") / "gate.gw.json"
    side = json.loads(broken.read_bytes())
    side["failed"] = None  # the presence of the key matters, including values that test false
    broken.write_text(json.dumps(side), encoding="utf-8")
    return cases


def _checked(engine: str, result: dict) -> None:
    assert result["ready"] and result["again"] and result["preserved"], result
    assert result["renamed_loads"] == result["broken_loads"] == 0, result
    _refusal(result["renamed"])
    assert result["broken"].startswith("BAD_BUNDLE:"), result
    assert result["overfull_loads"] == 0, result
    assert result["overfull"].startswith("BAD_BUNDLE: no usable value channel for spare"), result
    keep("MS-14", {f"{engine}-direct-refusal.json": result})


@pytest.mark.three
def test_three_refuses_before_requesting_a_glb(workspace):
    from playwright.sync_api import sync_playwright
    from greenware.matrix.three import serve

    cases = _make(workspace)
    server, port = serve({"/cases/": cases, "/test/": HERE, "/importers/": IMPORTERS,
                          "/node_modules/": ROOT / "node_modules"})
    try:
        with sync_playwright() as pw:
            page = pw.chromium.launch(executable_path=str(engine_path("three")),
                                      headless=os.environ.get("GREENWARE_BROWSER_HEADED") != "1").new_page()
            asked = []
            page.on("request", lambda r: asked.append(r.url))
            page.goto(f"http://127.0.0.1:{port}/test/three_failed_bundle.html")
            page.wait_for_function("window.result !== undefined")
            result = page.evaluate("window.result")
            assert "error" not in result, result
            for case in ["renamed", "broken", "overfull"]:
                result[case + "_loads"] = sum(f"/cases/{case}/" in u and u.endswith(".glb") for u in asked)
            assert any("/ready/gate.glb" in u for u in asked), asked
    finally:
        server.shutdown()
        server.server_close()
    _checked("three", result)


@pytest.mark.godot
def test_godot_refuses_before_adding_a_node(workspace):
    cases = _make(workspace)
    project = shutil.copytree(IMPORTERS / "greenware-godot", workspace / "godot")
    shutil.copy(HERE / "godot_failed_bundle.gd", project)
    (project / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="preview"\n')
    out = workspace / "result.json"
    p = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project), "--script",
                        "res://godot_failed_bundle.gd", "--", str(cases), str(out)],
                       capture_output=True, text=True, timeout=300)
    log = p.stdout + p.stderr
    assert p.returncode == 0 and out.is_file() and "SCRIPT ERROR" not in log, log
    result = json.loads(out.read_bytes())
    assert MISSED in log, log
    for case, prefix in [("renamed", "FAILED_BUNDLE:"), ("broken", "BAD_BUNDLE: damaged"),
                         ("overfull", "BAD_BUNDLE: no usable value channel for spare")]:
        assert result[case + "_refused"], result
        line = next(t for t in log.splitlines() if prefix in t)
        result[case] = line[line.index(prefix):]
    _checked("godot", result)


@pytest.mark.unity
def test_unity_refuses_before_creating_a_game_object(workspace, monkeypatch):
    from greenware.matrix.run import Runner, _unity_project

    cases = _make(workspace)
    # A private scratch project. Keep the editor script out of subsequent matrix runs.
    monkeypatch.setenv("GREENWARE_ENGINE_PROJECTS", str(ROOT / "out" / "refusal-projects"))
    exe = engine_path("unity")
    project = _unity_project(Runner("unity", workspace), exe, IMPORTERS)
    editor = project / "Assets" / "Editor"
    editor.mkdir(exist_ok=True)
    shutil.copy(HERE / "unity_failed_bundle.cs", editor / "UnityFailedBundle.cs")
    log = workspace / "unity.log"
    out = cases / "result.json"
    run = subprocess.run([str(exe), "-batchmode", "-projectPath", str(project), "-executeMethod",
                          "UnityFailedBundle.Run", "-previewCases", str(cases), "-logFile", str(log)], timeout=1800)
    assert run.returncode == 0 and out.is_file(), log.read_text(encoding="utf-8", errors="replace")[-4000:]
    _checked("unity", json.loads(out.read_bytes()))
