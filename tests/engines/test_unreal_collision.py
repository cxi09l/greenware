"""M0-19: in Unreal, a reimport replaces Greenware's collision shapes and keeps the project's own shapes and mass,
and a failed save puts the collision back.

In a new project, one fresh editor per phase: place the crate (box body, capsule handle, hull lid, 12.5 kg) and
add the project's own box shape; reimport a revision whose body is a hull and whose mass is 13 kg; the project
sets its own mass, 20 kg; reimport a revision with neither collision nor mass; reimport the first revision with
its save made to fail; reopen."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import pytest

from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.unreal]
CRATE = (ROOT / "tests" / "programs" / "crate.gw.py").read_text(encoding="utf-8")
BODY_BOX = 'a.collision(groups=["body"], shape="box")'
COLLISION = [BODY_BOX, 'a.collision(groups=["handle"], shape="capsule")', 'a.collision(groups=["lid"], shape="hull")']


def _revisions(run: Path) -> dict:
    assert all(line in CRATE for line in COLLISION) and "mass_kg=p.mass_kg," in CRATE
    texts = {"first": (CRATE, {}), "hull": (CRATE.replace(BODY_BOX, BODY_BOX.replace('"box"', '"hull"')),
                                            {"mass_kg": 13.0})}
    bare = CRATE.replace("mass_kg=p.mass_kg,", "")
    for line in COLLISION:
        bare = bare.replace(f"    {line}\n", "")
    texts["bare"] = (bare, {})
    out = {}
    for key, (text, params) in texts.items():
        program = run / key / "crate.gw.py"
        program.parent.mkdir(parents=True)
        program.write_text(text, encoding="utf-8")
        out[key] = str(Path(build(str(program), params, out=str(run / key / "out")).bundle).resolve())
    return out


def _phases(run: Path, steps: list) -> list:
    (run / "project" / "Content").mkdir(parents=True)
    uproject = run / "project" / "Collision.uproject"
    uproject.write_text(json.dumps(UPROJECT), encoding="utf-8")
    script = ROOT / "tests" / "engines" / "unreal_collision.py"
    reports = []
    for phase, bundle in steps:
        output, log = run / f"{len(reports)}-{phase}.json", run / f"{len(reports)}-{phase}.log"
        env = {**os.environ, "GREENWARE_COLLISION": json.dumps({"phase": phase, "bundle": bundle,
                                                                "output": str(output)})}
        with log.open("w", encoding="utf-8") as stream:
            cmd = [str(engine_path("unreal")), str(uproject), f"-ExecutePythonScript={script}", "-RenderOffScreen",
                   "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
            proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900, env=env)
        assert output.exists(), f"{phase}: editor exited {proc.returncode} without a report; see {log}"
        report = json.loads(output.read_text(encoding="utf-8"))
        assert "error" not in report and proc.returncode == 0, (report, log)
        reports.append(report)
    assert len({r["pid"] for r in reports}) == len(steps)  # a fresh editor for each phase
    return reports


def _shapes(report: dict) -> dict:
    return {s["group"]: s["shape"] for s in report["collision"]}


def test_a_reimport_replaces_greenwares_shapes_and_keeps_the_projects():
    base = ROOT / "out" / "collision-unreal"
    base.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="run-", dir=base))
    b = _revisions(run)
    place, hull, mass, bare, refuse, reopen = _phases(run, [
        ("place", b["first"]), ("reimport", b["hull"]), ("project-mass", b["hull"]), ("reimport", b["bare"]),
        ("refuse", b["first"]), ("reopen", b["bare"])])
    assert _shapes(place) == {"body": "box", "handle": "capsule", "lid": "hull"}, place
    assert place["project"] == ["ProjectBox"] and place["gameplay"]["mass_kg"] == 12.5, place
    # The revision's shapes replace Greenware's; the project's box stays; the mass Greenware set follows.
    assert _shapes(hull) == {"body": "hull", "handle": "capsule", "lid": "hull"}, hull
    assert hull["project"] == ["ProjectBox"] and hull["gameplay"]["mass_kg"] == 13.0, hull
    assert mass["gameplay"]["mass_kg"] == 20.0, mass
    # Without collision or mass in the revision: Greenware's shapes go, the project's box and mass stay.
    assert _shapes(bare) == {} and bare["project"] == ["ProjectBox"], bare
    assert bare["gameplay"]["mass_kg"] == 20.0 and bare["gameplay"]["surface"] == {"body": "wood", "handle": "metal",
                                                                                     "lid": "wood"}, bare
    # A failed save changes nothing, in the live editor and after a reopen.
    assert refuse["refused"] == "simulated write failure", refuse
    for key in ("collision", "gameplay", "project", "mass_tag"):
        assert refuse[key] == refuse["before"][key] == bare[key] == reopen[key], key
    keep("M0-19", {"unreal-ownership.json": [place, hull, mass, bare, refuse, reopen]})
