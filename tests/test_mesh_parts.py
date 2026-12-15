"""Free-form colour belongs to the indexed corner and participates in output identity."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from greenware.bundle.ids import fingerprint, output_id
from greenware.matrix.corners import Corners, compare_triangles


def test_rgba_changes_both_geometry_ids_and_omitting_colour_keeps_legacy_ids():
    positions = np.eye(3, dtype=np.float32)
    p = SimpleNamespace(material="paint", positions=positions, normals=positions, uv_sets={},
                        uv0=np.zeros((3, 2)), indices=np.array([[0, 1, 2]]))

    def ids():
        return fingerprint([[p]], {}), output_id([[p]], {}, [[]])

    old = ids()
    p.colors = None
    assert ids() == old
    p.colors = np.ones((3, 4), dtype=np.float32)
    before = ids()
    for channel in range(4):
        p.colors[1, channel] = 0.25
        assert all(left != right for left, right in zip(before, ids()))
        p.colors[1, channel] = 1


def _coloured_triangle():
    return Corners(np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]),
                   np.tile([0., 0., 1.], (3, 1)), {0: np.array([[0., 0.], [1., 0.], [0., 1.]])},
                   np.array(["paint"]), color=np.array([[1., .3, .2, .45], [.2, 1., .3, .65], [.1, .2, 1., 1.]]))


@pytest.mark.parametrize("damage", ["absent", "empty", "nonfinite", "alpha", "swap", "rotate"])
def test_colour_must_match_at_the_same_triangle_corners(damage):
    bundle = _coloured_triangle()
    assert compare_triangles("blender", bundle, bundle)[0] == []
    color = bundle.color.copy()
    if damage == "absent":
        color = None
    elif damage == "empty":
        color = np.empty((0, 4))
    elif damage == "nonfinite":
        color[1, 0] = np.nan
    elif damage == "alpha":
        color[1, 3] = .1
    elif damage == "swap":
        color = color[:, [1, 0, 2, 3]]
    elif damage == "rotate":
        color = np.roll(color, 1, axis=0)
    issues, _ = compare_triangles("blender", replace(bundle, color=color), bundle)
    assert any("COLOR_0" in issue for issue in issues), issues



@pytest.mark.parametrize("with_normals", [True, False])
def test_degenerate_indexed_faces_are_refused_even_with_authored_normals(with_normals):
    from greenware import Asset, mesh
    from greenware.draw.merge import draw_level
    from greenware.record.binary import BinaryReader
    from greenware.record.schema import PartsRecord
    from greenware.errors import GreenwareError

    with pytest.raises((ValueError, GreenwareError), match="degenerate|zero.area"):
        a = Asset("flat")
        a.part(mesh([[0., 0., 0.], [1., 0., 0.], [2., 0., 0.]], [[0, 1, 2]],
                    normals=[[0., 0., 1.]] * 3 if with_normals else None), group="face", material="wood")
        record = PartsRecord.model_validate(a.to_record(source="s", params={}))
        draw_level(record, binary=BinaryReader(a.binary_bytes()))


@pytest.mark.parametrize("case", ["empty", "negative", "out_of_range", "float_index", "nan", "colors", "values",
                                  "mesh_vertices", "mesh_triangles"])
def test_indexed_array_limits_and_types(case):
    from greenware import mesh
    from greenware.record.limits import LIMITS

    positions, faces, options = np.eye(3), np.array([[0, 1, 2]]), {}
    if case == "mesh_vertices":
        positions = np.broadcast_to(positions[0], (LIMITS[case] + 1, 3))
    elif case == "mesh_triangles":
        faces = np.broadcast_to(faces, (LIMITS[case] + 1, 3))
    elif case == "empty":
        faces = faces[:0]
    elif case == "negative":
        faces[0, 0] = -1
    elif case == "out_of_range":
        faces[0, 0] = len(positions)
    elif case == "float_index":
        faces = faces.astype(np.float32)
    elif case == "colors":
        options["colors"] = np.ones((3, 4)) * 1.01
    elif case == "values":
        options["values"] = {"wear": np.ones((1, 3))}
    elif case == "nan":
        positions[0, 1] = np.nan
    with pytest.raises(ValueError):
        mesh(positions, faces, **options)


def test_parts2_aligned_arrays_rebuild_and_check_rejects_a_changed_companion(workspace):
    import hashlib
    import json
    from pathlib import Path
    import shutil
    from greenware.bundle.read import read_bundle
    from helpers.three_ways import three_ways

    shutil.copy2(Path(__file__).parent / "fixtures/freeform/vane.gw.py", workspace / "programs")
    built = three_ways("build", program="programs/vane.gw.py")
    assert built["asset"] == "vane"
    bundle = workspace / built["bundle"]
    record = json.loads((bundle / "vane.parts.json").read_text())
    binary = bundle / "vane.parts.bin"
    data = binary.read_bytes()
    assert record["greenware"] == "parts-2"
    assert record["binary"] == {"file": binary.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    shape = record["parts"][1]["shape"]["params"]
    for field in ("positions", "normals", "indices", "colors", "uv0"):
        desc = shape[field]
        assert desc["offset"] % 4 == 0 and desc["offset"] + desc["bytes"] <= len(data)
    written = read_bundle(bundle)
    paint = next(p for p, _, _ in written.at_rest(0) if p.material == "metal")
    np.testing.assert_array_equal(paint.colors[:, 3], [1, 1, .75, .5, .25, 1])
    assert len(np.unique(paint.positions, axis=0)) == 4 and len(paint.positions) == 6
    assert three_ways("check", bundle=built["bundle"])["ok"]
    edited = three_ways("build", program="programs/vane.gw.py", params={"alpha": .125})
    assert all(built[k] != edited[k] for k in ["output_id", "source", "fingerprint", "recipe_id"])
    damaged = bytearray(binary.read_bytes())
    damaged[-1] ^= 1
    binary.write_bytes(damaged)
    assert not three_ways("check", bundle=built["bundle"]).get("ok", False)


def test_crease_duplicates_every_authored_channel_with_its_vertex_and_uses_white_alpha():
    from greenware import Asset, mesh
    from greenware.draw.merge import draw_level
    from greenware.record.binary import BinaryReader
    from greenware.record.schema import PartsRecord

    p = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]])
    v = np.arange(4) * .125
    colors = np.column_stack([v, 1-v, v+.25])
    a = Asset("crease")
    a.part(mesh(p, [[0, 1, 2], [0, 3, 1]], colors=colors, values={"wear": v}, crease_deg=35, two_sided=True),
           group="edge", material="metal")
    record = PartsRecord.model_validate(a.to_record(source="test", params={}))
    m = draw_level(record, binary=BinaryReader(a.binary_bytes())).primitives[0].mesh
    assert len(m.positions) == 6
    for i, pos in enumerate(m.positions):
        (j,) = np.flatnonzero(np.all(p == pos, axis=1))
        np.testing.assert_array_equal(m.colors[i], [*colors[j], 1.])
        assert m.values["wear"][i] == v[j]
    assert np.all(np.isfinite(m.uv0))
    np.testing.assert_allclose(m.normals[m.indices].mean(axis=1), [[0, 0, 1], [0, 1, 0]])



def test_descriptor_boundaries_and_legacy_parts_records():
    import copy
    from greenware import Asset, box, mesh
    from greenware.record.binary import BinaryReader
    from greenware.record.schema import PartsRecord

    asset = Asset("legacy")
    asset.part(box(1, .5, .1), group="base", material="wood")
    old = asset.to_record(source="s", params={})
    assert old["greenware"] == "parts-2" and "binary" not in old and not asset.binary_bytes()
    assert PartsRecord.model_validate(old).model_dump(mode="json", exclude_none=True) == old
    asset.part(mesh(np.eye(3), [[0, 1, 2]]), group="paint", material="metal")
    modern = asset.to_record(source="s", params={})
    data = asset.binary_bytes()
    reader = BinaryReader(data, expected_bytes=len(data), expected_sha256=modern["binary"]["sha256"])
    pos = modern["parts"][1]["shape"]["params"]["positions"]
    for key, value in [("offset", 1), ("offset", len(data)), ("bytes", len(data) + 4), ("dtype", "u4"),
                       ("shape", [1, 9]), ("offset", -4)]:
        malformed = {**pos, key: value}
        with pytest.raises(ValueError):
            reader.read_array(malformed, expected_dtype="f4", expected_cols=3)
        rec = copy.deepcopy(modern)
        rec["parts"][1]["shape"]["params"]["positions"] = malformed
        with pytest.raises(ValueError):
            PartsRecord.model_validate(rec)
    for edits in [{"greenware": "parts-1"}, {"binary": None},
                  {"binary": {**modern["binary"], "file": "another.parts.bin"}}]:
        with pytest.raises(ValueError):
            PartsRecord.model_validate({**modern, **edits})
    with pytest.raises(ValueError, match="digest"):
        BinaryReader(data, expected_sha256="0" * 64)


def test_a_seam_value_cannot_borrow_the_paint_from_another_face():
    face = _coloured_triangle()
    # Two overlapping batches differ in UV0, per-vertex ink and RGBA.
    fields = {"ink": {"set": 1, "channel": "x"}}
    channels = np.repeat([[0., 0.], [1., 0.]], 3, axis=0)
    bundle = Corners(np.tile(face.position, (2, 1)), np.tile(face.normal, (2, 1)),
                     {0: np.concatenate([face.uv[0], 1-face.uv[0]]), 1: channels},
                     np.tile(face.material, 2), np.concatenate([face.color, 1-face.color]))
    assert compare_triangles("blender", bundle, bundle, fields)[0] == []
    wrong = replace(bundle, uv={0: bundle.uv[0], 1: np.roll(channels, 3, axis=0)})
    issues, _ = compare_triangles("blender", wrong, bundle, fields)
    assert any("named values" in why for why in issues)


def test_check_identifies_the_changed_vertex_and_channel(workspace):
    from pathlib import Path
    import shutil
    from helpers.three_ways import sdk

    shutil.copy2(Path(__file__).parent / "fixtures/freeform/vane.gw.py", workspace / "programs")
    built = sdk("build", program="programs/vane.gw.py")
    result = sdk("check", bundle=built["bundle"], params={"alpha": .125})
    assert not result["ok"]
    (change,) = [m for m in result["moved"] if m["value"] == "color0"]
    assert change["material"] == "metal" and change["moved"] == 1 and change["largest"] == .375



def test_crease_only_joins_faces_sharing_an_edge_and_unused_vertices_remain_finite():
    from greenware.draw.freeform import compute_normals_with_map

    p = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.],
                  [-1., 0., 0.], [0., -1., .2], [4., 5., 6.]])
    faces = [[0, 1, 2], [0, 3, 4]]
    _, normals, indices, original = compute_normals_with_map(p, faces, crease_deg=60)
    assert indices[0, 0] != indices[1, 0] and np.count_nonzero(original == 0) == 2
    assert not np.allclose(normals[indices[0, 0]], normals[indices[1, 0]])
    _, smooth, _, original = compute_normals_with_map(p, faces)
    assert np.isfinite(smooth).all() and np.array_equal(original, np.arange(6))



def test_refused_part_leaves_the_previous_binary_and_record_usable(monkeypatch):
    from greenware import Asset, box, mesh
    from greenware.record.limits import LIMITS

    a = Asset("partial")
    a.part(box(1, 1, 1), group="base", material="wood")
    prior = a.to_record(source="s", params={})
    part = mesh(np.eye(3), [[0, 1, 2]])
    with pytest.raises(ValueError):
        a.part(part, group="invalid name", material="metal")
    assert a.to_record(source="s", params={}) == prior
    monkeypatch.setitem(LIMITS, "binary_bytes", 40)  # positions fit, indices do not
    with pytest.raises(ValueError, match="limit"):
        a.part(part, group="edge", material="metal")
    assert a.binary_bytes() == b"" and a.to_record(source="s", params={}) == prior
