"""Greenware's sockets follow a reimport in a saved Unreal scene; a project's own socket stays (M0-18).

Four fresh editor processes: place a post with three attachment points and give its mesh the project's own
socket; reimport with one moved, one gone and one new; refuse a bundle that would take the project's socket's
name, and roll back a reimport whose save fails; reopen.
"""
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

POST = """from greenware import Asset, box


def build(p):
    a = Asset("post")
    post = a.part(box(0.2, 0.2, 1.0, at=(0, 0, 0.5)), group="post", material="wood", turn=(0, 0, 20))
{attach}
    return a
"""
BUNDLES = {
    "first": ['a.attach("top", on=post, at=(0, 0, 1))', 'a.attach("side", on=post, at=(0.1, 0, 0.5))',
              'a.attach("gone", on=post, at=(0, 0.1, 0.3))'],
    "moved": ['a.attach("top", on=post, at=(0, 0, 1))', 'a.attach("side", on=post, at=(0.1, 0, 0.6))',
              'a.attach("new", on=post, at=(-0.1, 0, 0.2))'],
    "clash": ['a.attach("top", on=post, at=(0, 0, 1))', 'a.attach("hook", on=post, at=(0, 0, 0.1))'],
}


def test_greenware_sockets_follow_a_reimport_and_the_projects_stay():
    exe = engine_path("unreal")
    runs = ROOT / "out" / "review-sockets"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=runs))
    bundles, fingerprints = {}, {}
    for key, lines in BUNDLES.items():
        program = run / key / "post.gw.py"
        program.parent.mkdir()
        program.write_text(POST.format(attach="\n".join("    " + line for line in lines)), encoding="utf-8")
        report = build(str(program), out=str(run / key / "out"))
        bundles[key], fingerprints[key] = str(Path(report.bundle).resolve()), report.fingerprint
    project = run / "SocketGate.uproject"
    (run / "Content").mkdir()
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    script = ROOT / "tests" / "engines" / "unreal_sockets.py"
    steps = []
    for phase in ("place", "move", "refuse", "reopen"):
        output, log = run / (phase + ".json"), run / (phase + ".log")
        args = {"phase": phase, "bundles": bundles, "output": str(output)}
        with log.open("w", encoding="utf-8") as stream:
            cmd = [str(exe), str(project), f"-ExecutePythonScript={script}", "-RenderOffScreen",
                   "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
            proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                                  env={**os.environ, "GREENWARE_SOCKET_GATE": json.dumps(args)})
        assert output.exists(), f"{phase}: editor exited {proc.returncode} without a receipt; see {log}"
        result = json.loads(output.read_text(encoding="utf-8"))
        assert "error" not in result and proc.returncode == 0, (result, log)
        steps.append(result)
    place, move, refuse, reopen = (s["scene"] for s in steps)
    assert len({s["pid"] for s in steps}) == 4  # four cold editors
    assert len({s["actor_guid"] for s in (place, move, refuse, reopen)}) == 1  # the same placed actor
    assert len({s["mesh"] for s in (place, move, refuse, reopen)}) == 1

    hook = {"tag": "", "location_cm": [0.0, -15.0, 40.0]}
    greenware = {n: s for n, s in place["sockets"].items() if s["tag"] == "greenware"}
    assert sorted(greenware) == ["socket_gone", "socket_side", "socket_top"]
    for scene in (place, move, refuse, reopen):
        assert {k: scene["sockets"]["socket_hook"][k] for k in hook} == hook, "the project's socket changed"
    # The post turned 20 degrees about Z: its side point 10 cm out along that, placed 30 cm along X and -20 along Y.
    side = move["sockets"]["socket_side"]["world_cm"]
    assert abs(side[0] - (30 + 10 * 0.9396926)) < 0.01 and abs(side[2] - 60) < 0.01
    assert sorted(n for n, s in move["sockets"].items() if s["tag"] == "greenware") == \
        ["socket_new", "socket_side", "socket_top"]
    assert move["sockets"]["socket_side"]["location_cm"][2] == 60.0 and place["sockets"]["socket_side"]["location_cm"][2] == 50.0
    assert "socket_hook" in (steps[2]["refused"] or "") and "project's own" in steps[2]["refused"]
    assert steps[2]["rollback"] == "simulated write failure"  # and below: the failed save changed nothing
    assert refuse == move and reopen == move  # refused, and rolled back, before any change; saved is what reopens

    record = {"test": "tests/engines/test_unreal_sockets.py::test_greenware_sockets_follow_a_reimport_and_the_projects_stay",
              "fingerprints": fingerprints, "map": "/Game/SocketGate/Placed", "fresh_editor_processes": len(steps),
              "steps": steps}
    keep("M0-18", {"unreal-sockets.json": record})
