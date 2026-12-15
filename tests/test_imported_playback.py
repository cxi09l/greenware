"""Two closely fitted layers moved by authored tracks through actual importer helpers."""
import json
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest

import greenware
from greenware.matrix.engines import engine_path, importers_root
from greenware.motion import deform

PROBE = Path(__file__).parent / "helpers/playback"
PROGRAM = """from greenware import Asset, mesh

def build(p):
    a = Asset("hinge")
    root = a.bone("base", length=.1)
    a.bone("leaf", on=root, length=.6)
    for label,y,t in [("lining",0.,.4998), ("outer",.0009,.5002)]:
        v = [[0,y,.4], [.1,y,.4], [0,y,.7], [.1,y,.7]]
        weights = {"leaf":[t]*4, "base":[1.-t]*4}
        a.part(mesh(v, [[0,1,2],[2,1,3]], weights=weights, weight_bits=BITS),
               on=root, group=label, material="cloth")
    a.clip("bend", times=[0.,.5,1.], rotations={"leaf":[(0,0,0,1),(1,0,0,1),(0,0,0,1)]})
    a.clip("lift", times=[0.,.5,1.], translations={"leaf":[(0,0,0),(.2,0,0),(0,0,0)]})
    return a
"""


def cases(workspace):
    folder = workspace / "cases"
    folder.mkdir()
    for bits in ("8", "16"):
        path = workspace / "programs" / f"layer{bits}" / "hinge.gw.py"
        path.parent.mkdir()
        path.write_text(PROGRAM.replace("BITS", bits), encoding="utf-8")
        result = greenware.build(program=str(path), out=f"delivery{bits}")
        shutil.copytree(workspace / result.bundle, folder / bits)
    return folder


def editor(engine, folder, exe, kits):
    from greenware.matrix.run import Runner, _unreal, _unity_project, path_lock, projects_dir

    runner = Runner(engine, folder)
    if engine == "unreal":
        # Use the production probe and editor setup, changing only the test entry point.
        scratch = folder / "kit"
        kit = scratch / "greenware-unreal"
        shutil.copytree(kits / "greenware-unreal", kit)
        shutil.copyfile(PROBE / "ue.py", kit / "receipt.py")
        _unreal(runner, exe, folder / "8", scratch)
    else:
        with path_lock(projects_dir() / "unity-matrix", "engine-project"):
            project = _unity_project(runner, exe, kits)
            scripts = project / "Assets/Editor"
            scripts.mkdir(exist_ok=True)
            probe = scripts / "GreenwarePlayback.cs"
            # Install only into the scratch matrix project. No game project is opened.
            with probe.open("xb") as stream:
                stream.write((PROBE / "Playback.cs").read_bytes())
            try:
                log = folder / "unity.log"
                code = runner.run([str(exe), "-batchmode", "-projectPath", str(project),
                                   "-executeMethod", "Greenware.Playback.Run", "-logFile", str(log)],
                                  "playback", env={"GREENWARE_PLAYBACK": str(folder)})
                assert code == 0, log.read_text(errors="replace")[-3000:]
            finally:
                probe.unlink()
    return json.loads((folder / f"{engine}.json").read_bytes())


def sample(engine, folder):
    exe, kits = engine_path(engine), importers_root()
    if engine in ("unity", "unreal"):
        return editor(engine, folder, exe, kits)
    if engine == "three":
        from greenware.matrix.three import serve, _playwright
        server, port = serve({"/modules/": PROBE.parents[2] / "node_modules", "/kit/": kits,
                              "/cases/": folder, "/probe/": PROBE})
        try:
            with _playwright()() as pw:
                browser = pw.chromium.launch(executable_path=str(exe))
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{port}/probe/index.html")
                return {b: page.evaluate("b => window.sample(b)", b) for b in ("8", "16")}
        finally:
            server.shutdown()
            server.server_close()
    if engine == "godot":
        project = folder / "project"
        shutil.copytree(kits / "greenware-godot", project)
        shutil.copyfile(PROBE / "sample.gd", project / "sample.gd")
        (project / "project.godot").write_text('config_version=5\n[application]\nconfig/name="Playback"\n')
        cmd = [exe, "--path", project, "--position", "-4000,-4000", "--resolution", "512x512",
               "--script", "res://sample.gd", "--", folder]
    else:
        cmd = [exe, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
               "--python", PROBE / "sample.py", "--", folder, kits / "greenware-blender"]
    run = subprocess.run(cmd, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
    assert run.returncode == 0, run.stdout.decode(errors="replace")[-2000:]
    return json.loads((folder / f"{engine}.json").read_bytes())


def ordered(expected, rest, poses):
    # Match once at rest. Engine vertex splits are allowed, losses and motion swaps are not.
    distance = np.linalg.norm(np.asarray(rest)[:, None] - expected, axis=-1)
    assert distance.min(axis=1).max() < 1e-6
    assert distance.min(axis=0).max() < 1e-6
    points = np.asarray(poses)
    assert points.shape == (4, len(rest), 3)
    matched = points[:, distance.argmin(axis=0)]
    # A duplicate on a material seam must follow exactly the same trajectory.
    np.testing.assert_allclose(matched[:, distance.argmin(axis=1)], points, atol=1e-6, rtol=0)
    return matched


def test_matching_keeps_every_vertex_split_on_the_same_trajectory():
    rest = np.array([[0., 0., .7], [0., .0009, .7]])
    motion = np.array([rest * f for f in (1., 2., 3., 4.)])
    order = [1, 0, 1]
    poses = motion[:, order]
    np.testing.assert_array_equal(ordered(rest, rest[order], poses), motion)
    poses[1, 2] = poses[1, 1]
    with pytest.raises(AssertionError):
        ordered(rest, rest[order], poses)


def compare(folder, samples):
    reports = {}
    for bits in ("8", "16"):
        asset = greenware.read(str(folder / bits))
        parts = [asset.part(n) for n in ("lining", "outer")]
        pose = [asset.pose(name, t) for name in ("bend", "lift") for t in (.25, .5)]
        xyz = np.concatenate([p.positions for p in parts])
        expected = np.array([np.concatenate([deform(p.positions, p.joints, p.weights, mat) for p in parts])
                             for mat in pose])
        row = samples[bits]
        actual = ordered(xyz, row["rest"], row["bend"] + row["lift"])
        delta = np.linalg.norm(actual - expected, axis=-1)
        inner, outer = [np.argmin(np.linalg.norm(xyz - [0, y, .7], axis=1)) for y in (0, .0009)]

        def gap(values):
            return float((values[1, outer] - values[1, inner]) @ np.array([0, 1, 1]) / np.sqrt(2) * 1000)

        # Independent solution for the signed gap at a right angle. The two panels
        # share a 600 mm lever. The exact source clearance is positive at 0.297 mm.
        steps = (1 << int(bits)) - 1
        weight_change = (round(.5002 * steps) - round(.4998 * steps)) / steps
        prediction = (.9 - 2 * 600 * weight_change) / np.sqrt(2)
        assert gap(expected) == pytest.approx(prediction, abs=.0001)
        reports[bits] = dict(error_mm=float(delta.max()*1000), decoded_gap_mm=gap(expected),
                             engine_gap_mm=gap(actual))
    return reports


@pytest.mark.engine
@pytest.mark.parametrize("engine", [pytest.param("three", marks=pytest.mark.three),
                                    pytest.param("godot", marks=pytest.mark.godot),
                                    pytest.param("blender", marks=pytest.mark.blender),
                                    pytest.param("unity", marks=pytest.mark.unity),
                                    pytest.param("unreal", marks=pytest.mark.unreal)])
def test_imported_layers(workspace, engine):
    folder = cases(workspace)
    result = compare(folder, sample(engine, folder))
    print(engine, json.dumps(result))
    assert result["8"]["decoded_gap_mm"] < 0 < result["16"]["decoded_gap_mm"]
    for bits, report in result.items():
        assert report["error_mm"] < .025, (engine, bits, report)
        assert report["engine_gap_mm"] * report["decoded_gap_mm"] > 0


def test_reusing_unreal_requires_requested_precision_at_every_level(monkeypatch):
    import sys
    from unittest.mock import MagicMock, patch

    monkeypatch.syspath_prepend(str(importers_root() / "greenware-unreal"))
    with patch.dict(sys.modules, {"unreal": MagicMock()}):
        from greenware_unreal import importer

        editor = MagicMock()
        editor.get_lod_count.return_value = 2
        rows = [MagicMock(), MagicMock()]
        rows[0].get_editor_property.return_value = True
        rows[1].get_editor_property.return_value = False
        editor.get_lod_build_settings.side_effect = lambda mesh, index: rows[index]
        skin = {"skeleton": {"weights": {"authored_weight_bits": {"0": 8, "1": 16}}}}
        assert importer._keeps_weights(editor, "body", {"skeleton": {"weights": {}}})
        assert not editor.get_lod_build_settings.called
        assert not importer._keeps_weights(editor, "body", skin)
        rows[1].get_editor_property.assert_called_once_with("use_high_precision_skin_weights")
        rows[1].get_editor_property.return_value = True
        assert importer._keeps_weights(editor, "body", skin)
