"""A patch with its own joint rows can be kept intact alongside a reduction."""
from pathlib import Path

import numpy as np

import greenware
from helpers.three_ways import sdk


SLEEVE = """from greenware import Asset, drop, mesh

def build(p):
    a = Asset("sleeve")
    root = a.bone("arm")
    a.bone("forearm", on=root)
    points = [[0,0,0], [.1,0,0], [0,0,.12], [0,0,0], [0,0,.12], [-.1,0,0]]
    # The two sides of the seam coincide but follow different bones.
    for i, name in enumerate(("hinge", "hem", "seam")):
        part = mesh(points, [[0,1,2],[3,4,5]],
                    weights={"arm": [1., .74, 1., 0., 0., .2],
                             "forearm": [0., .26, 0., 1., 1., .8]}, weight_bits=16)
        a.part(part, on=root, group=name, at=(0, .01*i, 0), material="paper")
    a.levels(3, hinge="keep", hem=drop(2), seam=drop(1))
    return a
"""


def test_authored_keep_and_late_drop_retain_both_sides_of_a_weighted_seam(workspace):
    Path("sleeve.gw.py").write_text(SLEEVE, encoding="utf-8")
    result = sdk("build", program="sleeve.gw.py")
    assert result.get("bundle"), result
    levels = [greenware.read(result["bundle"], level=i) for i in range(3)]
    assert [len(b.parts) for b in levels] == [3, 2, 1]
    for i, level in enumerate(levels):
        for group in (["hinge", "hem", "seam"], ["hinge", "hem"], ["hinge"])[i]:
            part, source = level.part(group), levels[0].part(group)
            for name in ("positions", "normals", "indices", "joints", "weights"):
                np.testing.assert_array_equal(getattr(part, name), getattr(source, name))
            ids = np.flatnonzero(np.all(part.positions[:, [0, 2]] == 0, axis=1))
            assert len(ids) == 2
            dominant = part.joints[ids, np.argmax(part.weights[ids], axis=1)]
            assert sorted(dominant) == [0, 1]
    assert sdk("check", bundle=result["bundle"])["ok"]
