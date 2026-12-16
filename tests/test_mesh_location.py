"""Synthetic mesh faults locate generated geometry without changing it."""
import json
from pathlib import Path

import numpy as np
import pytest

from helpers.three_ways import every_route


def test_faults_name_operand_and_coordinates_on_every_route(workspace):
    src = workspace / "programs" / "cutout.gw.py"
    for triangle, expected in [("[[0,0,0],[2,0,0],[3,0,0]]", "zero-area"),
                               ("[[0,0,0],[2,0,0],[0,3,0]]", "boundary")]:
        src.write_text(f"""import numpy as np
from greenware import Asset, box, cut, mesh

def build(p):
    a = Asset("cutout")
    tool = mesh(np.array({triangle}, dtype=float), np.array([[0,1,2]]))
    a.part(cut(box(2,2,2), tool), group="housing", material="wood")
    return a
""", encoding="utf8")
        result = every_route("build", program="programs/cutout.gw.py")
        error = result["error"]
        assert error["code"] == "BAD_GEOMETRY"
        message = error["message"]
        assert "shape 2 of the cut" in message and expected in message
        assert "triangle 0" in message and " m" in message
        assert error["next"]


def test_localize_neighbors_even_when_positions_are_duplicated():
    from greenware.draw.mesh_faults import edge_fault

    t = np.array([[0,1,2],[3,4,5],[0,2,5],[1,5,2]])
    remap = np.array([0,1,2,0,1,5])
    # The two faces traverse the seam in the same direction.
    diagnostic = edge_fault(remap[t])
    assert diagnostic[0] == "same direction"
    assert set(diagnostic[1]) == {0,1}
    assert edge_fault(remap[t][[0,1,2,3]][:, [0,1,2]]) == diagnostic


def test_closed_tetrahedron_has_no_edge_fault():
    from greenware.draw.mesh_faults import edge_fault
    assert edge_fault(np.array([[0,2,1],[0,1,3],[0,3,2],[1,2,3]])) is None
