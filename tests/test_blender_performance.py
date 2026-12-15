"""Prove the real Blender importer keeps named Actions and the existing test animation."""
import json
from pathlib import Path
import subprocess

import pytest

import greenware
from greenware.matrix.engines import engine_path, importers_root
from test_authored_clips import PROGRAM as SIGNAL, TWICE


# A tiny positive source dot here can become negative if first rotated into pose
# space. That error puts the middle of this half-turn on the other side of the arm.
PROGRAM = SIGNAL.replace("toward=(1, 0, 0)", "toward=(2, -3, -4)").replace(
    "    return a", """    a.clip("turn", times=[0., 1.], rotations={post: [(0,0,0,1), (0,0,1,1e-8)]})
    return a""")


@pytest.mark.engine
@pytest.mark.blender
def test_blender_actions_keep_pose_and_ownership_on_reopen(workspace):
    (workspace / "programs/signal.gw.py").write_text(PROGRAM, encoding="utf-8")
    result = greenware.build(program="programs/signal.gw.py", out="one")
    folder = workspace / result.bundle
    built = greenware.read(str(folder))
    (workspace / "programs/semaphore.scene.gw.py").write_text(TWICE, encoding="utf-8")
    placed = greenware.build(program="programs/semaphore.scene.gw.py", out="two")
    # A changed key with identical name, track list and duration used to go undetected.
    (workspace / "programs/signal.gw.py").write_text(PROGRAM.replace("-0.085", "-0.185"), encoding="utf-8")
    revised = greenware.build(program="programs/signal.gw.py", out="three")
    (workspace / "programs/signal.gw.py").write_text(PROGRAM.replace("box(0.1,", "box(0.15,"), encoding="utf-8")
    wider = greenware.build(program="programs/signal.gw.py", out="four")
    poses = {name: {str(t): {b.name: m.tolist() for b, m in zip(built.bones, built.pose(name, t), strict=True)}
                    for t in (0.0, .13, .5, .86, 1.2)} for name in built.clips}
    req = workspace / "actions.json"
    req.write_text(json.dumps(dict(addon=str(importers_root() / "greenware-blender"), original=str(folder),
                                   scene=str(workspace / placed.bundle), incoming=str(workspace / revised.bundle),
                                   wider=str(workspace / wider.bundle), poses=poses)), encoding="utf-8")
    helper = Path(__file__).parent / "helpers/blender_performance.py"
    for stage in ("receive", "reopen"):
        log = workspace / f"blender-{stage}.log"
        with log.open("wb") as f:
            code = subprocess.run([
                engine_path("blender"), "--background", "--factory-startup", "--disable-autoexec",
                "--python-exit-code", "1", "--python", helper, "--", req, stage,
            ], cwd=workspace, stdout=f, stderr=subprocess.STDOUT, timeout=180).returncode
        assert code == 0, log.read_text(encoding="utf-8", errors="replace")[-2500:]
        assert (workspace / (stage + ".ok")).is_file()
