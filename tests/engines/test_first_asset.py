"""First import through the game helper itself. No SDK or matrix check at load time."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from engines.common import keep
from engines.first_asset_cases import BAD_CASES, ROOT, first_cases
from greenware.matrix.engines import engine_path

HERE = Path(__file__).resolve().parent
IMPORTERS = ROOT / "importers"
pytestmark = pytest.mark.engine


def _verify(cases: Path, reader: str, report: dict) -> None:
    assert "error" not in report, report
    for case in BAD_CASES:
        assert report[case]["rejected"] and report[case]["unplaced"], (case, report)
    for case in ("good", "runtime"):
        expected = {p.name: sha256(p.read_bytes()).hexdigest() for p in (cases / case).glob("*.glb")}
        assert len(expected) == len(report[case]) == 3
        assert {f["file"]: f["sha256"] for f in report[case]} == expected
    keep("M1-45/direct", {reader + ".json": report})


@pytest.mark.three
def test_three_url_checks_each_level_on_the_first_load(workspace):
    from playwright.sync_api import sync_playwright
    from greenware.matrix.three import serve

    cases = first_cases(workspace)
    server, port = serve({"/cases/": cases, "/test/": HERE, "/importers/": IMPORTERS,
                          "/node_modules/": ROOT / "node_modules"})
    try:
        with sync_playwright() as pw:
            page = pw.chromium.launch(executable_path=str(engine_path("three")),
                                      headless=os.environ.get("GREENWARE_BROWSER_HEADED") != "1").new_page()
            page.goto(f"http://127.0.0.1:{port}/test/three_first_asset.html")
            report = page.evaluate("bad => window.checkFirst(bad)", list(BAD_CASES))
            _verify(cases, "three", report)
            for case in BAD_CASES:
                assert report[case]["reason"].startswith("BAD_BUNDLE:"), report
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.godot
def test_godot_keeps_no_partial_load_after_a_bad_far_level(workspace):
    cases = first_cases(workspace)
    project = shutil.copytree(IMPORTERS / "greenware-godot", workspace / "godot")
    shutil.copy(HERE / "godot_first_asset.gd", project)
    (project / "project.godot").write_text('config_version=5\n\n[application]\nconfig/name="check"\n')
    out = workspace / "result.json"
    proc = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project), "--script",
                           "res://godot_first_asset.gd", "--", str(cases), str(out), *BAD_CASES],
                          capture_output=True, text=True, timeout=300)
    log = proc.stdout + proc.stderr
    assert proc.returncode == 0 and out.is_file() and "SCRIPT ERROR" not in log, log
    _verify(cases, "godot", json.loads(out.read_bytes()))
    assert log.count("BAD_BUNDLE:") >= len(BAD_CASES), log


@pytest.mark.blender
def test_blender_script_and_operator_check_the_same_files(workspace):
    cases = first_cases(workspace)
    out = workspace / "result.json"
    proc = subprocess.run([str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
                           "--python", str(HERE / "blender_first_asset.py"), "--", str(ROOT),
                           str(cases), str(out), *BAD_CASES],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert proc.returncode == 0 and out.exists(), (proc.stdout[-2000:], proc.stderr[-2000:])
    report = json.loads(out.read_bytes())
    _verify(cases, "blender", report)
    for case in BAD_CASES:
        assert "inventory" in report[case]["reason"] or "sidecar" in report[case]["reason"]
