"""M2-12. The closest point is on a triangle of the same part, in the full rest pose."""
from pathlib import Path
import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from conftest import validate_glbs
from greenware.bundle.read import read_bundle
from helpers.three_ways import sdk, three_ways


def test_one_rig_at_three_distances(workspace):
    shutil.copy(Path(__file__).parent / "fixtures" / "ranger.gw.py", workspace)
    result = three_ways("build", program="ranger.gw.py")
    assert "bundle" in result, result
    folder = workspace / result["bundle"]
    b = read_bundle(folder)
    assert len(b.skin.bones) == 17 and len(b.levels) == 3
    counts = [sum(len(p.indices) for p in prims) for doc, prims in b.levels]
    assert 9000 <= counts[0] <= 11500 and counts[0] > counts[1] > counts[2] and counts[2] < 2000, counts
    for doc, prims in b.levels:
        one, = doc["skins"]
        assert [doc["nodes"][i]["name"] for i in one["joints"]] == [bone.name for bone in b.skin.bones]
        assert all(n["skin"] == 0 for n in doc["nodes"] if "mesh" in n)
        assert len(doc["animations"]) == 1
        for part in prims:
            assert part.joints.max() < 17
            assert np.all(np.rint(part.weights * 255).sum(axis=1) == 255)
            np.testing.assert_allclose(part.weights.sum(axis=1), 1.0, atol=1e-6)
    reports = validate_glbs(sorted(folder.glob("*.glb")))
    assert len(reports) == 3 and all(r["errors"] == r["warnings"] == 0 for r in reports), reports
    assert sdk("check", bundle=result["bundle"])["ok"]
    pictures = sdk("picture", bundle=result["bundle"], kind="distances")
    rows = [t for t in pictures["tiles"] if "pose" in t]
    assert [(t["pose"], t["level"]) for t in rows] == [(p, k) for p in ("rest", "test") for k in range(3)]
    assert len({r["width_m"] for r in rows}) == 1
    from engines.common import keep
    keep("M2-12", {"distances.png": Path(pictures["pictures"][0]), "ranger.png": folder / "sheet.png"})


def test_an_unchanged_skinned_level_stops_the_chain_and_names_a_late_drop(workspace):
    Path("trim.gw.py").write_text("""from greenware import Asset, box, drop
PARAMS = {"start": 1}

def build(p):
    a = Asset("trim")
    b = a.bone("hips")
    a.part(box(.1,.1,.1), group="body", on=b, material="cloth")
    a.part(box(.1,.02,.02, at=(0,.05,0)), group="belt", on=b, material="cloth")
    a.levels(3, belt=drop(from_level=p.start))
    return a
""", encoding="utf8")
    good = sdk("build", program="trim.gw.py")
    folder = workspace / good["bundle"]
    assert [x["triangles"] for x in read_bundle(folder).sidecar["levels"]] == [24, 12]
    bad = sdk("build", program="trim.gw.py", params={"start": 2})["error"]
    assert bad["code"] == "BAD_RECORD" and "belt drops from level 2" in bad["message"]
    assert [x["triangles"] for x in read_bundle(folder).sidecar["levels"]] == [24, 12]


def test_an_undropped_limb_can_get_coarser(workspace):
    Path("limb.gw.py").write_text("""from greenware import Asset, sphere

def build(p):
    a = Asset("limb")
    b = a.bone("head")
    a.part(sphere(.18), group="face", on=b, material="skin")
    a.levels(3)
    return a
""", encoding="utf8")
    result = sdk("build", program="limb.gw.py")
    one, two, far = read_bundle(workspace / result["bundle"]).sidecar["levels"]
    assert one["triangles"] > two["triangles"] > far["triangles"]
    assert 0 < one["detail_m"] < two["detail_m"]


def test_far_weights_mix_across_faces_edges_and_seams():
    from greenware.draw.transfer import from_surface

    full = SimpleNamespace(positions=np.array([[0, 0, 0], [4, 0, 0], [0, 4, 0]], float),
                           indices=np.array([[1, 1, 1], [0, 1, 2]]),
                           joints=np.array([[i, 0, 0, 0] for i in range(3)]),
                           weights=np.array([[1., 0, 0, 0]] * 3))
    ids, weights = from_surface(full, np.array([[1, 1, 2], [2, -1, 1], [1, 1, 2], [5, -.1, 0]]))
    shares = np.zeros((4, 3))
    np.add.at(shares, (np.arange(4)[:, None], ids), weights)
    np.testing.assert_allclose(shares * 255, [[127, 64, 64], [128, 127, 0], [127, 64, 64], [0, 255, 0]],
                               atol=1e-5)


@pytest.mark.parametrize(("program", "detail"), [
    ("a.part(mesh([[0,0,0],[1,0,0],[0,1,0]], [[0,1,2]]), group='cape', on=b, material='cloth')", "simplify"),
    ("a.levels(2, cape=show_from(1))", "full-detail"),
])
def test_a_far_part_needs_a_full_detail_surface(workspace, program, detail):
    rule = "a.levels(2)"
    if program.startswith("a.levels"):
        program, rule = "a.part(box(.1,.1,.1), group='cape', on=b, material='cloth')", program
    Path("coat.gw.py").write_text(f"""from greenware import Asset, box, mesh, show_from, sphere

def build(p):
    a = Asset("coat")
    b = a.bone("hips")
    a.part(sphere(.2), group="body", on=b, material="skin")
    {program}
    {rule}
    return a
""", encoding="utf8")
    answer = sdk("build", program="coat.gw.py")
    assert answer["error"]["code"] == "BAD_RECORD" and detail in answer["error"]["message"], answer
