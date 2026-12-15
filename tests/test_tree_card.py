"""MV-04. A final crossed pair uses the full tree's actual projected cutouts."""
from io import BytesIO
from pathlib import Path
import shutil

import numpy as np
from PIL import Image
import pytest

from conftest import validate_glbs
from engines.common import keep
from greenware import Asset, card
from greenware.bundle.read import read_bundle
from helpers.three_ways import sdk, three_ways


def tree(workspace, **changes):
    name = "ridge_fir.gw.py"
    shutil.copy(Path(__file__).parent / "fixtures" / name, workspace)
    return three_ways("build", program=name, params=changes)


def test_a_cutout_pair_has_four_triangles_and_meets_measured_cover(workspace):
    result = tree(workspace)
    assert "bundle" in result, result
    folder = workspace / result["bundle"]
    bundle = read_bundle(folder)
    near, middle, far = bundle.sidecar["levels"]
    assert near["triangles"] > middle["triangles"] > far["triangles"] == 4
    assert 0 < near["detail_m"] < middle["detail_m"]
    assert far["card"]["pixels"] == 256
    doc, prims = bundle.levels[2]
    stand, = prims
    assert stand.material == far["card"]["material"]
    assert len(stand.positions) == 8
    assert np.unique(stand.normals, axis=0).shape == (2, 3)
    mat, = doc["materials"]
    assert mat["doubleSided"] and mat["alphaMode"] == "MASK" and mat["alphaCutoff"] == .5
    img = Image.open(BytesIO(stand.base_image)).convert("RGBA")
    pixels = np.asarray(img)
    for panel in np.hsplit(pixels, 2):
        assert .1 < (panel[..., 3] > 127).mean() < .85
        assert np.any(panel[..., 1] > panel[..., 0])
        assert not panel[:, :2, 3].any() and not panel[:, -2:, 3].any()
    measured = sdk("measure", bundle=str(folder), detail="full")
    assert measured["levels"][2]["cover"]["against_level_0"]["relative_difference"] <= .30
    assert sdk("check", bundle=str(folder))["ok"]
    reports = validate_glbs(sorted(folder.glob("*.glb")))
    assert len(reports) == 3 and all(not r["warnings"] and not r["errors"] for r in reports), reports
    path = workspace / "fir-card.png"
    path.write_bytes(stand.base_image)
    keep("MV-04", {"tree.png": folder / "sheet.png", "card.png": path, "measured.json": measured})


def test_a_bad_card_target_is_reported_instead_of_replacing_the_good_tree(workspace):
    result = tree(workspace)
    assert "bundle" in result, result
    folder = Path(result["bundle"])
    files = {p: p.read_bytes() for p in folder.glob("*") if p.is_file()}
    failed = sdk("build", program="ridge_fir.gw.py", params={"cover": .0001})
    assert "error" in failed and "cover" in str(failed), failed
    assert files == {p: p.read_bytes() for p in folder.glob("*") if p.is_file()}


@pytest.mark.parametrize("size", [True, 2, 4096, 94.5])
def test_the_image_size_is_per_view(size):
    with pytest.raises(ValueError, match="pixels"):
        card(pixels=size)


def test_a_stand_in_represents_the_whole_tree():
    with pytest.raises(ValueError, match="last=card"):
        Asset("fir").levels(2, leaf=card())


@pytest.mark.parametrize("reverse", [False, True])
def test_crossed_planes_do_not_open_a_closed_part_or_receive_its_uvs(workspace, reverse):
    program = "spire.gw.py"
    Path(program).write_text('''from greenware import Asset, card, tube
PARAMS = {"reverse": False, "limit": .35}
def build(p):
    a = Asset("spire")
    parts = [("trunk", tube(1., .09)), ("crown", tube(1., (.31, .08), at=(0,0,.7)))]
    for g, s in (parts[::-1] if p.reverse else parts):
        a.part(s, group=g, material="bark")
    a.unwrap(["trunk"], texels_per_metre=64)
    a.levels(2, last=card(pixels=128))
    a.targets(closed=["trunk", "crown"], cover_by_band=p.limit)
    return a
''', encoding="utf8")
    result = sdk("build", program=program, params={"reverse": reverse})
    assert "bundle" in result, result
    measured = sdk("measure", bundle=result["bundle"], detail="full")
    assert measured["levels"][1]["closure"] == {}
    assert [t["group"] for t in measured["targets"] if t["name"] == "closed"] == ["trunk", "crown"]
    (near,) = measured["uvs"][0]["levels"]
    assert list(near["groups"]) == ["trunk"]
    failed = sdk("build", program=program, params={"reverse": reverse, "limit": .001})
    assert "omit levels()" in failed["error"]["message"]
