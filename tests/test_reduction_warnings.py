"""A build explains rejected simplifications without changing the retained mesh."""
from inspect import getsource
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from greenware.draw.mesh import Mesh
from greenware.levels import meshopt
from greenware.ops.build import _reduction_notes
from helpers.three_ways import sdk, three_ways
from test_component_reduction import _beads, _mesh


# Use the same three shells as the numerical test, in a standalone author program.
PROGRAM = """import numpy as np
from greenware import Asset, box, drop, mesh, simplify

PARAMS = {"badge": True, "strict": False}
""" + getsource(_beads) + """
def build(p):
    a = Asset("fasteners")
    if p.badge:
        a.part(box(.03, .03, .01), group="badge", at=(0., 0., .06), material="iron")
    data = _beads()
    a.part(mesh(data["positions"], data["indices"], normals=data["normals"], uv0=data["uv0"]),
           group="studs", material="iron")
    a.levels(3, studs=simplify(.15, error=.03), **({"badge": drop(1)} if p.badge else {}))
    if p.strict:
        a.targets(triangles={1: 425})
    return a
"""


def test_kept_part_and_stopped_chain_are_explained_in_build(workspace):
    Path("fasteners.gw.py").write_text(PROGRAM, encoding="utf-8")
    result = three_ways("build", program="fasteners.gw.py")
    assert result.get("bundle"), result
    assert [lv["triangles"] for lv in result["levels"]] == [444, 432]
    first, stopped = [w for w in result["warnings"] if "part 1 (studs)" in w]
    # The fixed ring diagonals of _beads give 78 faces at the error limit.
    assert "level 1" in first and "432" in first and "78-triangle" in first and "lost" in first
    assert "level 2" in stopped and "stopped" in stopped and "component" in stopped

    failure = three_ways("build", program="fasteners.gw.py", params={"badge": False})["error"]
    assert failure["code"] == "BAD_RECORD"
    assert "part 0 (studs)" in failure["message"] and "component" in failure["message"]
    budget = sdk("build", program="fasteners.gw.py", params={"strict": True})["error"]
    assert budget["code"] == "TARGET_FAILED" and "425" in budget["message"]
    assert "part 1 (studs)" in budget["next"] and "fasteners.failed" in budget["next"]
    assert "level 1" in budget["next"] and "level 2" not in budget["next"]
    assert sdk("check", bundle=result["bundle"])["ok"]


def test_rejection_kinds_and_quiet_unchanged_candidate(monkeypatch):
    source = _mesh(_beads())
    rule = SimpleNamespace(simplify=.5, error=.03)
    jobs = [(source, rule)] * 4
    faces = source.indices
    replies = [faces[:144], faces[:144, ::-1], faces[:-1], faces]
    monkeypatch.setattr(meshopt, "invoke", lambda work: replies)
    monkeypatch.setattr(meshopt, "_candidate", lambda m, f: (np.arange(len(m.positions)), f, .001))
    rows = list(meshopt.reduce_with_reasons(jobs, 1))
    assert "lost" in rows[0][2] and "component" in rows[0][2]
    assert "normal" in rows[1][2]
    assert "boundary" in rows[2][2]
    assert rows[3][2] is None
    for kept, error in list(meshopt.reduce_parts(jobs, 1))[:3]:
        assert kept is source and error == 0.
    assert meshopt._problem(source, replies[0])[0] == "topology"
    assert meshopt._problem(source, replies[1])[0] == "rest"


def test_accepted_reduction_is_quiet_and_reports_original_error(monkeypatch):
    points = np.array([[0., 0.], [1., 0.], [1., 1.], [0., 1.], [.5, .5]])
    faces = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]], dtype=np.uint32)
    panel = Mesh(np.column_stack((points, np.zeros(5))), np.tile([0., 0., 1.], (5, 1)), points, faces)
    reduced = np.array([[0, 1, 2], [2, 3, 0]], dtype=np.uint32)
    monkeypatch.setattr(meshopt, "invoke", lambda work: [reduced])
    monkeypatch.setattr(meshopt, "_candidate", lambda m, f: (np.arange(4), f, .001))
    (output, error, reason), = meshopt.reduce_with_reasons([(panel, SimpleNamespace(simplify=.5, error=.03))], 1)
    assert reason is None and output.triangles == 2 and error == .001
    assert panel.triangles == 4


def test_report_keeps_final_attempt_and_counts_omissions():
    level = SimpleNamespace(reduction_notes=[])
    assert _reduction_notes([level]) == []
    level.reduction_notes = [(1, f"part {i}") for i in range(12)]
    shown = _reduction_notes([level])
    assert shown[:3] == ["part 0", "part 1", "part 2"]
    assert "8 more" in shown[3]
    assert "part 11" in shown[-1]
    assert _reduction_notes([level]) == shown


def test_budget_advice_uses_matching_attempts_before_truncating():
    # A stopped attempt travels on the last written level, with its own level number.
    first = SimpleNamespace(reduction_notes=[(1, f"first {i}") for i in range(8)])
    later = SimpleNamespace(reduction_notes=[(2, "second"), (2, "another"), (3, "stopped")])
    levels = [first, later]
    assert "second" not in " ".join(_reduction_notes(levels))
    misses = [{"name": "triangles", "level": 2}]
    assert _reduction_notes([first], missed=misses) == []
    assert _reduction_notes(levels, missed=[{"name": "closed"}]) == []
    assert _reduction_notes(levels, missed=[{"name": "triangles", "level": 0}]) == []
    notes = _reduction_notes(levels, missed=misses + [{"name": "triangles", "level": 3}])
    assert len(notes) == 2 and notes[0] == "second" and notes[1].startswith("stopped")
    assert "first" not in " ".join(notes)
