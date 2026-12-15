"""Explicit local Studio partition and precision choices, with strict native readback."""
from copy import deepcopy
from dataclasses import replace
import json

import numpy as np
import pytest

from greenware.bundle.read import Bundle, ReadPrimitive, open_bundle
from greenware.errors import GreenwareError
from greenware.ops.roblox_adapt import restore_skin, snap_skin, split_plan
from greenware.ops.roblox_asset import asset_plan


def _strip(tmp_path, triangles=20_001):
    n = triangles + 2
    i = np.arange(n)
    positions = np.column_stack([i % 2, i / n, np.zeros(n)]).astype("f4")
    faces = np.stack([i[:-2], i[1:-1], i[2:]], axis=1).astype("u4")
    faces[1::2] = faces[1::2, ::-1]
    uv = positions[:, :2].copy()
    prim = ReadPrimitive("weave", positions, np.tile([0., 0., 1.], (n, 1)), uv, {0: uv, 1: uv}, faces,
                         swap_slot="banner", colors=np.tile([.1, .2, .3], (n, 1)))
    (tmp_path / "cloth.glb").write_bytes(b"synthetic storage id")
    side = {"asset": "cloth", "levels": [{"file": "cloth.glb"}], "switch": {"detail_px": 16},
            "values": {"height": {"set": 1, "channel": "y"}}}
    doc = {"materials": [{"name": "weave", "doubleSided": True}], "nodes": [{}]}
    return Bundle(tmp_path, side, [(doc, [prim])], "first")


def test_mesh_partition_has_exact_source_indices_attributes_and_explicit_identity(tmp_path):
    bundle = _strip(tmp_path)
    with pytest.raises(GreenwareError, match="ROBLOX_MESH_LIMIT"):
        asset_plan(bundle)
    plan, pieces = split_plan(bundle)
    src = bundle.levels[0][1][0]
    assert len(src.positions) == 20_003 and len(src.indices) == 20_001
    assert len(pieces) == plan["levels"][0]["mesh_parts"] == 2
    restored, indices = [], []
    for n, p in enumerate(plan["levels"][0]["primitives"], start=1):
        assert p["key"] == f"0//banner/weave/piece_{n}"
        assert p["role"] == "weave_TwoSided" and p["outfit"] == "banner"
        chunk = pieces[p["key"]]
        assert chunk["source"] == "0//banner/weave" and chunk["count"] == 2
        v = np.asarray(chunk["vertices"])
        assert len(v) <= 60_000
        tri = v[np.asarray(p["indices"]).reshape(-1, 3)]
        assert 0 < len(tri) <= 20_000
        np.testing.assert_array_equal(tri, src.indices[chunk["start"]:chunk["stop"]])
        restored.append(tri)
        indices.extend(v)
        for key, values in (("positions_m", src.positions), ("normals", src.normals),
                            ("uv0", src.uv0), ("colors", src.colors)):
            np.testing.assert_array_equal(p[key], values[v])
        np.testing.assert_array_equal(p["values"]["height"], src.uv_sets[1][v, 1])
    np.testing.assert_array_equal(np.vstack(restored), src.indices)
    assert len(indices) - len(set(indices)) == 2  # duplicated seam, no extra triangles
    short = _strip(tmp_path, 14)
    assert split_plan(short)[0] == asset_plan(short)
    revised, pinned = split_plan(short, counts={"0//banner/weave": 2})
    assert pinned.keys() == pieces.keys() and revised["levels"][0]["mesh_parts"] == 2
    with pytest.raises(ValueError, match="count"):
        split_plan(bundle, counts={"0//banner/weave": 1})
    with pytest.raises(ValueError, match="unknown"):
        split_plan(short, counts={"0//missing/weave": 2})
    with pytest.raises(ValueError, match="count"):
        split_plan(short, counts={"0//banner/weave": 15})
    for invalid in (True, 0, -1, 1.5, "2", 20_001):
        with pytest.raises(ValueError):
            split_plan(short, max_triangles=invalid)


def test_no_hidden_vertex_loss_or_identity_changes(tmp_path):
    bundle = _strip(tmp_path, 6)
    doc, meshes = bundle.levels[0]
    with pytest.raises(GreenwareError, match="identity"):
        split_plan(replace(bundle, levels=[(doc, meshes * 2)]), max_triangles=3)
    meshes[0].indices = meshes[0].indices[1:]
    with pytest.raises(ValueError, match="unused"):
        split_plan(bundle, max_triangles=3)


def _plan():
    item = {"key": "0//banner/weave", "positions_m": [[0, 0, 0]] * 3,
            "joints": [[1, 0, 0, 0], [2, 0, 3, 1], [0, 1, 0, 0]],
            "weights": [[.5, .5, 0., 0.], [.25, .25, .25, .25], [65534 / 65535, 1 / 65535, 0., 0.]]}
    return {"schema": "greenware-studio-1", "generation": "first", "skipped": ["full PBR"],
            "bones": list("abcd"), "levels": [{"primitives": [item], "skipped": ["full PBR"]}]}


def test_explicit_weights_are_reversible_without_mutation_even_after_json():
    original = _plan()
    plan, receipt = snap_skin(original)
    assert original == _plan()
    result = plan["levels"][0]["primitives"][0]
    before = original["levels"][0]["primitives"][0]
    assert result["joints"] == before["joints"]
    # Ties by joint identity, independent of input column order.
    after = np.asarray(result["weights"])
    expected = [[127, 128, 0, 0], [64, 64, 63, 64], [255, 0, 0, 0]]
    np.testing.assert_array_equal(np.rint(after * 255), expected)
    np.testing.assert_array_equal(np.minimum(255, np.floor(after * 256)), expected)
    report = receipt["parts"][result["key"]]
    assert report["zeroed"] == 1 and report["changed"] == 3
    assert report["max_error"] == float(abs(after - before["weights"]).max())
    assert report["max_sum_error_after"] < 1e-6
    assert receipt["before_sha256"] != receipt["after_sha256"]
    again, second = snap_skin(plan)
    assert again == plan and second["parts"][result["key"]]["changed"] == 0
    assert restore_skin(again, second) == plan
    assert restore_skin(again, json.loads(json.dumps(receipt))) == original
    assert plan == again and original == _plan()
    result["positions_m"][0][0] = 7
    assert original == _plan()
    with pytest.raises(ValueError, match="plan"):
        restore_skin(plan, receipt)
    with pytest.raises(ValueError, match="plan"):
        restore_skin({**again, "generation": "later"}, receipt)
    receipt["parts"][result["key"]]["rows"][0][1][0] += .1
    with pytest.raises(ValueError):
        restore_skin(again, receipt)


@pytest.mark.parametrize("field,row", [
    ("weights", [True, 0, 0, 0]), ("weights", [.8, .1, 0, 0]), ("weights", [-.1, 1.1, 0, 0]),
    ("weights", [float("nan"), 1, 0, 0]), ("weights", [1., 0.]),
    ("joints", [0, 0, 1, 2]), ("joints", [4, 1, 0, 0]), ("joints", [True, 1, 0, 0]),
])
def test_invalid_skin_cannot_be_repaired_silently(field, row):
    plan = _plan()
    plan["levels"][0]["primitives"][0][field][0] = row
    with pytest.raises(ValueError):
        snap_skin(plan)


def test_already_exact_integer_rows_and_static_plans_stay_exact():
    source = _plan()
    source["levels"][0]["primitives"][0]["weights"][0] = [1, 0, 0, 0]
    plan, receipt = snap_skin(source)
    assert restore_skin(plan, receipt) == source
    item = source["levels"][0]["primitives"][0]
    del item["weights"], item["joints"]
    source["bones"] = []
    static, report = snap_skin(source)
    assert static == source and not report["parts"]
    assert restore_skin(static, report) == source


@pytest.mark.engine
@pytest.mark.roblox
def test_studio_reads_both_skinned_pieces_and_keeps_strict_limits(tmp_path, monkeypatch):
    from greenware import build
    from greenware.ops.roblox_asset import verify
    from greenware.ops.roblox_native import observe

    monkeypatch.chdir(tmp_path)
    (tmp_path / "programs").mkdir()
    file = "programs/fold.gw.py"
    (tmp_path / file).write_text("""from greenware import Asset, mesh

def build(p):
    a = Asset("fold")
    pivot = a.bone("pivot", length=.15)
    a.bone("tip", on=pivot, length=.15)
    points = [[x, y, z] for z in (0, .3) for x, y in ((0, 0), (.2, 0), (.2, .1), (0, .1))]
    faces = [[0,2,1],[0,3,2],[4,5,6],[4,6,7],[0,1,5],[0,5,4],
             [1,2,6],[1,6,5],[2,3,7],[2,7,6],[3,0,4],[3,4,7]]
    w = [1 / 65535, .2, .3, .4, .5, .6, .7, .8]
    shape = mesh(points, faces, weights={"pivot": w, "tip": [1-v for v in w]}, weight_bits=16)
    a.part(shape, material="canvas", group="cloth", on=pivot)
    return a
""", encoding="utf-8")
    result = build(program=file)
    with open_bundle(tmp_path / result.bundle) as bundle:
        source = asset_plan(bundle)
        split, pieces = split_plan(bundle, counts={"0///canvas": 2})
        assert asset_plan(bundle) == source
    assert len(pieces) == 2
    for part in split["levels"][0]["primitives"]:
        order = pieces[part["key"]]["vertices"]
        for channel in ("joints", "weights"):
            original = source["levels"][0]["primitives"][0][channel]
            assert part[channel] == [original[i] for i in order]
    adapted, receipt = snap_skin(split)
    assert sum(info["zeroed"] for info in receipt["parts"].values()) > 0
    assert restore_skin(adapted, receipt) == split
    native, checks = observe(adapted, tmp_path)
    assert checks["bones"] == 2 and (tmp_path / "asset.rbxm").is_file()
    parts = native["levels"][0]["parts"]
    assert len(parts) == 2 and all(0 <= p["max_weight_error"] < 1e-5 for p in parts)
    parts[1]["max_weight_error"] = 1e-5
    with pytest.raises(GreenwareError, match="weights"):
        verify(adapted, native)
