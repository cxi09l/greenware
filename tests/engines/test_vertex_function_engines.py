"""M2-06: a value and colours that a function gave each vertex reach every engine, at every far level, as named values
and COLOR_0 already do: every corner compared with the bundle, value by value. The value follows the normal too, so
it differs between the copies of a vertex on a seam."""
import json
from pathlib import Path

import pytest

from engines.common import through

PROGRAM = """import numpy as np

from greenware import Asset, bevel, box, cylinder, drop, geom, sweep

HEIGHT = 0.64


def wet(positions, normals):
    # Height, and a share of the normal, so the two copies of a seam's vertex hold different values and an engine
    # that swapped them would be caught.
    return positions[:, 2] / HEIGHT + 0.25 * normals[:, 0] + 0.125 * normals[:, 1]


def stain(positions, normals):
    up = positions[:, 2] / HEIGHT
    return np.column_stack([0.25 + 0.5 * up, np.full(len(up), 0.3), 0.75 - 0.5 * up])


def build(p):
    a = Asset("wet_sleeve")
    path = [(0, 0, 0), (0, 0, 0.2), (0, 0.02, 0.4), (0, 0, 0.6)]
    sleeve = a.part(sweep(geom.profile_circle(0.06), path, scale=[(1, 1), (0.95, 0.9), (0.9, 0.85), (1, 0.95)],
                          round_ends=(0, 0.04)),
                    group="sleeve", material="cloth", at=(0.2, 0, 0.1), turn=(0, 0, 30), values={"wet": wet},
                    colors=stain)
    a.part(bevel(cylinder(0.07, 0.03), 0.006, segments=2), group="cuff", material="cloth", on=sleeve,
           values={"wet": wet})
    for i in range(3):
        a.part(box(0.012, 0.012, 0.012, at=(0, -0.065, 0.1 + 0.1 * i)), group="buttons", material="metal",
               on=sleeve, values={"wet": wet})
    a.levels(count=3, buttons=drop(from_level=1))
    return a
"""

ENGINES = [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("unreal", "unity", "godot", "blender", "three")]


@pytest.mark.engine
@pytest.mark.parametrize("engine", ENGINES)
def test_a_wet_sleeve_lands_alike_at_every_level(workspace, engine):
    program = Path("programs/wet_sleeve.gw.py")
    program.write_text(PROGRAM, encoding="utf-8")
    report = through(engine, str(program), "M2-06/wet-sleeve")
    checks = report["checks"]
    assert len(json.loads(Path(report["receipt"]).read_bytes())["levels"]) == 3
    assert checks["unmatched"] == 0 and checks["facing"] == 1
    assert checks["values_worst"]["wet"] <= 1e-6, checks["values_worst"]
    for level in ("1", "2"):
        assert checks["levels"][level]["values_worst"]["wet"] <= 1e-6, checks["levels"][level]
    assert checks["triangles"]["color_corners"] > 0, checks["triangles"]
