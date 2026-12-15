"""A manually drawn needle can sit on a stalk that carries wind values."""
import json
from pathlib import Path

import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.sheet import engine_views
from greenware.measure.surface import read_surfaces
from greenware.record.schema import PartsRecord
from greenware.view.scene import wind_roots
from helpers.three_ways import sdk


def test_wind_uses_emitted_feet_with_or_without_original_mesh_arrays(workspace):
    path = Path("programs/reed.gw.py")
    path.write_text('''from greenware import Asset, draw, mesh, ribbon, stem

def build(p):
    a = Asset("reed")
    root = a.part(stem(.7, .02), at=(0,0,.25), material="bark", group="stalk")
    leaf = draw(ribbon(.2, .07, bend=30))
    a.part(mesh(leaf.positions, leaf.indices, uv0=leaf.uv0), material="leaf", group="blade",
           on=root, along=.8)
    a.behaviour("wind")
    return a
''', encoding="utf-8")
    made = sdk("build", program=str(path))
    assert "error" not in made, made
    folder = Path(made["bundle"])
    b = read_bundle(folder)
    assert b.binary is not None
    record = PartsRecord.model_validate(json.loads((folder / "reed.parts.json").read_bytes()))
    measured, _ = read_surfaces(b, 0, record.parts)
    assert measured[1].own is not None
    expected = engine_views("godot", b)
    assert len(expected["views"]) == 3
    assert wind_roots(b).tolist() == pytest.approx([.25, .25])
    b.binary = None
    assert engine_views("godot", b) == expected
