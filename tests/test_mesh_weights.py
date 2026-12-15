"""Authored weights survive storage, topology changes, placement, skinning and inspection."""
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, box, join, mesh
from greenware.bundle.frame import from_gltf
from greenware.bundle.read import read_bundle
from greenware.draw.merge import draw_level
from greenware.record.binary import BinaryReader
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

P = [[0, 0, 0], [.1, 0, 0], [0, 0, .1], [0, .1, 0], [2, 4, 8]]
F = [[0, 1, 2], [0, 3, 1]]
W = {"tail": [0, .5, 1, .7, 0], "base": [1, .5, 0, .3, 1]}


def _asset(**opts):
    a = Asset("fin")
    tail = a.bone("tail", at=(.25, 0, 0))
    a.bone("base", on=tail, at=(0, 0, .05))
    sheet = mesh(P, F, weights=W, **opts)
    a.part(sheet, on=tail, group="flap", material="cloth")
    return a


def _record(a):
    return a.to_record(source="0" * 64, params={})


def _draw(a):
    return draw_level(PartsRecord.model_validate(_record(a)), binary=BinaryReader(a.binary_bytes()))


def _shares(m):
    out = np.zeros((len(m.joints), 2))
    np.add.at(out, (np.arange(len(m.joints))[:, None], m.joints), np.rint(m.weights * 255))
    return out


@pytest.mark.parametrize("crease, vertices", [(None, 4), (30, 6)])
def test_the_split_follows_the_source_vertex_even_if_bone_order_is_reversed(crease, vertices):
    a = _asset(crease_deg=crease)
    level = _draw(a)
    p = level.primitives[0].mesh
    assert len(p.positions) == vertices
    assert level.skin_notes["authored_parts"] == [0]
    assert _record(a)["parts"][0]["shape"]["params"]["weights"]["bytes"] == 8 * len(P)
    source = np.linalg.norm(p.positions[:, None] - [.25, 0, 0] - np.array(P), axis=2).argmin(axis=1)
    np.testing.assert_array_equal(_shares(p), np.array([[0, 255], [127, 128], [255, 0], [178, 77]])[source])
    assert not np.any(p.joints[p.weights == 0])


def test_normal_input_and_unused_vertex_and_rigid_other_group():
    a = _asset(normals=[[0, -1, -1]] * 5)
    # Two parts in the same batch can make different choices at the same point.
    rec = _record(a)
    second = deepcopy(rec["parts"][0])
    second.update(id=1, group="still")
    second["shape"]["params"].pop("weights")
    second["shape"]["params"].pop("weight_bones")
    rec["parts"].append(second)
    rec["skin"] = [dict(rule="rigid", groups=["still"], bone="base")]
    level = draw_level(PartsRecord.model_validate(rec), binary=BinaryReader(a.binary_bytes()))
    m = level.primitives[0].mesh
    assert len(m.positions) == 8
    assert _shares(m)[:, 0].tolist() == [0, 127, 255, 178, 0, 0, 0, 0]
    assert level.skin_notes["groups"]["still"] == {"rule": "rigid", "bone": "base"}


@pytest.mark.parametrize("data, why", [
    ([], "mapping"), ({}, "mapping"), ({"bad/name": [1] * 5}, "name"),
    ({"a": [1] * 4}, "5"), ({"a": [[1]] * 5}, "5"),
    ({"a": [1, 1, float("nan"), 1, 1]}, "finite"),
    ({"a": [-.1] * 5, "b": [1.1] * 5}, "0"),
    ({"a": [1, 0, 1, 1, 1]}, "vertex 1"), ({"a": [.99] * 5}, "sum"),
    ({k: [.2] * 5 for k in "abcde"}, "four"),
])
def test_bad_weight_columns_are_refused_at_the_call(data, why):
    with pytest.raises(ValueError, match=why):
        mesh(P, F, weights=data)


def test_four_positive_shares_per_row_can_come_from_more_bones_in_the_mesh():
    a = Asset("fin")
    b = a.bone("z")
    for name in "abcde":
        a.bone(name, on=b)
    q = {name: np.array([0 if i == j else .25 for i in range(5)]) for j, name in enumerate("abcde")}
    a.part(mesh(P, F, weights=q), on=b, group="part", material="cloth")
    m = _draw(a).primitives[0].mesh
    assert m.joints.tolist() == [[2, 3, 4, 5], [1, 3, 4, 5], [1, 2, 4, 5], [1, 2, 3, 5]]
    np.testing.assert_array_equal(np.rint(m.weights * 255), [[64, 64, 64, 63]] * 4)


def test_conflicts_are_not_silently_reweighted():
    a = _asset()
    a.skin("flap", smooth=True)
    with pytest.raises(ValueError, match="flap.*weights"):
        _draw(a)
    a = _asset()
    rec = _record(a)
    rec["parts"][0]["shape"]["params"]["weight_bones"][1] = "lost"
    with pytest.raises(ValueError, match="lost"):
        PartsRecord.model_validate(rec)
    a = Asset("one")
    a.part(mesh(P, F, weights=W), group="flap", material="cloth")
    with pytest.raises(ValueError, match="weights.*bone"):
        _draw(a)


def test_boolean_cannot_silently_drop_mesh_weights():
    a = Asset("one")
    bone = a.bone("base")
    a.bone("tail", on=bone)
    with pytest.raises(ValueError, match="weights.*mesh"):
        a.part(join(mesh(P, F, weights=W), box(.1, .1, .1)), on=bone, group="flap", material="cloth")
        _draw(a)


@pytest.mark.parametrize("fault", ["bones", "descriptor", "missing", "stride", "total", "index", "repeat"])
def test_received_records_reject_malformed_weights(fault):
    a = _asset()
    rec = _record(a)
    params = rec["parts"][0]["shape"]["params"]
    raw = bytearray(a.binary_bytes())
    at = params["weights"]["offset"]
    if fault == "bones":
        params["weight_bones"] = ["base", "base"]
    elif fault == "descriptor":
        params["weights"]["offset"] += len(raw)
    elif fault == "missing":
        del params["weight_bones"]
    elif fault == "stride":
        params["weights"]["shape"] = [10, 1]
    elif fault == "total":
        raw[at + 4] = 0
    elif fault == "index":
        raw[at] = 2
    elif fault == "repeat":
        raw[at + 9] = raw[at + 8]
    from greenware.errors import GreenwareError

    with pytest.raises((GreenwareError, ValueError), match="weight"):
        draw_level(PartsRecord.model_validate(rec), binary=BinaryReader(raw))


def test_an_authored_sheet_poses_through_the_bundle_and_the_three_routes(workspace):
    Path("fin.gw.py").write_text(f"""from greenware import Asset, mesh, box

def build(p):
    a = Asset("fin")
    t = a.bone("tail")
    a.bone("base", on=t, at=(0,0,.05))
    a.part(box(.03,.03,.03), on=t, group="pin", material="metal")
    a.part(mesh({P}, {F}, weights={W}, crease_deg=30), on=t, group="leaf", material="cloth")
    a.slot("fabric", groups=["leaf"])
    return a
""", encoding="utf-8")
    result = three_ways("build", program="fin.gw.py")
    assert "bundle" in result, result
    b = read_bundle(workspace / result["bundle"])
    assert b.sidecar["skeleton"]["weights"]["authored_parts"] == [1]
    p, = [p for p in b.levels[0][1] if p.material == "cloth"]
    idx = np.linalg.norm(from_gltf(p.positions)[:, None] - np.array(P), axis=2).argmin(axis=1)
    np.testing.assert_array_equal(_shares(p)[:, 0], np.array([0, 127, 255, 178])[idx])
    assert sdk("check", bundle=result["bundle"])["ok"]

def test_simplifying_keeps_two_different_weights_on_coincident_edges(workspace):
    # A pair of hinged flaps meet at x=0. Projecting across that seam
    # would give both flaps the first triangle's bone.
    Path("pleat.gw.py").write_text("""import numpy as np
from greenware import Asset, mesh, simplify

def build(p):
    a = Asset("pleat")
    root = a.bone("crease")
    a.bone("flap", on=root)
    n = 12
    x, z = np.meshgrid(np.linspace(0, .15, n), np.linspace(0, .19, n))
    xyz = np.stack([x, 0*x, z], axis=-1).reshape(-1, 3)
    j = np.arange(n*n).reshape(n,n)[:-1,:-1].reshape(-1,1,1)
    f = (j + [[[0,1,n],[n,1,n+1]]]).reshape(-1,3)
    v = np.vstack((xyz - [.15,0,0], xyz))
    u = np.repeat([0.,1.], n*n)
    a.part(mesh(v,np.vstack((f,f+n*n)),weights={"crease":1-u, "flap":u},
                uv0=np.stack([x.ravel(),z.ravel()],axis=1).tolist()*2),
           group="leaf", material="paper", on=root)
    a.levels(2, leaf=simplify(.6))
    return a
""", encoding="utf-8")
    result = sdk("build", program="pleat.gw.py")
    assert "bundle" in result, result
    b = read_bundle(workspace / result["bundle"])
    assert b.sidecar["skeleton"]["weights"]["authored_far"] == "retained-vertex"
    assert len(b.levels) == 2
    assert len(b.levels[1][1][0].indices) < len(b.levels[0][1][0].indices)
    for _, (p,) in b.levels:
        seam = np.isclose(p.positions[:, 0], 0)
        assert set(p.joints[seam, 0]) == {0, 1}
        np.testing.assert_array_equal(p.joints[seam, 0] == 1, np.isclose(p.uv0[seam, 0], 0))
        assert np.all(p.weights[:, 0] == 1)


def test_lexical_ties_and_identical_data_do_not_depend_on_mapping_order():
    def packed(w):
        a = Asset("one")
        a.part(mesh(P, F, weights=w), group="cloth", material="calico")
        return _record(a), a.binary_bytes()
    assert packed(W) == packed(dict(reversed(W.items())))
