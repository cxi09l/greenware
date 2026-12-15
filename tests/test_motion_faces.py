"""Catch triangles that only cross between action keys on a delivered mesh."""
from pathlib import Path

import numpy as np
import pytest

import greenware
from greenware.retopology import audit_motion


PENNANT = """import numpy as np
from greenware import Asset, mesh

def build(p):
    a = Asset("pennant")
    root = a.bone("mast", length=.1)
    a.bone("east", on=root, length=.1)
    a.bone("north", on=root, length=.1)
    triangles = [[0, 1, 2]]
    points = [[0.,0.,0.], [.2,0.,0.], [0.,.2,0.]]
    for group in ("upper", "lower"):
        weights = {"mast":[1.,0.,0.], "east":[0.,1.,0.], "north":[0.,0.,1.]}
        if group == "lower":
            weights = {"mast": np.ones(3)}
        flag = mesh(points, triangles, weights=weights)
        a.part(flag, on=root, group=group, material="canvas", at=(0,0,.4 if group=="upper" else 0))
    a.clip("crossing", times=[0., .25, .75],
           translations={"east": [(0.,0.,0.), (-.25,0.,0.), (-.25,0.,0.)],
                         "north": [(0.,0.,0.), (0.,-1.,0.), (0.,-1.,0.)]})
    a.clip("lift", times=[0., .6], translations={"mast":[(0,0,0), (0,0,.1)]})
    return a
"""


def test_motion_facing_localizes_a_transient_fold_and_keeps_the_source(workspace):
    Path("programs/pennant.gw.py").write_text(PENNANT, encoding="utf-8")
    result = greenware.build(program="programs/pennant.gw.py")
    mesh = greenware.read(result.bundle)
    flag = mesh.part("upper")
    before = [a.copy() for a in (flag.positions, flag.indices, flag.normals, flag.joints, flag.weights)]
    keys = audit_motion(mesh, substeps=1)
    assert (keys.poses, keys.failed_poses, keys.problems) == (5, 0, ())
    full = audit_motion(mesh)
    assert (full.poses, full.failed_poses) == (8, 1)
    problem, = full.problems
    assert (problem.clip, problem.part_id, problem.group) == ("crossing", flag.id, "upper")
    assert problem.first_s == problem.peak_s == .125
    assert (problem.failed_poses, problem.peak_faces, problem.faces) == (1, 1, (0,))
    repeated = audit_motion(mesh, clips=["crossing"], parts=["upper"], substeps=4)
    assert repeated.poses == 9 and repeated.failed_poses == 3
    assert repeated.problems[0].faces == (0,)
    assert audit_motion(mesh, clips="lift").poses == 3
    assert not audit_motion(mesh, parts=[mesh.part("lower").id]).problems
    for a, b in zip(before, (flag.positions, flag.indices, flag.normals, flag.joints, flag.weights), strict=True):
        np.testing.assert_array_equal(a, b)
    for kwargs in ({"substeps": 0}, {"substeps": True}, {"substeps": .5}, {"clips": []},
                   {"clips": "missing"}, {"clips": ["lift", "lift"]}, {"parts": []},
                   {"parts": [0, 0]}, {"parts": "upper"}):
        with pytest.raises(ValueError):
            audit_motion(mesh, **kwargs)
    # Finite input can still overflow a float32 cross product. Never count
    # a NaN comparison as a passing sample.
    flag.positions[1, 0] = 1.e20
    flag.positions[2, 1] = 1.e20
    with pytest.raises(ValueError, match="float32"):
        audit_motion(mesh)
    flag.positions[:] = before[0]
    flag.positions[0, 1] = np.nan
    with pytest.raises(ValueError, match="finite"):
        audit_motion(mesh)
