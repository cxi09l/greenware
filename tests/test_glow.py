"""MS-11. Light comes from the material, with the same energy at either distance."""
from pathlib import Path
import shutil

import numpy as np
from PIL import Image
import pytest

from greenware import Asset
from greenware.bundle.read import read_bundle, parse_glb
from greenware.matrix.compare import compare_materials, expected_materials
from greenware.record.schema import MaterialRecord
from helpers.three_ways import three_ways, sdk

FIXTURE = Path(__file__).parent / "fixtures" / "lantern.gw.py"
EXT = "KHR_materials_emissive_strength"


@pytest.fixture
def lamp(workspace):
    shutil.copy(FIXTURE, workspace)
    return FIXTURE.name


def _amber(rgb):
    r, g, b = np.moveaxis(rgb, -1, 0)
    return (r > 200) & (g > 105) & (g < r - 10) & (b < g - 15)


def test_lantern_glows_at_both_distances_and_can_switch_off(lamp):
    got = three_ways("build", program=lamp)
    assert "bundle" in got, got
    root = Path(got["bundle"])
    lit = np.asarray(Image.open(root / "sheet.png").convert("RGB"), dtype=int)
    assert _amber(lit).sum() > 200
    b = read_bundle(got["bundle"])
    assert len(b.levels) == 2
    for doc, _ in b.levels:
        assert doc["extensionsUsed"] == [EXT]
        mats = {m["name"]: m for m in doc["materials"]}
        assert "emissiveFactor" not in mats["paint"]
        assert mats["amber"]["emissiveFactor"] == [1., .34, .06]
        assert mats["amber"]["extensions"][EXT]["emissiveStrength"] == 2.4
        assert mats["pilot"]["extensions"][EXT]["emissiveStrength"] == 1.2
    assert b.sidecar["materials"]["amber"]["glow_strength"] == 2.4
    report = three_ways("measure", bundle=got["bundle"])
    assert {(row["material"], row["level"], row["glow_strength"]) for row in report["glow"]} == {
        (name, level, power) for name, power in [("amber", 2.4), ("pilot", 1.2)] for level in range(2)}
    assert three_ways("check", bundle=got["bundle"])["ok"]
    off = three_ways("build", program=lamp, params={"brightness": 0.})
    assert off["fingerprint"] != got["fingerprint"]
    dark = np.asarray(Image.open(root / "sheet.png").convert("RGB"), dtype=int)
    assert _amber(dark).sum() == 0
    assert np.mean(lit[_amber(lit)] - dark[_amber(lit)]) > 70
    assert all(r["glow_strength"] == 0. for r in sdk("measure", bundle=off["bundle"])["glow"])


def test_scene_keeps_the_glow_extension(lamp):
    scene = Path("lamps.scene.gw.py")
    scene.write_text('''from greenware import Scene

def build(p):
    s = Scene("lamps")
    one = s.asset("lantern.gw.py")
    s.place(one, at=(0,0,0))
    s.place(one, at=(1,0,0))
    return s
''', encoding="utf8")
    got = sdk("build", program=str(scene))
    assert "bundle" in got, got
    doc, _ = parse_glb((Path(got["bundle"]) / "lamps.scene.glb").read_bytes())
    assert doc["extensionsUsed"] == [EXT]
    assert sorted(m["extensions"][EXT]["emissiveStrength"] for m in doc["materials"]
                  if "emissiveFactor" in m) == [1.2, 2.4]


def test_matrix_checks_native_glow_even_for_an_importer_that_skips_it(lamp):
    b = read_bundle(sdk("build", program=lamp)["bundle"])
    fields = expected_materials(b)
    bad, checks = compare_materials({"materials": fields}, b)
    assert not bad and checks["glow"]["pilot"]["glow_strength"] == 1.2
    for key, wrong in [("glow_strength", 1.), ("glow", [1., .32, .06])]:
        fields = expected_materials(b)
        fields["amber"][key] = wrong
        assert any(key in m for m in compare_materials({"materials": fields}, b)[0])
        del fields["amber"][key]
        fields["amber"]["not_read"] = {key: "old importer"}
        assert any(key in m for m in compare_materials({"materials": fields}, b)[0])
    fields = expected_materials(b)
    row = fields["amber"]
    row["emission"] = [c * row["glow_strength"] for c in row.pop("glow")]
    del row["glow_strength"]
    bad, checks = compare_materials({"materials": fields}, b)
    assert not bad and checks["glow"]["amber"]["glow_strength"] == 2.4
    row["emission"][2] = 0
    assert any("emission" in m for m in compare_materials({"materials": fields}, b)[0])

    # Small differences in an RGB value can be visible after multiplication.
    material = next(m for m in b.levels[0][0]["materials"] if m["name"] == "amber")
    material["emissiveFactor"] = [.0006, 0, 0]
    material["extensions"][EXT]["emissiveStrength"] = 2000.
    fields = expected_materials(b)
    fields["amber"]["glow"] = [0., 0., 0.]
    assert any("emission" in m for m in compare_materials({"materials": fields}, b)[0])
    fields = expected_materials(b)
    fields["paint"].update(glow=[.5, .5, 1.], glow_strength=1.)
    assert any("paint" in m and "emission" in m for m in compare_materials({"materials": fields}, b)[0])


@pytest.mark.parametrize("args", [
    {"glow_strength": 2.}, {"glow": (1., .2)}, {"glow": (.2, .6, True)},
    {"glow": (1., 1., 1., .4)}, {"glow": (1., 1., float("nan"))},
    {"glow": (-.1, 0, 0)}, {"glow": (.1, 1.2, 0)},
    *({"glow": (1, 1, 1), "glow_strength": s} for s in [-2., False, float("inf"), 1e45, "4"])
])
def test_refuse_bad_glow_at_author_and_record_boundaries(args):
    a = Asset("test")
    with pytest.raises(ValueError, match="glow"):
        a.material("lamp", **args)
    with pytest.raises(ValueError):
        MaterialRecord.model_validate(args)
    assert a.material("lamp", glow="#ffc100") == "lamp"
    assert a._materials["lamp"]["glow_strength"] == 1.
