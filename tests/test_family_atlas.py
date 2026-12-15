"""MS-19. The same family images across assets, and UVs actually read back from the delivered meshes."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import shutil

import numpy as np
import pytest
from PIL import Image

from greenware import Asset
from greenware.bundle.read import read_bundle
from helpers.three_ways import sdk, three_ways

KIT = Path(__file__).parent / "fixtures" / "atlas"


@pytest.fixture
def kit(workspace):
    shutil.copytree(KIT, workspace / "kit")
    return workspace / "kit"


def _build(name="arcade", **params):
    return three_ways("build", program=f"kit/{name}.gw.py", params=params)


def test_identical_atlas_and_one_draw_across_the_family(kit):
    first, other = _build(strict=True), _build("kiosk", strict=True)
    assert "bundle" in first and "bundle" in other, (first, other)
    a, b = [read_bundle(got["bundle"]) for got in (first, other)]
    assert a.sidecar["families"]["promenade"]["digest"] == b.sidecar["families"]["promenade"]["digest"]
    (left,), (right,) = a.levels[0][1], b.levels[0][1]
    assert left.base_image == right.base_image and left.base_image
    assert a.sidecar["atlases"] == b.sidecar["atlases"]
    measured = three_ways("measure", bundle=first["bundle"], detail="full")
    assert {row["group"] for row in measured["texel_density"]} == {"awning","trim"}
    for row in measured["texel_density"]:
        assert row["lowest"] == pytest.approx(32, abs=.001)
        assert row["highest"] == pytest.approx(32, abs=.001)
    assert all(t["passed"] for t in measured["targets"])
    assert three_ways("check", bundle=first["bundle"])["ok"]
    replacement = _build(swap=True, strict=True)
    changed = read_bundle(replacement["bundle"])
    p, = changed.levels[0][1]
    assert p.base_image != left.base_image
    for attr in ("indices", "positions", "normals", "uv0"):
        assert np.array_equal(getattr(left, attr), getattr(p, attr))
    assert changed.sidecar["atlases"] == a.sidecar["atlases"]


def test_measure_after_packing_maps_the_same_image_corners_for_each_region(kit):
    original = read_bundle(_build(packed=False)["bundle"])
    packed = read_bundle(_build()["bundle"])
    meta = packed.sidecar["atlases"]["street"]
    both, = packed.levels[0][1]
    actual = np.asarray(Image.open(BytesIO(both.base_image)).convert("RGBA"))
    loc = packed.sidecar["values"]["part"]
    ids = both.uv_sets[loc["set"]][:, "xy".index(loc["channel"])]
    for i, single in enumerate(original.levels[0][1]):
        source = np.asarray(Image.open(BytesIO(single.base_image)).convert("RGBA"))
        x,y,w,h = meta["regions"][single.material]
        assert np.array_equal(source, actual[y:y+h, x:x+w])
        padded = np.pad(source, ((4,4),(4,4),(0,0)), mode="wrap")
        assert np.array_equal(padded, actual[y-4:y+h+4, x-4:x+w+4])
        unpacked = (both.uv0[ids==i]*meta["size"] - [x,y]) / [w,h]
        np.testing.assert_allclose(unpacked, single.uv0, atol=1e-6)


@pytest.mark.parametrize("fault, needle", [("pixel","8, 7"), ("finish","roughness")])
def test_palette_can_warn_or_be_a_hard_target(kit, fault, needle):
    passed = _build()
    assert "bundle" in passed, passed
    warned = _build(fault=fault)
    assert "bundle" in warned and needle in str(warned["warnings"]), warned
    old = read_bundle(warned["bundle"]).generation
    bad = _build(fault=fault, strict=True)
    assert bad["error"]["code"] == "TARGET_FAILED" and needle in str(bad)
    assert read_bundle(warned["bundle"]).generation == old


def test_density_uses_delivered_metres_and_untextured_targets_cannot_pass(kit):
    failed = _build(module=2., strict=True)
    assert failed["error"]["code"] == "TARGET_FAILED" and "16" in str(failed)
    program = 'from greenware import Asset, box\ndef build(p):\n    a=Asset("bare")\n    a.part(box(1,1,1), group="part", material="stone")\n    a.targets(texels_per_metre=(10,20))\n    return a\n'
    got = sdk("build", program="kit/bare.gw.py", text=program)
    assert got["error"]["code"] == "TARGET_FAILED" and "map" in str(got["error"])


def test_refused_swap_or_overfull_atlas_leaves_no_material_or_binary():
    tile = np.zeros((8, 8, 3), dtype=np.uint8)
    a = Asset("sign")
    for opts, hint in [({"replace":{"item":tile[:3]}}, "same size"), ({"gutter":0}, "gutter"),
                       ({"replace":{"missing":tile}}, "missing"), ({"gutter":2048}, "fit")]:
        with pytest.raises(ValueError, match=hint):
            a.atlas("paint", {"item":tile}, **opts)
        assert not a.binary_bytes()
    assert a.atlas("paint", {"item":tile}) == "paint"


@pytest.mark.parametrize("key", ["quilt", "panels", "brushed-metal", "bark", "stone", "dither"])
def test_copy_the_seeded_texture_examples(key):
    from greenware.guide.catalog import entries_by_id

    entry = entries_by_id()["technique:texture-" + key]
    source = entry["example"]

    def pixels(recipe):
        asset = Asset("tile")
        exec(recipe, {"asset": asset})
        assert key.replace("-", "_") in asset.to_record(source="", params={})["materials"]
        return np.asarray(Image.open(BytesIO(asset.binary_bytes())).convert("RGB"))

    a = pixels(source)
    assert a.shape == (128, 128, 3) and a.std(axis=(0, 1)).max() > 5
    assert np.array_equal(a, pixels(source))
    assert not np.array_equal(a, pixels(source.replace("default_rng(17)", "default_rng(19)")))


def test_region_layout_is_reproducible_and_the_reader_rejects_wrong_rectangles():
    from greenware import box
    from greenware.record.schema import PartsRecord

    a = Asset("facade")
    images = {k: np.full((h, w, 3), h, np.uint8) for k, w, h in [
        ("one", 4, 16), ("three", 23, 9), ("two", 4, 16)]}
    a.atlas("a", images)
    a.atlas("b", dict(reversed(list(images.items()))))
    a.parts(box(1,1,1), group="frame", material="a", region="one", at=[(0,0,0), (2,0,0)])
    raw = a.to_record(source="facade.gw.py", params={})
    assert raw["materials"]["a"] == raw["materials"]["b"]
    PartsRecord.model_validate(raw)
    for name in ("unknown", None):
        raw["parts"][1]["region"] = name
        with pytest.raises(ValueError, match="region="):
            PartsRecord.model_validate(raw)
    raw["parts"][1]["region"] = "one"
    regions = raw["materials"]["a"]["atlas"]["regions"]
    regions["one"] = regions["two"]
    with pytest.raises(ValueError, match="layout"):
        PartsRecord.model_validate(raw)


def test_a_swatch_is_a_colour_and_its_finish_together(kit):
    text = '''import numpy as np
from greenware import Asset, box
PARAMS = {"bad": False}
def build(p):
    a = Asset("metals")
    a.palette({"saffron": {"color": "#ffaa00", "roughness": .2, "metallic": 1.},
               "indigo": {"color": "#225590", "roughness": .6, "metallic": 0.}})
    base = np.full((20, 40, 3), [255,170,0], np.uint8)
    mr = np.full((20, 40, 3), [0, 51,255], np.uint8)
    if p.bad:
        mr[18,37] = [0,153,0]
    a.atlas("sign", {"letter": base}, mr_maps={"letter": mr})
    a.part(box(2,1,1), group="type", material="sign", region="letter")
    a.targets(palette=True)
    return a
'''
    ok = sdk("build", program="kit/metals.gw.py", text=text)
    assert "bundle" in ok, ok
    rows = sdk("measure", bundle=ok["bundle"])["texel_density"]
    assert [r["map"] for r in rows] == ["base_map", "mr_map"]
    assert rows[0]["lowest"] == pytest.approx(20.)
    assert rows[0]["highest"] == pytest.approx(np.sqrt(800.))
    got = sdk("build", program="kit/metals.gw.py", params={"bad": True})
    assert got["error"]["code"] == "TARGET_FAILED" and "sign.letter pixel (37, 18)" in str(got)


def test_a_solid_material_can_also_miss_its_palette(kit):
    text = '''from greenware import Asset, box
def build(p):
    a = Asset("door")
    a.palette({"trim": {"color": "#157381", "roughness": .5, "metallic": 0}})
    a.material("rail", base_color="#157381", roughness=.5)
    a.material("border", base_color="#157382", roughness=.5)
    a.part(box(1,1,1), group="edge", material="border")
    a.part(box(1,1,1), group="top", material="rail", at=(0,0,2))
    a.targets(palette=True, warn=["palette"])
    return a
'''
    ok = sdk("build", program="kit/door.gw.py", text=text)
    assert "bundle" in ok and "border" in str(ok["warnings"]) and "rail" not in str(ok["warnings"]), ok
    assert "157382" in str(ok["warnings"])


def test_atlas_after_unwrap_measures_the_original_charts_and_the_real_pixels(kit):
    pytest.importorskip("xatlas")
    text = '''import numpy as np
from greenware import Asset, box
def build(p):
    a = Asset("entry")
    faces = {name:np.zeros((128,128,3), np.uint8) for name in ("wall","vent")}
    a.atlas("brick", faces)
    for i, name in enumerate(faces):
        a.part(box(1,1,1), group=name, material="brick", region=name, at=(i*2,0,0))
        a.unwrap([name], size=128, texels_per_metre=24)
    a.targets(texels_per_metre=(23,25))
    return a
'''
    ok = sdk("build", program="kit/entry.gw.py", text=text)
    assert not ok.get("warnings") and "bundle" in ok, ok
    result = sdk("measure", bundle=ok["bundle"], detail="full")
    for row, density in zip(result["uvs"], result["texel_density"], strict=True):
        assert row["levels"][0]["lowest"] == pytest.approx(24, abs=.0001)
        assert row["levels"][0]["overlapping_texels"] == 0
        assert density["lowest"] == pytest.approx(24, abs=.0001)
        assert density["size"] != [128, 128]


def test_a_thin_visible_overlap_of_different_size_maps_cannot_hide_a_wrong_finish(kit):
    text = '''import numpy as np
from greenware import Asset, box
def build(p):
    a = Asset("ticket")
    a.palette({"ink": {"color": "#ff0000", "roughness": .2, "metallic": 0.}})
    base = np.array([[[255,0,0,255], [0,0,0,0]]], np.uint8)
    mr = np.array([[[0,51,0], [0,204,0], [0,51,0]]], np.uint8)
    a.material("ink", base_map=base, mr_map=mr, alpha_mode="MASK")
    a.part(box(1,1,1), group="paper", material="ink")
    a.targets(palette=True)
    return a
'''
    bad = sdk("build", program="kit/ticket.gw.py", text=text)["error"]
    assert bad["code"] == "TARGET_FAILED"
    assert "pixel (0, 0)" in bad["message"] and "mr_map pixel (1, 0)" in bad["message"]


def test_recovery_of_tiled_mesh_coordinates_requires_replacing_the_authors_uvs(kit):
    pytest.importorskip("xatlas")
    text = '''import numpy as np
from greenware import Asset, mesh
PARAMS = {"fix": False}
def build(p):
    a = Asset("letter")
    a.atlas("print", {"ink": np.zeros((64,64,3), np.uint8)})
    a.part(mesh([(0,0,0),(1,0,0),(1,0,1)], [(0,1,2)], uv0=[(0,0),(2,0),(2,2)]),
           group="type", material="print", region="ink")
    if p.fix:
        a.unwrap(["type"], size=64, texels_per_metre=32, mesh_uvs="unwrap")
    return a
'''
    bad = sdk("build", program="kit/letter.gw.py", text=text)["error"]
    assert bad["code"] == "BAD_RECORD" and 'mesh_uvs="unwrap"' in bad["next"]
    good = sdk("build", program="kit/letter.gw.py", params={"fix": True})
    assert "bundle" in good, good
