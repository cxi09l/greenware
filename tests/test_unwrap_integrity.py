"""Texture choices must leave joins intact and refer to texels in the exported images."""
from __future__ import annotations

import json
from importlib.util import find_spec
from pathlib import Path

import pytest

from helpers.three_ways import every_route, sdk

pytestmark = pytest.mark.skipif(find_spec("xatlas") is None, reason="needs the optional unwrap extra")


def program(body):
    path = Path("programs/site.gw.py")
    path.write_text("""import numpy as np
from greenware import Asset, box, mesh, tube, drop, show_from

def build(p):
    a = Asset('site')
""" + body + "    return a\n", encoding="utf-8")
    return path.as_posix()


def build(body):
    result = sdk("build", program=program(body))
    assert "error" not in result, result
    return result


def test_rail_foot_is_a_row_of_stored_corners_even_after_repacking(workspace):
    parts = """    stand = a.part(box(.5,.5,.2), group="base", material="metal", at=(.75,-.3,.1), turn=32)
    a.part(tube(.55,.027,bend=20), group="rail", material="metal", on=stand, at=(0,0,.125))
    a.part(box(.04,.04,.04), group="pin", material="metal")
    a.levels(count=2, pin=drop(from_level=1))
"""
    for unwrap in ["", "    a.unwrap(['rail'], texels_per_metre=128)\n"]:
        result = build(parts + unwrap)
        assert len(result["levels"]) == 2
        whole = sdk("measure", bundle=result["bundle"])
        for i in (0, 1):
            measured = sdk("measure", bundle=result["bundle"], gap=["base", "rail"], level=i)
            assert measured["gap"]["metres"] == pytest.approx(.025, abs=1e-6), measured
            assert whole["levels"][i]["joins"]["largest_m"] == pytest.approx(.025, abs=1e-6)


def test_own_uvs_alone_have_a_working_recovery_and_mixed_images_name_only_the_packed_groups(workspace):
    own = """    a.part(mesh([(0,0,0),(1,0,0),(1,0,1),(0,0,1)], [(0,1,2),(0,2,3)],
                uv0=[(.1,.2),(.3,.2),(.3,.4),(.1,.4)]), group="sheet", material="paper")
"""
    err = every_route("build", program=program(own + "    a.unwrap(['sheet'], texels_per_metre=64)\n"))["error"]
    assert err["code"] == "BAD_RECORD" and "sheet" in err["message"] and "mesh_uvs" in err["next"]
    assert build(own + "    a.unwrap(['sheet'], texels_per_metre=64, mesh_uvs='unwrap')\n")
    result = build(own + """    a.part(box(.1,.1,.1), group="frame", material="wood")
    a.unwrap(["sheet", "frame"], texels_per_metre=64)
""")
    side = json.loads(Path(result["bundle"], "site.gw.json").read_bytes())
    assert side["uvs"]["images"][0]["groups"] == ["frame"]
    assert result["measures"]["uvs"][0]["groups"] == ["frame"]


@pytest.mark.parametrize("groups", [["sign"], ["base", "sign"]])
def test_a_hidden_ancestor_is_named_even_when_the_other_group_can_pack(workspace, groups):
    body = f"""    a.part(box(.4,.4,.4), group="base", material="paint")
    support = a.part(box(.2,.2,.2), group="support", at=(0,0,.3), material="paint")
    a.part(box(.2,.1,.1), group="sign", on=support, at=(0,0,.15), material="paper")
    a.part(box(.05,.05,.05), group="pin", material="paint")
    a.unwrap({groups!r}, texels_per_metre=80)
    a.levels(count=2, support=show_from(from_level=1), pin=drop(from_level=1))
"""
    err = sdk("build", program=program(body))["error"]
    assert err["code"] == "BAD_RECORD" and all(g in err["message"] for g in ("sign", "support"))
    assert "support" in err["next"]
    assert build(body.replace("support=show_from(from_level=1), ", ""))


def test_exported_base_and_metallic_maps_give_the_real_density_and_stretch(workspace):
    result = build("""    a.material("brick", base_map=np.full((128,128,3), 175, np.uint8),
               mr_map=np.full((512,128,3), 128, np.uint8))
    a.part(box(1,.125,.5), group="wall", material="brick", at=(0,0,.25))
    a.unwrap(["wall"], texels_per_metre=128, size=512)
""")
    measured = every_route("measure", bundle=result["bundle"])
    level = measured["uvs"][0]["levels"][0]
    assert level["layout"]["lowest"] == pytest.approx(128, abs=.01)
    assert level["lowest"] == pytest.approx(32, abs=.01) and level["highest"] == pytest.approx(64, abs=.01)
    assert level["groups"]["wall"]["lowest"] == level["lowest"]
    assert level["stretch"] == pytest.approx(4, abs=.01)
    maps = {r["map"]: r for r in level["maps"]}
    assert maps["base_map"]["lowest"] == pytest.approx(32, abs=.01)
    assert maps["mr_map"]["size"] == [128, 512]
    assert any("wall" in w and "128" in w and "512" in w for w in result["warnings"])


def test_a_bent_rail_stays_inside_its_image_at_a_far_level(workspace):
    result = build("""    a.part(tube(1.2,.05,bend=40), group="curved", material="paint", at=(.5,-.25,1.3), turn=33)
    a.part(box(.04,.04,.04), group="marker", material="marker")
    a.unwrap(["curved"], texels_per_metre=256)
    a.levels(count=2, marker=drop(from_level=1))
""")
    from greenware.bundle.read import read_bundle

    b = read_bundle(result["bundle"])
    image = b.sidecar["uvs"]["images"][0]
    assert len(b.levels) == 2
    far = sdk("measure", bundle=result["bundle"])["uvs"][0]["levels"][1]
    assert far["past_padding"] == 4, far
    assert any("padding" in w and "drop(from_level=1)" in w for w in result["warnings"]), result["warnings"]
    for _, prims in b.levels:
        uv = next(p.uv0 for p in prims if p.material == "paint") * image["size"]
        assert uv.min() >= 4 and uv.max() <= image["size"] - 4


def test_a_warning_about_hundreds_of_unwrapped_groups_leaves_room_for_the_report():
    from greenware.measure.uvs import _names

    names = [f"part_{n:03d}_" + "x" * 54 for n in range(500)]
    shown = _names(names)
    assert names[0] in shown and names[11] in shown and shown.endswith("and 488 more") and len(shown) < 850


@pytest.mark.parametrize("columns", [10, 84])
def test_the_chart_solver_ignores_float_noise_and_keeps_right_angles(columns):
    import numpy as np
    from greenware.draw.conformal import conformal

    # Both a small chart and one that needs the linear-storage solver.
    grid = np.array([(x, y) for y in range(4) for x in range(columns)], float)
    tri = np.array([t for y in range(3) for x in range(columns - 1)
                    for i in [columns * y + x] for t in [(i, i + 1, i + columns),
                                                         (i + 1, i + 1 + columns, i + columns)]])
    xyz = np.column_stack([grid[:, 0], np.zeros(len(grid)), grid[:, 1]])
    first = conformal(xyz, tri, grid)
    perturbed = grid + np.random.default_rng(42).normal(0, 1e-7, grid.shape)
    repeated = conformal(xyz, tri, perturbed)
    np.testing.assert_array_equal(repeated, first)
    a, b, c = first[tri[::2]].transpose(1, 0, 2)
    np.testing.assert_allclose(np.linalg.norm(b - a, axis=1), 1.0, atol=1e-7)
    np.testing.assert_allclose(((b - a) * (c - a)).sum(axis=1), 0.0, atol=1e-7)


@pytest.mark.parametrize(("images", "n"), [(1, 13), (18, 12)])
def test_images_take_a_share_of_the_report_only_when_the_whole_does_not_fit(workspace, images, n):
    result = build(f"""    for i in range({images}):
        groups = []
        for j in range({n}):
            name = f"tile_{{i}}_{{j}}_" + "a"*50
            groups.append(name)
            a.part(box(.05,.05,.02), at=(i*.1,j*.1,0), group=name, material="paint")
        a.unwrap(groups, texels_per_metre=128)
""")
    for answer in (result, sdk("measure", bundle=result["bundle"])):
        assert len(json.dumps(answer, separators=(",", ":"), ensure_ascii=False)) <= 32000
        summary = answer.get("measures", answer)
        if images == 1:
            assert len(summary["uvs"][0]["groups"]) == n and "groups_not_shown" not in summary["uvs"][0]
        else:
            assert summary["uvs_not_shown"] > 0 and len(summary["uvs"]) + summary["uvs_not_shown"] == images
            assert "full" in summary["rest"]
    full = sdk("measure", bundle=result["bundle"], detail="full")
    assert len(full["uvs"]) == images and all(len(r["groups"]) == n for r in full["uvs"])
