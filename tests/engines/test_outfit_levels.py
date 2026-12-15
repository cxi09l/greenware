"""A wearable revision expands from two levels to three while keeping the game's choices."""
from pathlib import Path
import shutil
import subprocess

import pytest

from conftest import ROOT
from engines.common import keep
from helpers.three_ways import sdk
from greenware.matrix.engines import engine_path

pytestmark = pytest.mark.engine
SCRIPTS = Path(__file__).parent


def _outfit(workspace, **params):
    program = "outerwear.gw.py"
    shutil.copy(SCRIPTS.parent / "fixtures" / program, workspace)
    result = sdk("build", program=program, params=params, out=f"coat{params.get('levels', 2)}")
    assert "bundle" in result, result
    return Path(result["bundle"]).resolve()


def _revision(workspace):
    return [str(_outfit(workspace)), str(_outfit(workspace, levels=3, width=.165))]


@pytest.mark.unreal
def test_unreal_bounds_and_switches_belong_to_each_garment(workspace):
    import json
    from greenware.bundle.read import read_bundle
    from greenware.matrix.compare import compare_switch

    folder = _outfit(workspace, levels=3)
    answer = sdk("matrix", bundle=str(folder), engines=["unreal"])
    result, = answer["engines"]
    target = folder / "matrix" / "unreal"
    keep("M2-12/coat-unreal", {"matrix.json": answer, **{p.name: p for p in target.glob("*.png")}})
    assert not result["error"] and result["ok"], (result["error"], result["mismatches"])
    receipt = json.loads(Path(result["receipt"]).read_bytes())
    switch = receipt["switch"]
    assert set(switch["slots"]) == {"short_coat", "long_coat"}
    assert len({p["sphere_radius_cm"] for p in [switch, *switch["slots"].values()]}) == 3
    switch["slots"]["short_coat"]["values"][0] *= 1.2
    switch["sphere_radius_cm"] += .1
    bad, _ = compare_switch("unreal", receipt, read_bundle(folder))
    assert any("short_coat" in s for s in bad) and any("body bounds" in s for s in bad)


@pytest.mark.three
def test_three_outfit_revisions(workspace):
    result = subprocess.run(["node", str(SCRIPTS / "outfit_levels.mjs"), *_revision(workspace)],
                            capture_output=True, text=True, timeout=90)
    assert result.returncode == 0 and "revised" in result.stdout, result.stderr


@pytest.mark.godot
def test_godot_outfit_revisions(workspace):
    project = shutil.copytree(ROOT / "importers/greenware-godot", workspace / "clothes")
    shutil.copy(SCRIPTS / "outfit_levels.gd", project)
    (project / "project.godot").write_text('config_version=5\n[application]\nconfig/name="clothes"\n')
    result = subprocess.run([str(engine_path("godot")), "--headless", "--path", str(project),
                             "--script", "res://outfit_levels.gd", "--", *_revision(workspace)],
                            capture_output=True, text=True, timeout=90)
    assert result.returncode == 0 and "SCRIPT ERROR" not in result.stderr and "revised" in result.stdout, result.stderr


@pytest.mark.unity
def test_unity_outfit_revisions(workspace):
    from greenware.bundle.storage import path_lock
    from greenware.matrix.run import Runner, _unity_project, projects_dir

    exe = engine_path("unity")
    bundles = _revision(workspace)
    with path_lock(projects_dir() / "unity-matrix", "engine-project"):
        project = _unity_project(Runner("unity", workspace), exe, ROOT / "importers")
        script = project / "Assets" / "Editor" / "OutfitLevels.cs"
        script.parent.mkdir(parents=True, exist_ok=True)
        assert not script.exists() and not script.with_suffix(".cs.meta").exists()
        shutil.copy(SCRIPTS / "outfit_levels.cs", script)
        try:
            log = workspace / "unity.log"
            run = subprocess.run([str(exe), "-batchmode", "-projectPath", str(project), "-executeMethod",
                                  "OutfitLevels.Run", "-outfits", *bundles, "-logFile", str(log)], timeout=600)
            text = log.read_text(encoding="utf8", errors="replace")
            assert run.returncode == 0 and "revised outfits" in text, text[-4000:]
        finally:
            script.unlink(missing_ok=True)
            script.with_suffix(".cs.meta").unlink(missing_ok=True)


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("three", "godot", "blender", "unity")])
def test_the_last_wearable_can_drop_while_the_body_keeps_bending(workspace, engine):
    folder = _outfit(workspace, omit=True)
    answer = sdk("matrix", bundle=str(folder), engines=[engine])
    result, = answer["engines"]
    target = folder / "matrix" / engine
    keep("M2-12/coat-" + engine, {"matrix.json": answer, **{p.name: p for p in target.glob("*.png")}})
    assert not result["error"] and result["ok"], (result["error"], result["mismatches"])
    assert result["checks"]["skin"]["shared_skeleton"]
    assert result["checks"]["skin"]["far"][0]["places_covered"] > 0
