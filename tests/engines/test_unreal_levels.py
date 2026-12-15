"""A placed asset's far levels follow a reimport in a saved Unreal scene, and a failed save puts them back
(M0-16).

Four fresh editor processes: place the potted reeds with four levels; reimport a build with two; reimport
the four-level build with its save made to fail; reopen. The screen sizes follow the sidecar's pixel rule at
every step, since a level copy does not carry them.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.compare import switch_distances
from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.unreal]


def _sizes(bundle: str, radius_cm: float) -> list[float]:
    """The screen sizes the rule gives: LOD k is drawn below r / (D(k-1) tan 30), LOD 0's above LOD 1's."""
    import math

    far = [radius_cm / 100 / (d * math.tan(math.radians(30))) for d in switch_distances(read_bundle(bundle).sidecar)]
    return [max(1.0, far[0] / 0.98), *far]


def test_far_levels_follow_a_reimport_and_a_failed_save_puts_them_back():
    exe = engine_path("unreal")
    runs = ROOT / "out" / "review-levels"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=runs))
    source = (ROOT / "tests" / "programs" / "potted.gw.py").read_text(encoding="utf-8")
    bundles, fingerprints = {}, {}
    for key, text in (("four", source), ("two", source.replace("asset.levels(leaf=", "asset.levels(count=2, leaf="))):
        program = run / key / "potted.gw.py"
        program.parent.mkdir()
        program.write_text(text, encoding="utf-8")
        report = build(str(program), out=str(run / key / "out"))
        bundles[key], fingerprints[key] = str(Path(report.bundle).resolve()), report.fingerprint
    project = run / "LevelGate.uproject"
    (run / "Content").mkdir()
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    script = ROOT / "tests" / "engines" / "unreal_levels.py"
    steps = []
    for phase in ("place", "fewer", "refuse", "reopen"):
        output, log = run / (phase + ".json"), run / (phase + ".log")
        args = {"phase": phase, "bundles": bundles, "output": str(output)}
        with log.open("w", encoding="utf-8") as stream:
            cmd = [str(exe), str(project), f"-ExecutePythonScript={script}", "-RenderOffScreen",
                   "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
            proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                                  env={**os.environ, "GREENWARE_LEVEL_GATE": json.dumps(args)})
        assert output.exists(), f"{phase}: editor exited {proc.returncode} without a receipt; see {log}"
        result = json.loads(output.read_text(encoding="utf-8"))
        assert "error" not in result and proc.returncode == 0, (result, log)
        steps.append(result)
    place, fewer, refuse, reopen = (s["scene"] for s in steps)
    assert len({s["pid"] for s in steps}) == 4  # four cold editors
    assert len({s["actor_guid"] for s in (place, fewer, refuse, reopen)}) == 1  # the same placed actor
    assert len({s["mesh"] for s in (place, fewer, refuse, reopen)}) == 1

    four = read_bundle(bundles["four"]).sidecar["levels"]
    two = read_bundle(bundles["two"]).sidecar["levels"]
    assert place["triangles"] == [lv["triangles"] for lv in four] and place["lods"] == 4
    assert fewer["triangles"] == [lv["triangles"] for lv in two] and fewer["lods"] == 2
    for scene, bundle in ((place, bundles["four"]), (fewer, bundles["two"])):
        want = _sizes(bundle, scene["sphere_radius_cm"])
        assert scene["screen_sizes"] == pytest.approx(want, rel=1e-5), (scene, want)
    assert steps[2]["rollback"] == "simulated write failure"
    assert refuse == fewer and reopen == fewer  # the failed save changed nothing; what was saved reopens

    record = {"test": "tests/engines/test_unreal_levels.py::test_far_levels_follow_a_reimport_and_a_failed_save_puts_them_back",
              "fingerprints": fingerprints, "map": "/Game/LevelGate/Placed", "fresh_editor_processes": len(steps),
              "steps": steps}
    keep("M0-16", {"unreal-levels.json": record})
