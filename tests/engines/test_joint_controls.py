"""Absolute joint controls on a saved assembly. Pose, revise the support, reopen or keep the old one."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest

import greenware
from engines.common import ROOT, keep
from greenware.matrix.engines import engine_path

pytestmark = [pytest.mark.engine]
HERE = Path(__file__).parent
ARM = """from greenware import Asset, box, drop, hinge, slide
PARAMS = {"reach": .52, "limit": 90.}

def build(p):
    a = Asset("dock")
    a.part(box(.1,p.reach,.2), group="base", material="blue", at=(0,-p.reach/2,.35))
    arm = a.part(box(.25,.08,.1,at=(.1,0,0)), group="arm", material="green",
                 at=(0,-p.reach,.5), turn=90, key="swing", moves=hinge("z",(-90,p.limit)))
    truck = a.part(box(.1,.13,.1), group="truck", material="red", on=arm, at=(.2,0,0),
                   turn=-90, key="extend", moves=slide("x",(0,.15)))
    a.part(box(.03,.03,.03), group="trim", material="red", at=(0,0,.065), on=truck)
    a.attach("tip", on=truck, at=(.1,0,0))
    a.collider(box(.1,.13,.1), name="truck", on=truck)
    a.levels(2, trim=drop(1))
    return a
"""


@pytest.fixture
def deliveries(workspace):
    paths = {}
    for name, params in (("start", {}), ("limited", {"limit": 30.}), ("later", {"reach": .72})):
        got = greenware.build(program="programs/dock.gw.py", text=ARM, params=params, out=f"builds/{name}")
        dest = workspace / "game" / name
        greenware.export(bundle=got.bundle, runtime=True, out=str(dest))
        paths[name] = dest
    return paths


def verify(engine, results):
    # World position includes the game holder's (1, .25, .8) translation and 90 degree yaw.
    # In the program frame, the first yaw reorients the carriage rail. The second turn
    # puts the extended carriage at (-.2,-reach+.15,.5), with the socket .1 m farther.
    for phase, reach in (("place", .52), ("reopen", .52), ("revised", .72)):
        report = results[phase]
        for key, want in (("tip", [1+reach-.25, .75, 1.]), ("blocker", [1+reach-.15, .75, 1.])):
            np.testing.assert_allclose(report[key], want, atol=2e-5, err_msg=f"{engine} {phase} {key}")
        np.testing.assert_allclose(report["cars"], [[1+reach-.15, .75, 1.]]*2, atol=2e-5)
        assert report["refused"] and report["tag"] == 42
    keep("joint-controls", {engine+".json": results})


@pytest.mark.three
def test_three_keeps_nested_pose_across_reopen_and_a_new_pivot(deliveries, tmp_path):
    from greenware.matrix.three import _load, _playwright, serve

    results = {}
    folder = tmp_path / "three"
    folder.mkdir()
    shutil.copy(HERE / "joint_controls.html", folder)
    server, port = serve({"/test/": folder, "/game/": deliveries["start"].parent,
                          "/modules/": ROOT / "node_modules/three", "/reader/": ROOT / "importers/greenware-three"})
    try:
        with _playwright()() as p:
            browser = p.chromium.launch(executable_path=str(engine_path("three")),
                                        headless=os.environ.get("GREENWARE_BROWSER_HEADED") != "1")
            for phase in ("place", "reopen", "revised"):
                page = browser.new_page()
                try:
                    result = _load(page, f"http://127.0.0.1:{port}/test/joint_controls.html?{phase}")
                    saved = result.pop("saved")
                    (folder / "placed.json").write_text(saved, encoding="utf-8")
                    results[phase] = result
                finally:
                    page.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
    verify("three", results)


@pytest.mark.godot
def test_godot_keeps_nested_pose_across_reopen_and_a_new_pivot(deliveries, tmp_path):
    results = {}
    project = tmp_path / "godot"
    shutil.copytree(ROOT / "importers/greenware-godot/addons", project / "addons")
    shutil.copy(HERE / "joint_controls.gd", project)
    (project / "project.godot").write_text('config_version=5\n[application]\nconfig/name="Controls"\n')
    for phase in ("place", "reopen", "revised"):
        command = [str(engine_path("godot")), "--headless", "--path", str(project),
                   "--script", "res://joint_controls.gd", "--", phase, str(deliveries["start"].parent)]
        result = subprocess.run(command, timeout=90, capture_output=True, text=True, encoding="utf-8", errors="replace")
        receipt = project / (phase+".json")
        assert result.returncode == 0 and receipt.is_file(), (phase, result.stdout[-900:], result.stderr[-1800:])
        results[phase] = json.loads(receipt.read_bytes())
    verify("godot", results)
