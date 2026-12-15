"""M1-05: pure-NumPy greenware.geom helpers and durable moving-part node keys."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from conftest import validate_glbs
from greenware import Asset, box, geom, hinge
from greenware.bundle.read import read_bundle
from greenware.draw.bones import bone_frames
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways


def _signed_area_2d(pts: np.ndarray) -> float:
    x, y = pts[:, 0], pts[:, 1]
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _signed_volume_3d(pos: np.ndarray, idx: np.ndarray) -> float:
    v0, v1, v2 = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    return float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)


def test_curves_and_parallel_frames():
    pts = geom.catmull_rom([(0, 0, 0), (1, 0, 0.5), (2, 1, 0.5), (3, 1, 0)], samples=25)
    assert pts.shape == (25, 3)
    np.testing.assert_allclose(pts[0], [0, 0, 0], atol=1e-12)
    np.testing.assert_allclose(pts[-1], [3, 1, 0], atol=1e-12)

    loop = geom.catmull_rom([(1, 0, 0), (0, 1, 0.3), (-1, 0, 0), (0, -1, -0.3)], samples=32, closed=True)
    T, N, B = geom.parallel_frames(loop, closed=True)
    assert T.shape == N.shape == B.shape == (32, 3)
    # Every station is orthonormal and right-handed: N x B == T.
    np.testing.assert_allclose(np.linalg.norm(T, axis=1), 1.0, atol=1e-10)
    np.testing.assert_allclose(np.linalg.norm(N, axis=1), 1.0, atol=1e-10)
    np.testing.assert_allclose(np.linalg.norm(B, axis=1), 1.0, atol=1e-10)
    np.testing.assert_allclose(np.cross(N, B), T, atol=1e-10)

    bez = geom.bezier([(0, 0, 0), (0, 1, 1), (1, 1, 0)], samples=17)
    assert bez.shape == (17, 3)
    np.testing.assert_allclose(bez[0], [0, 0, 0])
    np.testing.assert_allclose(bez[-1], [1, 1, 0])
    np.testing.assert_allclose(bez[8], [0.25, 0.75, 0.5])

    a = geom.arc(2.0, 0.0, 90.0, samples=9, center=(1, 2, 3), plane="xz")
    assert a.shape == (9, 3)
    np.testing.assert_allclose(a[0], [3.0, 2.0, 3.0], atol=1e-12)
    np.testing.assert_allclose(a[-1], [1.0, 2.0, 5.0], atol=1e-12)


def test_profiles_are_ccw_and_exact():
    r = geom.profile_rect(0.4, 0.2)
    assert r.shape == (4, 2) and _signed_area_2d(r) == pytest.approx(0.08)

    rb = geom.profile_rect(0.4, 0.2, bevel=0.02)
    assert rb.shape == (8, 2) and _signed_area_2d(rb) == pytest.approx(0.08 - 2 * 0.02 * 0.02)

    rr = geom.profile_rounded_rect(0.4, 0.2, radius=0.04, corner_steps=4)
    assert rr.shape == (20, 2) and _signed_area_2d(rr) > 0.07

    c = geom.profile_circle(0.5, sides=24)
    assert c.shape == (24, 2) and _signed_area_2d(c) == pytest.approx(math.pi * 0.25, rel=0.02)


def test_mesh_ops_mirror_winding_normals_and_uv():
    # Unit cube in +X octant [0.1..0.3, 0..0.2, 0..0.2]
    pos = np.array([
        [0.1, 0.0, 0.0], [0.3, 0.0, 0.0], [0.3, 0.2, 0.0], [0.1, 0.2, 0.0],
        [0.1, 0.0, 0.2], [0.3, 0.0, 0.2], [0.3, 0.2, 0.2], [0.1, 0.2, 0.2],
    ], dtype=np.float64)
    idx = np.array([
        [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
        [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6],
        [1, 2, 6], [1, 6, 5], [3, 0, 4], [3, 4, 7],
    ], dtype=np.uint32)
    orig_vol = _signed_volume_3d(pos, idx)
    assert orig_vol == pytest.approx(0.008)

    # Hard crease splits 8 cube corners into 24 sharp-shaded vertices.
    sp, sn, si = geom.compute_normals(pos, idx, crease_deg=45.0)
    assert len(sp) == 24 and len(si) == 12
    np.testing.assert_allclose(np.linalg.norm(sn, axis=1), 1.0, atol=1e-12)
    uv = geom.box_project_uv(sp, sn)
    assert uv.shape == (24, 2) and uv.min() >= -1e-12 and uv.max() <= 1.0 + 1e-12

    # Mirroring across X, Y, Z preserves positive signed volume (flips winding) and outward normals.
    for axis in ("x", "y", "z"):
        mp, mi, mn, muv = geom.mirror_mesh(sp, si, axis=axis, normals=sn, uv0=uv)
        assert _signed_volume_3d(mp, mi) == pytest.approx(orig_vol, abs=1e-12)
        np.testing.assert_allclose(np.linalg.norm(mn, axis=1), 1.0, atol=1e-12)
        assert muv.shape == uv.shape

    mp, mi, mn, muv = geom.mirror_mesh(sp, si, axis="x", normals=sn, uv0=uv)
    comb_p, comb_i, comb_n, comb_uv = geom.merge_meshes((sp, si, sn, uv), (mp, mi, mn, muv))
    assert len(comb_p) == 48 and len(comb_i) == 24
    assert _signed_volume_3d(comb_p, comb_i) == pytest.approx(2 * orig_vol, abs=1e-12)


def test_bone_world_frame_and_bone_toward_match_draw_bones():
    a = Asset("rig_helper")
    f_root = geom.bone_world_frame(None, at=(0, 0, 1.0), toward=(0.2, -0.3, 1.0))
    root = a.bone("root", at=(0, 0, 1.0), toward=(0.2, -0.3, 1.0), length=0.4)

    want_dir = np.array([1.0, 0.0, 0.0])  # aim child straight along world +X
    local_toward = geom.bone_toward(f_root, want_dir)
    f_arm = geom.bone_world_frame(f_root, toward=local_toward, parent_length=0.4)
    arm = a.bone("arm", on=root, toward=local_toward, length=0.3)

    want_hand = np.array([0.0, -1.0, -0.5])
    want_hand /= np.linalg.norm(want_hand)
    hand_toward = geom.bone_toward(f_arm, want_hand)
    a.bone("hand", on=arm, toward=hand_toward, length=0.15)
    a.part(box(0.05, 0.05, 0.05), group="m", material="skin", on=root)

    rec = PartsRecord.model_validate(a.to_record(source="0" * 64, params={}))
    frames = bone_frames(rec)
    # Each bone's +Z column in asset space matches the desired world direction.
    np.testing.assert_allclose(frames["root"], f_root, atol=1e-12)
    np.testing.assert_allclose(frames["arm"], f_arm, atol=1e-12)
    np.testing.assert_allclose(frames["arm"][:3, 2], want_dir, atol=1e-12)
    np.testing.assert_allclose(frames["hand"][:3, 2], want_hand, atol=1e-12)


def test_helper_built_asset_end_to_end_three_ways(workspace):
    prog = workspace / "programs" / "bracket.gw.py"
    prog.write_text(
        "import numpy as np\n"
        "from greenware import Asset, geom, mesh, sweep\n\n"
        "def build(p):\n"
        "    a = Asset('bracket')\n"
        "    a.material('anodized', base_color=geom.srgb_hex('#2B5B84'), metallic=0.85, roughness=0.3)\n"
        "    path = geom.catmull_rom([(0.0, 0.0, 0.0), (0.0, 0.0, 0.25), (0.18, 0.0, 0.35), (0.35, 0.0, 0.35)], samples=18)\n"
        "    prof = geom.profile_rounded_rect(0.06, 0.04, radius=0.008, corner_steps=3)\n"
        "    a.part(sweep(prof, path), group='arm', material='anodized')\n"
        "    # Mirrored custom wedge flanges using geom.compute_normals + mirror_mesh + merge_meshes\n"
        "    pos = np.array([[0.03, -0.04, 0.0], [0.12, -0.04, 0.0], [0.12, 0.04, 0.0], [0.03, 0.04, 0.0],\n"
        "                    [0.03, -0.04, 0.04], [0.03, 0.04, 0.04]], dtype=np.float64)\n"
        "    idx = np.array([[0, 2, 1], [0, 3, 2], [0, 1, 4], [2, 3, 5], [0, 4, 5], [0, 5, 3],\n"
        "                    [1, 2, 5], [1, 5, 4]], dtype=np.uint32)\n"
        "    sp, sn, si = geom.compute_normals(pos, idx, crease_deg=45.0)\n"
        "    uv = geom.box_project_uv(sp, sn)\n"
        "    mp, mi, mn, muv = geom.mirror_mesh(sp, si, axis='x', normals=sn, uv0=uv)\n"
        "    cp, ci, cn, cuv = geom.merge_meshes((sp, si, sn, uv), (mp, mi, mn, muv))\n"
        "    a.part(mesh(cp, ci, normals=cn, uv0=cuv), group='flanges', material='anodized')\n"
        "    return a\n",
        encoding="utf-8",
    )
    built = three_ways("build", program="programs/bracket.gw.py")
    assert "error" not in built, built
    assert built["warnings"] == []
    (report,) = validate_glbs([workspace / built["bundle"] / "bracket.glb"])
    assert report["errors"] == 0 and report["warnings"] == 0, report
    assert three_ways("check", bundle=built["bundle"])["ok"]

    # Its size and frame, from the program's own numbers. The asset's frame is Z up, front -Y.
    measured = three_ways("measure", bundle=built["bundle"], detail="full")
    boxes = {g["group"]: g for g in measured["groups"]}
    near = 1.5e-4  # measure gives groups to 0.1 mm
    path = geom.catmull_rom([(0.0, 0.0, 0.0), (0.0, 0.0, 0.25), (0.18, 0.0, 0.35), (0.35, 0.0, 0.35)], samples=18)
    prof = geom.profile_rounded_rect(0.06, 0.04, radius=0.008, corner_steps=3)
    half_w, half_h = prof.max(axis=0)  # 0.03 across the path, 0.02 in the path's own plane
    lo, hi = path.min(axis=0), path.max(axis=0)
    arm = boxes["arm"]
    # The path lies in the XZ plane, so the arm is the profile's width wide in Y, centred: it faces neither
    # the front (-Y) nor the back.
    assert arm["min"][1] == pytest.approx(-half_w, abs=near) and arm["max"][1] == pytest.approx(half_w, abs=near)
    # In X and Z the arm is the path widened by half the profile's height on each side (a little more at the
    # mitred bends). It rises from the ground (+Z) and reaches out along +X. Its two ends are cut across the
    # path: the start at z = 0, the end at x = 0.35, each tilted a little as the path leaves them.
    assert lo[0] - 1.02 * half_h - near <= arm["min"][0] <= lo[0] - 0.99 * half_h + near
    assert hi[2] + 0.99 * half_h - near <= arm["max"][2] <= hi[2] + 1.02 * half_h + near
    assert lo[2] - half_h <= arm["min"][2] <= lo[2] + near
    assert hi[0] - near <= arm["max"][0] <= hi[0] + half_h
    assert arm["max"][0] > 0.3 and -arm["min"][0] < 0.05, "the arm reaches out along +X, not -X"
    # The feet: the wedge spans x 0.03..0.12, y -0.04..0.04, z 0..0.04, mirrored across X; they stand on the
    # ground and point out along -X and +X, one each side of the arm.
    feet = boxes["flanges"]
    assert feet["min"] == pytest.approx([-0.12, -0.04, 0.0], abs=near)
    assert feet["max"] == pytest.approx([0.12, 0.04, 0.04], abs=near)
    # The GLB's scene is Y up, front +Z: asset (x, y, z) is GLB (x, z, -y), and the node is not turned. The bracket
    # is the same on both sides of y = 0, so this pins which way is up and which way +X is, not the sign of Y.
    from greenware.bundle.read import parse_glb

    doc, _ = parse_glb((workspace / built["bundle"] / "bracket.glb").read_bytes())
    (node,) = doc["nodes"]
    assert not {"rotation", "matrix", "scale"} & set(node)
    bounds = measured["levels"][0]["bounds_m"]
    (prim,) = doc["meshes"][node["mesh"]]["primitives"]
    position = doc["accessors"][prim["attributes"]["POSITION"]]
    (x0, y0, z0), (x1, y1, z1) = bounds["min"], bounds["max"]
    assert position["min"] == pytest.approx([x0, z0, -y1], abs=1e-5)
    assert position["max"] == pytest.approx([x1, z1, -y0], abs=1e-5)


def test_durable_moving_part_keys_survive_reordering(workspace):
    # Validation: key must be unique and cannot clash with asset name.
    a = Asset("locker")
    with pytest.raises(ValueError, match="asset's own name"):
        a.part(box(0.5, 0.02, 0.5), group="door", material="metal", moves=hinge("z", (0, 90)), key="locker")
    a.part(box(0.5, 0.02, 0.5), group="door", material="metal", moves=hinge("z", (0, 90)), key="door_left")
    with pytest.raises(ValueError, match="already uses key"):
        a.part(box(0.5, 0.02, 0.5), group="door", material="metal", moves=hinge("z", (-90, 0)), key="door_left")

    # Program v1: two doors in the same group with explicit durable keys.
    prog = workspace / "programs" / "locker.gw.py"
    prog.write_text(
        "from greenware import Asset, box, hinge\n"
        "PARAMS = {'extra': False}\n"
        "def build(p):\n"
        "    a = Asset('locker')\n"
        "    body = a.part(box(0.8, 0.5, 1.0, at=(0, 0, 0.5)), group='body', material='metal')\n"
        "    if p.extra:\n"
        "        a.part(box(0.8, 0.02, 0.3, at=(0, 0.26, 0.85)), group='door', material='metal',\n"
        "               on=body, moves=hinge('x', (0, 90)), key='hatch_rear')\n"
        "    a.part(box(0.38, 0.02, 0.9, at=(-0.2, -0.26, 0.5)), group='door', material='metal',\n"
        "           on=body, moves=hinge('z', (-90, 0)), key='door_left')\n"
        "    a.part(box(0.38, 0.02, 0.9, at=(0.2, -0.26, 0.5)), group='door', material='metal',\n"
        "           on=body, moves=hinge('z', (0, 90)), key='door_right')\n"
        "    return a\n",
        encoding="utf-8",
    )
    v1 = sdk("build", program="programs/locker.gw.py", params={"extra": False})
    s1 = read_bundle(workspace / v1["bundle"]).sidecar
    assert [j["node"] for j in s1["joints"]] == ["door_left", "door_right"]

    # Inserting a new moving part in the same 'door' group BEFORE them keeps both node names unchanged!
    v2 = sdk("build", program="programs/locker.gw.py", params={"extra": True})
    s2 = read_bundle(workspace / v2["bundle"]).sidecar
    assert [j["node"] for j in s2["joints"]] == ["hatch_rear", "door_left", "door_right"]
    assert s2["joints"][1]["node"] == "door_left" and s2["joints"][2]["node"] == "door_right"
    (report,) = validate_glbs([workspace / v2["bundle"] / "locker.glb"])
    assert report["errors"] == 0 and report["warnings"] == 0, report



# A lopsided tetrahedron: corner 0 at the origin, corners 1, 2, 3 on +X, +Y, +Z at different lengths, so a wrong or
# mirrored turn cannot hide.
_TET_POS = np.array([[0.0, 0.0, 0.0], [0.3, 0.0, 0.0], [0.0, 0.2, 0.0], [0.0, 0.0, 0.1]])
_TET_IDX = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]], dtype=np.uint32)


def _crisp_cube():
    """A cube [0.1..0.3] x [0..0.2] x [0..0.2] split at its edges: every corner normal is its face's normal."""
    pos = np.array([
        [0.1, 0.0, 0.0], [0.3, 0.0, 0.0], [0.3, 0.2, 0.0], [0.1, 0.2, 0.0],
        [0.1, 0.0, 0.2], [0.3, 0.0, 0.2], [0.3, 0.2, 0.2], [0.1, 0.2, 0.2],
    ])
    idx = np.array([
        [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
        [2, 3, 7], [2, 7, 6], [1, 2, 6], [1, 6, 5], [3, 0, 4], [3, 4, 7],
    ], dtype=np.uint32)
    p, n, i = geom.compute_normals(pos, idx, crease_deg=45.0)
    return p, i, n, geom.box_project_uv(p, n)


def _faces_point_outwards(pos, idx, nrm):
    """Each triangle's winding normal agrees with the normals at its corners, which are its face's normal."""
    tri = pos[idx]
    face = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    face /= np.linalg.norm(face, axis=1, keepdims=True)
    for k in range(3):
        np.testing.assert_allclose(nrm[idx[:, k]], face, atol=1e-12)


def test_transform_mesh_scales_turns_then_moves_exactly():
    p, i = geom.transform_mesh(_TET_POS, _TET_IDX, at=(1.0, 2.0, 3.0), turn=(0, 0, 90), scale_by=2.0)
    # Scaled by 2, turned 90 degrees about Z (x, y, z -> -y, x, z), then moved by (1, 2, 3).
    np.testing.assert_allclose(p, [[1.0, 2.0, 3.0], [1.0, 2.6, 3.0], [0.6, 2.0, 3.0], [1.0, 2.0, 3.2]], atol=1e-15)
    np.testing.assert_array_equal(i, _TET_IDX)
    assert i.dtype == np.uint32 and p.dtype == np.float64
    assert _signed_volume_3d(p, i) == pytest.approx(8 * _signed_volume_3d(_TET_POS, _TET_IDX))

    # Three scales, about the mesh's own origin, before the turn.
    p, _ = geom.transform_mesh(_TET_POS, _TET_IDX, scale_by=(2.0, 3.0, 4.0))
    np.testing.assert_allclose(p, [[0, 0, 0], [0.6, 0, 0], [0, 0.6, 0], [0, 0, 0.4]], atol=1e-15)

    # Nothing given: the same mesh, as new arrays; the inputs are never changed.
    before = _TET_POS.copy()
    p, i = geom.transform_mesh(_TET_POS, _TET_IDX)
    np.testing.assert_array_equal(p, _TET_POS)
    assert p is not _TET_POS and i is not _TET_IDX
    np.testing.assert_array_equal(_TET_POS, before)


def test_transform_mesh_turn_is_the_parts_turn():
    """`turn` means what part(turn=...) means: degrees about X, then Y, then Z (draw.mesh.place)."""
    from greenware.draw.mesh import place

    at, turn = (0.4, -0.2, 1.1), (30.0, 45.0, 60.0)
    m = place(at=at, turn=turn)
    p, _ = geom.transform_mesh(_TET_POS, _TET_IDX, at=at, turn=turn)
    np.testing.assert_allclose(p, _TET_POS @ m[:3, :3].T + m[:3, 3], atol=1e-15)


def test_transform_mesh_carries_normals_uvs_and_colours():
    p, i, n, uv = _crisp_cube()
    colors = np.linspace(0.0, 1.0, len(p) * 4).reshape(-1, 4)
    # A scale that is not the same on every axis: normals take the inverse scale, then are made unit again.
    tp, ti, tn, tuv, tcol = geom.transform_mesh(p, i, at=(0.5, 0, 0), turn=(10, 20, 30), scale_by=(3.0, 0.5, 1.5),
                                                normals=n, uv0=uv, colors=colors)
    np.testing.assert_allclose(np.linalg.norm(tn, axis=1), 1.0, atol=1e-12)
    _faces_point_outwards(tp, ti, tn)
    np.testing.assert_array_equal(tuv, uv)
    np.testing.assert_array_equal(tcol, colors.astype(np.float32))
    assert tcol.dtype == np.float32
    assert _signed_volume_3d(tp, ti) == pytest.approx(3.0 * 0.5 * 1.5 * 0.008)

    # A tilted face: its normal (1, 1, 0) / sqrt(2) under a scale of 2 on X becomes (0.5, 1, 0), made unit.
    tilted = np.array([[1.0, 1.0, 0.0]]) / math.sqrt(2.0)
    _, _, one = geom.transform_mesh(_TET_POS[:3], _TET_IDX[:1], scale_by=(2, 1, 1), normals=np.repeat(tilted, 3, 0))
    np.testing.assert_allclose(one[0], np.array([0.5, 1.0, 0.0]) / math.hypot(0.5, 1.0), atol=1e-15)


@pytest.mark.parametrize("scale", [(-1, 1, 1), (1, -2, 1), (1, 1, -0.5), (-1, -1, -1), (-2, -1, 1)])
def test_a_mirroring_scale_flips_winding_so_faces_point_outwards(scale):
    p, i, n, uv = _crisp_cube()
    tp, ti, tn, tuv = geom.transform_mesh(p, i, turn=(0, 0, 40), scale_by=scale, normals=n, uv0=uv)
    volume = abs(float(np.prod(scale))) * 0.008
    assert _signed_volume_3d(tp, ti) == pytest.approx(volume)
    _faces_point_outwards(tp, ti, tn)
    flips = float(np.prod(scale)) < 0
    np.testing.assert_array_equal(ti, i[:, [0, 2, 1]] if flips else i)


def test_place_copies_along_parallel_frames_land_where_the_frames_say():
    path = geom.catmull_rom([(0, 0, 0.5), (0.4, 0.3, 0.6), (0.9, -0.1, 0.8), (1.3, 0.2, 0.7)], samples=7)
    T, N, B = geom.parallel_frames(path)
    p, i = geom.place_copies(_TET_POS, _TET_IDX, at=path, frames=(T, N, B))
    assert p.shape == (7 * 4, 3) and i.shape == (7 * 4, 3)
    for k in range(7):
        copy = p[4 * k:4 * k + 4]
        # Corner 0 sits on the place; the mesh's +X, +Y, +Z run along T, N and B, in the frames' order.
        np.testing.assert_allclose(copy[0], path[k], atol=1e-15)
        np.testing.assert_allclose(copy[1] - copy[0], 0.3 * T[k], atol=1e-15)
        np.testing.assert_allclose(copy[2] - copy[0], 0.2 * N[k], atol=1e-15)
        np.testing.assert_allclose(copy[3] - copy[0], 0.1 * B[k], atol=1e-15)
        np.testing.assert_array_equal(i[4 * k:4 * k + 4], _TET_IDX + 4 * k)
    assert _signed_volume_3d(p, i) == pytest.approx(7 * _signed_volume_3d(_TET_POS, _TET_IDX))

    # On a level path the frames keep +Z up, so a post stands upright; along +X they turn nothing at all.
    level = geom.catmull_rom([(0, 0, 0.9), (0.5, 0.2, 0.9), (1.0, -0.1, 0.9)], samples=9)
    _, _, b_level = geom.parallel_frames(level)
    np.testing.assert_allclose(b_level, np.tile([0.0, 0.0, 1.0], (9, 1)), atol=1e-12)
    straight = np.array([[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]])
    p, i = geom.place_copies(_TET_POS, _TET_IDX, at=straight, frames=geom.parallel_frames(straight))
    for k in range(3):
        np.testing.assert_allclose(p[4 * k:4 * k + 4], _TET_POS + straight[k], atol=1e-15)


def test_place_copies_takes_plain_places_and_turns():
    places = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 2.0, 0.5)]
    turns = [(0, 0, 0), (0, 0, 90), (90, 0, 0)]
    p, i = geom.place_copies(_TET_POS, _TET_IDX, at=places, turn=turns, scale_by=2.0)
    for k in range(3):
        want, want_i = geom.transform_mesh(_TET_POS, _TET_IDX, at=places[k], turn=turns[k], scale_by=2.0)
        np.testing.assert_array_equal(p[4 * k:4 * k + 4], want)
        np.testing.assert_array_equal(i[4 * k:4 * k + 4], want_i + 4 * k)
    # One turn for every copy; with frames, it turns the copy in its own frame first.
    at, frames = geom.circle_frames(0.5, 4)
    p, _ = geom.place_copies(_TET_POS, _TET_IDX, at=at, frames=frames, turn=(0, 0, 90))
    for k in range(4):
        np.testing.assert_allclose(p[4 * k + 1] - p[4 * k], 0.3 * frames[1][k], atol=1e-15)  # +X -> N
        np.testing.assert_allclose(p[4 * k + 2] - p[4 * k], -0.2 * frames[0][k], atol=1e-15)  # +Y -> -T


def test_place_copies_around_a_circle_sit_at_their_angles_facing_out():
    n, r, c = 8, 0.12, np.array([1.0, 0.0, 0.03])
    at, frames = geom.circle_frames(r, n, center=c)
    p, i, nrm = geom.place_copies(_TET_POS, _TET_IDX, at=at, frames=frames,
                                  normals=geom.compute_normals(_TET_POS, _TET_IDX)[1])
    np.testing.assert_allclose(np.linalg.norm(nrm, axis=1), 1.0, atol=1e-12)
    for k in range(n):
        a = math.radians(45.0 * k)
        out = np.array([math.cos(a), math.sin(a), 0.0])
        copy = p[4 * k:4 * k + 4]
        np.testing.assert_allclose(copy[0], c + r * out, atol=1e-15)
        # Each copy's front (-Y) faces out from the centre, +X runs counter-clockwise, +Z stays up.
        np.testing.assert_allclose((copy[0] - copy[2]) / 0.2, out, atol=1e-15)
        np.testing.assert_allclose((copy[1] - copy[0]) / 0.3, [-math.sin(a), math.cos(a), 0.0], atol=1e-15)
        np.testing.assert_allclose((copy[3] - copy[0]) / 0.1, [0.0, 0.0, 1.0], atol=1e-15)
    assert _signed_volume_3d(p, i) == pytest.approx(n * _signed_volume_3d(_TET_POS, _TET_IDX))

    # About X the first place is on +Y; about Y it is on +Z. B runs along the axis and N to the centre.
    for axis, first, along in (("x", (0, 1, 0), (1, 0, 0)), ("y", (0, 0, 1), (0, 1, 0)), ("z", (1, 0, 0), (0, 0, 1))):
        pts, (T, N, B) = geom.circle_frames(2.0, 3, axis=axis)
        np.testing.assert_allclose(pts[0], 2.0 * np.array(first), atol=1e-15)
        np.testing.assert_allclose(B, np.tile(along, (3, 1)), atol=1e-15)
        np.testing.assert_allclose(N, -pts / 2.0, atol=1e-15)
        np.testing.assert_allclose(np.cross(N, B), T, atol=1e-15)  # right-handed, as parallel_frames
    # start_deg turns the first place on: half a step puts bolts between the ones of another ring.
    pts, _ = geom.circle_frames(1.0, 4, start_deg=45.0)
    np.testing.assert_allclose(pts[0], [math.sqrt(0.5), math.sqrt(0.5), 0.0], atol=1e-15)


def test_transform_and_copies_are_deterministic_to_the_byte():
    def run():
        p, i, n, uv = _crisp_cube()
        path = geom.catmull_rom([(0, 0, 0), (0.5, 0.3, 0.2), (1.0, 0.0, 0.4)], samples=6)
        one = geom.transform_mesh(p, i, at=(0.1, 0.2, 0.3), turn=(5, 15, 25), scale_by=(1, -2, 3), normals=n, uv0=uv)
        along = geom.place_copies(p, i, at=path, frames=geom.parallel_frames(path), normals=n, uv0=uv)
        at, frames = geom.circle_frames(0.3, 7, center=(1, 2, 3), axis="y", start_deg=10)
        ring = geom.place_copies(p, i, at=at, frames=frames, turn=(0, 0, 15), scale_by=0.5, normals=n, uv0=uv)
        return b"".join(np.ascontiguousarray(a).tobytes() for a in (*one, *along, *ring))

    assert run() == run()


def test_transform_and_copies_refuse_bad_input_plainly():
    p, i = _TET_POS, _TET_IDX
    refusals = [
        (lambda: geom.transform_mesh(p, i, scale_by=0.0), "none of them 0; a minus sign mirrors"),
        (lambda: geom.transform_mesh(p, i, scale_by=(1, 2)), "one number or three"),
        (lambda: geom.transform_mesh(p, i, scale_by=(1, float("nan"), 1)), "one number or three"),
        (lambda: geom.transform_mesh(p, i, at=(1, 2)), "at must be three finite numbers"),
        (lambda: geom.transform_mesh(p, i, turn=(0, 0, float("inf"))), "turn must be three finite numbers"),
        (lambda: geom.transform_mesh(p[:, :2], i), r"positions must have shape \(n, 3\)"),
        (lambda: geom.transform_mesh(p, i + 1), r"indices must lie in 0\.\.3"),
        (lambda: geom.transform_mesh(p, i.astype(float)), "indices must be whole numbers"),
        (lambda: geom.transform_mesh(p, i, normals=np.zeros((4, 3))), "normals must not be zero"),
        (lambda: geom.transform_mesh(p, i, uv0=np.zeros((3, 2))), r"uv0 must have shape \(4, 2\)"),
        (lambda: geom.place_copies(p, i, at=np.zeros((0, 3))), "needs at least one place"),
        (lambda: geom.place_copies(p, i, at=[]), "needs at least one place"),
        (lambda: geom.place_copies(p, i, at=(1, 2, 3)), "for one copy use transform_mesh"),
        (lambda: geom.place_copies(p, i, at=np.zeros((3, 3)), turn=np.zeros((2, 3))), "one per place"),
        (lambda: geom.place_copies(p, i, at=np.eye(3), frames=geom.parallel_frames(np.eye(3)[:2])),
         r"one T, N and B per place \(3 x 3 each\)"),
        (lambda: geom.place_copies(p, i, at=np.eye(3), frames=np.zeros((3, 3))), r"frames must be \(T, N, B\)"),
        (lambda: geom.place_copies(p, i, at=np.eye(2, 3), frames=(np.eye(2, 3), np.eye(2, 3), np.eye(2, 3))),
         "unit, square to each other and right-handed"),
        (lambda: geom.circle_frames(0.0, 4), "radius must be greater than 0"),
        (lambda: geom.circle_frames(1.0, 0), "count must be a whole number, 1 or more"),
        (lambda: geom.circle_frames(1.0, 2.5), "count must be a whole number"),
        (lambda: geom.circle_frames(1.0, 4, axis="w"), "axis must be 'x', 'y' or 'z'"),
        (lambda: geom.circle_frames(1.0, 4, center=(0, 0)), "center must be three finite numbers"),
    ]
    for call, words in refusals:
        with pytest.raises(ValueError, match=words):
            call()
    # A left-handed frame (B turned over) is refused rather than turning copies inside out.
    T, N, B = geom.parallel_frames(np.eye(3))
    with pytest.raises(ValueError, match="right-handed"):
        geom.place_copies(p, i, at=np.eye(3), frames=(T, N, -B))


RAIL_AND_FLANGE = '''"""A rail with posts along a curved path, and a flange with bolts around a circle (M1-05 helpers)."""
import numpy as np

from greenware import Asset, cylinder, geom, mesh, sweep

PARAMS = {
    "rail_length": 1.2, "rail_height": 0.9, "rail_radius": 0.02, "posts": 5, "post_width": 0.04,
    "flange_x": 1.0, "flange_radius": 0.16, "flange_thick": 0.03,
    "bolts": 8, "bolt_circle": 0.12, "bolt_radius": 0.012, "bolt_height": 0.015, "bolt_sink": 0.005,
}


def prism(outline, z0, z1):
    """A closed upright prism over a counter-clockwise outline, from z0 to z1, with crisp normals and UVs."""
    ring = np.asarray(outline, dtype=np.float64)
    k = len(ring)
    pos = np.vstack([np.column_stack([ring, np.full(k, z0)]), np.column_stack([ring, np.full(k, z1)]),
                     [(0.0, 0.0, z0), (0.0, 0.0, z1)]])
    tris = []
    for i in range(k):
        j = (i + 1) % k
        tris += [(i, j, k + j), (i, k + j, k + i), (2 * k, j, i), (2 * k + 1, k + i, k + j)]
    p, n, idx = geom.compute_normals(pos, np.array(tris), crease_deg=45.0)
    return p, idx, n, geom.box_project_uv(p, n)


def build(p):
    a = Asset("rail_and_flange")
    a.material("steel", base_color=geom.srgb_hex("#8A9097"), metallic=0.9, roughness=0.35)

    # The rail: a round bar swept along a level curve at rail height.
    half, h = p.rail_length / 2, p.rail_height
    ctrl = [(-half, 0.0, h), (-half / 3, 0.1, h), (half / 3, -0.1, h), (half, 0.0, h)]
    rail_path = geom.catmull_rom(ctrl, samples=(p.posts - 1) * 8 + 1)
    a.part(sweep(geom.profile_circle(p.rail_radius, sides=16), rail_path), group="rail", material="steel")

    # Posts: one per place on the same curve, each from the floor up to the rail's centre line.
    places = geom.catmull_rom(ctrl, samples=p.posts)
    pos, idx, nrm, uv = prism(geom.profile_rect(p.post_width, p.post_width), -h, 0.0)
    pp, pi, pn, puv = geom.place_copies(pos, idx, at=places, frames=geom.parallel_frames(places),
                                        normals=nrm, uv0=uv)
    a.part(mesh(pp, pi, normals=pn, uv0=puv), group="posts", material="steel")

    # The flange, and hex bolts around a circle on its top face, each sunk a little into it.
    a.part(cylinder(p.flange_radius, p.flange_thick, at=(p.flange_x, 0.0, 0.0)), group="flange", material="steel")
    pos, idx, nrm, uv = prism(geom.profile_circle(p.bolt_radius, sides=6), -p.bolt_sink, p.bolt_height)
    at, frames = geom.circle_frames(p.bolt_circle, p.bolts, center=(p.flange_x, 0.0, p.flange_thick))
    bp, bi, bn, buv = geom.place_copies(pos, idx, at=at, frames=frames, normals=nrm, uv0=uv)
    a.part(mesh(bp, bi, normals=bn, uv0=buv), group="bolts", material="steel")
    return a
'''


def test_rail_and_flange_from_the_helpers_three_ways(workspace):
    """Posts along a path and bolts around a circle, each one call, built through the SDK, the CLI and MCP."""
    kept = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "kept_programs" / "rail_and_flange.gw.py"
    assert kept.read_text(encoding="utf-8").replace("\r\n", "\n") == RAIL_AND_FLANGE, "replay copy drifted"
    (workspace / "programs" / "rail_and_flange.gw.py").write_text(RAIL_AND_FLANGE, encoding="utf-8")
    space: dict = {}
    exec(compile(RAIL_AND_FLANGE.split("\n\ndef prism")[0], "params", "exec"), space)
    P = space["PARAMS"]

    built = three_ways("build", program="programs/rail_and_flange.gw.py")
    assert "error" not in built, built
    assert built["warnings"] == []
    (report,) = validate_glbs([workspace / built["bundle"] / "rail_and_flange.glb"])
    assert report["errors"] == 0 and report["warnings"] == 0, report
    assert three_ways("check", bundle=built["bundle"])["ok"]

    groups = {g["group"]: g for g in built["measures"]["groups"]}
    assert list(groups) == ["rail", "posts", "flange", "bolts"]
    near = {"abs": 1.5e-4}  # the summary rounds to 0.1 mm, and the GLB holds float32
    h, r, half, w = P["rail_height"], P["rail_radius"], P["rail_length"] / 2, P["post_width"]
    # The asset's frame: metres, Z up. Everything stands on the floor; the rail's top is the highest point.
    assert built["bounds"]["min"][2] == pytest.approx(0.0, **near)
    assert built["bounds"]["max"][2] == pytest.approx(h + r, **near)
    assert groups["rail"]["min"][2] == pytest.approx(h - r, **near)
    assert groups["rail"]["max"][2] == pytest.approx(h + r, **near)
    # Posts stand upright from the floor to the rail's centre line, the first and last at the rail's ends.
    assert groups["posts"]["min"][2] == pytest.approx(0.0, **near)
    assert groups["posts"]["max"][2] == pytest.approx(h, **near)
    assert half <= groups["posts"]["max"][0] <= half + w / math.sqrt(2) + 1e-4
    assert -half - w / math.sqrt(2) - 1e-4 <= groups["posts"]["min"][0] <= -half
    # The flange, and the bolts on its top face, each a bolt's width inside the bolt circle's edge.
    fx, fr, ft = P["flange_x"], P["flange_radius"], P["flange_thick"]
    assert groups["flange"]["min"] == pytest.approx([fx - fr, -fr, 0.0], **near)
    assert groups["flange"]["max"] == pytest.approx([fx + fr, fr, ft], **near)
    bc, br = P["bolt_circle"], P["bolt_radius"]
    assert groups["bolts"]["min"][2] == pytest.approx(ft - P["bolt_sink"], **near)
    assert groups["bolts"]["max"][2] == pytest.approx(ft + P["bolt_height"], **near)
    assert fx + bc + br * math.sqrt(3) / 2 - 1e-4 <= groups["bolts"]["max"][0] <= fx + bc + br + 1e-4
    assert groups["bolts"]["min"][1] == pytest.approx(-groups["bolts"]["max"][1], **near)


def test_rounded_path_keeps_3d_tangencies_and_true_radius():
    axis = np.sqrt(0.5) * np.array([0., 1., 1.])
    corner = np.array([2., 0., 0.])
    points = np.array([[0., 0., 0.], corner, corner + 2 * axis])
    path = geom.rounded_path(points, 0.5, steps=6)
    np.testing.assert_allclose(path[[0, -1]], points[[0, -1]])
    np.testing.assert_allclose(path[1], [1.5, 0, 0])
    np.testing.assert_allclose(path[-2], corner + 0.5 * axis)
    center = path[1] + 0.5 * axis
    np.testing.assert_allclose(np.linalg.norm(path[1:-1] - center, axis=1), 0.5)
    assert path.shape == (9, 3)


def test_closed_rounded_path_tangencies_can_meet_without_duplicate_points():
    # At radius 0.5 the bends just touch on each straight run and together make a unit circle.
    corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
    path = geom.rounded_path(corners, 0.5, steps=4, closed=True)
    assert path.shape == (16, 2)
    np.testing.assert_allclose(np.linalg.norm(path - 0.5, axis=1), 0.5)
    assert len(np.unique(path, axis=0)) == len(path)
    assert np.min(np.linalg.norm(np.roll(path, -1, axis=0) - path, axis=1)) > 0.1


@pytest.mark.parametrize("points, radius, message", [
    ([(0, 0), (1, 0), (1, 1), (0, 1)], 0.51, "reduce the radius or lengthen"),
    ([(0, 0), (1, 0), (0, 0), (0, 1)], 0.2, "straight back"),
    ([(0, 0), (1, 0), (1, 0), (0, 1)], 0.2, "repeated neighbouring points"),
    ([(0, 0), (1, 0), (1, 1)], float("inf"), "positive finite length"),
])
def test_rounded_path_refuses_impossible_bends(points, radius, message):
    with pytest.raises(ValueError, match=message):
        geom.rounded_path(points, radius, closed=True)
