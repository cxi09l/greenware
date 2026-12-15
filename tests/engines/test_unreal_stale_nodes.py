"""A reimport removes the Blueprint components of moving parts a revision no longer has (NODE-NAMES).

Found when moving parts were named by group: reimported into the shared test project,
the cabinet's Blueprint kept `door_1` beside the new `door`, and drew both. Unreal's importer found components by
name and added the missing ones, but never removed one whose node was gone, so any revision that renamed or
removed a moving part left the old one in every placed actor.

Now Greenware's own components (those with its joint tags) whose node is gone are removed on reimport; the
project's own components stay. A project's component under one that would go is refused before anything changes.
Each scenario runs in its own new project, one fresh editor process per phase."""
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

CASE = """from greenware import Asset, box, hinge


def build(p):
    a = Asset("case")
    body = a.part(box(0.6, 0.4, 0.5, at=(0, 0, 0.25)), group="body", material="wood")
    door = a.part(box(0.3, 0.02, 0.4, at=(0.15, 0, 0.2)), group="{door}", material="wood", on=body,
                  at=(-0.3, -0.2, 0.05), moves=hinge("z", (-100, 0)))
    a.part(box(0.1, 0.01, 0.1), group="flap", material="wood", on=door, at=(0.15, -0.015, 0.3),
           moves=hinge("x", (0, 80)))
    return a
"""


@pytest.fixture(scope="module")
def bundles():
    base = ROOT / "out" / "stale-nodes"
    base.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=base))
    out = {}
    for key, door in (("first", "door"), ("renamed", "leaf")):
        program = run / key / "case.gw.py"
        program.parent.mkdir()
        program.write_text(CASE.replace("{door}", door), encoding="utf-8")
        out[key] = str(Path(build(str(program), out=str(run / key / "out")).bundle).resolve())
    return run, out


def _phases(run: Path, project: str, steps: list) -> list:
    folder = run / project
    (folder / "Content").mkdir(parents=True)
    uproject = folder / "StaleNodes.uproject"
    uproject.write_text(json.dumps(UPROJECT), encoding="utf-8")
    script = ROOT / "tests" / "engines" / "unreal_stale_nodes.py"
    reports = []
    for phase, bundle, under in steps:
        output, log = folder / f"{phase}.json", folder / f"{phase}.log"
        args = {"phase": phase, "bundle": bundle, "output": str(output), "project_under": under}
        with log.open("w", encoding="utf-8") as stream:
            cmd = [str(engine_path("unreal")), str(uproject), f"-ExecutePythonScript={script}", "-RenderOffScreen",
                   "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
            proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                                  env={**os.environ, "GREENWARE_STALE_NODES": json.dumps(args)})
        assert output.exists(), f"{project}/{phase}: editor exited {proc.returncode} without a receipt; see {log}"
        report = json.loads(output.read_text(encoding="utf-8"))
        assert "error" not in report and proc.returncode == 0, (report, log)
        reports.append(report)
    assert len({r["pid"] for r in reports}) == len(steps)  # a fresh editor for each phase
    return reports


def _shape(components: list) -> dict:
    return {c["name"]: (c["parent"], bool(c["tags"])) for c in components}


def _keep(name: str, record) -> None:
    keep("node-names", {name: record})


def test_a_renamed_moving_part_replaces_its_old_component_and_the_projects_stay(bundles):
    run, b = bundles
    place, reimport, reopen = _phases(run, "renamed", [("place", b["first"], None), ("reimport", b["renamed"], None),
                                                         ("reopen", b["renamed"], None)])
    assert _shape(place["components"]) == {"DefaultSceneRoot": ("None", False), "case": ("DefaultSceneRoot", False),
                                           "door": ("case", True),
                                           "flap": ("door", True), "ProjectLight": ("case", False)}, place
    assert reimport["refused"] is None, reimport
    want = {"DefaultSceneRoot": ("None", False), "case": ("DefaultSceneRoot", False), "leaf": ("case", True),
            "flap": ("leaf", True), "ProjectLight": ("case", False)}
    assert _shape(reimport["components"]) == want, reimport["components"]
    assert _shape(reopen["components"]) == want, reopen["components"]
    triangles = {c["name"]: c["triangles"] for c in reopen["components"]}
    assert triangles == {"DefaultSceneRoot": None, "case": 12, "leaf": 12, "flap": 12, "ProjectLight": None}, triangles
    _keep("unreal-renamed.json", [place, reimport, reopen])


def test_a_projects_component_under_a_part_that_would_go_is_refused_first(bundles):
    run, b = bundles
    place, reimport, reopen = _phases(run, "refused", [("place", b["first"], "door"), ("reimport", b["renamed"], None),
                                                         ("reopen", b["renamed"], None)])
    assert "ProjectBadge" in (reimport["refused"] or "") and "door" in reimport["refused"], reimport
    assert reimport["components"] == reimport["before"] == place["components"], reimport
    assert reopen["components"] == place["components"], reopen
    _keep("unreal-refused.json", [place, reimport, reopen])
