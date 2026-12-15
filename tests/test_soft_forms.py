"""M1-30 geometry and public soft-form authoring."""
import hashlib
from collections import defaultdict
from pathlib import Path

import numpy as np
import pytest

from greenware import box, geom, loft
from greenware.bundle.read import read_bundle
from greenware.draw.kinds import draw_shape
from greenware.guide import read_skill
from greenware.draw.mesh import place
from greenware.measure.surface import read_surfaces
from greenware.record.schema import PartsRecord
from helpers.three_ways import cli, mcp, sdk, three_ways
from test_profile_solids import closed, faces_out


def face_angles(triangles):
    # Weld positions before finding adjacent faces.
    points, weld = np.unique(np.round(triangles.reshape(-1, 3), 6), axis=0, return_inverse=True)
    faces = weld.reshape(-1, 3)
    tri = points[faces]
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    edges = defaultdict(list)
    for i, (a, b, c) in enumerate(faces):
        for a, b in ((a, b), (b, c), (c, a)):
            edges[tuple(sorted([a, b]))].append(i)
    assert all(len(adjacent) == 2 for adjacent in edges.values())
    left, right = np.array(list(edges.values())).T
    return np.degrees(np.arccos(np.clip(np.sum(normals[left] * normals[right], axis=1), -1, 1)))


@pytest.mark.parametrize("size,radius", [
    ((0.68, 0.52, 0.16), 0.06),
    ((0.68, 0.52, 0.16), 0.08),
    ((0.16, 0.16, 0.16), 0.08),
])
def test_rounded_box_keeps_nominal_bounds_with_exact_radius_on_every_patch(size, radius):
    mesh = draw_shape(box(*size, radius=radius).to_record())
    half = np.asarray(size) / 2
    assert closed(mesh) and faces_out(mesh)
    np.testing.assert_allclose(mesh.positions.min(axis=0), -half)
    np.testing.assert_allclose(mesh.positions.max(axis=0), half)
    core = half - radius
    radial = mesh.positions - np.clip(mesh.positions, -core, core)
    np.testing.assert_allclose(np.linalg.norm(radial, axis=1), radius)
    np.testing.assert_allclose(mesh.normals, radial / radius, atol=1e-12)
    assert face_angles(mesh.positions[mesh.indices]).max() <= 30


@pytest.mark.parametrize("radius,z", [(0.079999999, 1), (0.0799998, 10), (0.079998, 100)])
def test_rounded_box_near_half_radius_welds_after_float32_export(radius, z):
    mesh = draw_shape(box(0.68, 0.52, 0.16, radius=radius).to_record())
    mesh = mesh.transformed(place((0.25, 0.5, z)))
    mesh.positions = mesh.positions.astype(np.float32)
    assert closed(mesh) and faces_out(mesh)
    assert face_angles(mesh.positions[mesh.indices]).max() <= 30
    np.testing.assert_allclose(mesh.positions.min(axis=0), np.float32((-.09, .24, z - .08)), atol=1e-7, rtol=0)
    np.testing.assert_allclose(mesh.positions.max(axis=0), np.float32((.59, .76, z + .08)), atol=1e-7, rtol=0)


def test_box_default_and_explicit_zero_keep_the_old_record():
    assert box(1, 2, 3, radius=0).to_record() == box(1, 2, 3).to_record() == {
        "kind": "box", "params": {"size": [1, 2, 3]},
    }


@pytest.mark.parametrize("radius", [-0.01, 0.51, float("inf"), True])
def test_rounded_box_refuses_invalid_radii(radius):
    with pytest.raises(ValueError, match="box radius"):
        box(1, 2, 3, radius=radius)


def test_loft_rings_follow_nonuniform_3d_stations_and_share_normals():
    path = np.array([(0.2, 0.3, 0.4), (0.49, 0.33, 0.53), (0.91, 0.47, 0.82)])
    radii = [0.08, 0.09, 0.07]
    outlines = [geom.profile_circle(r, sides=16) for r in radii]
    mesh = draw_shape(loft(outlines, path=path, crease_deg=45).to_record())
    assert closed(mesh) and faces_out(mesh)
    points = np.unique(mesh.positions, axis=0)
    for c, r in zip(path, radii):
        distance = np.linalg.norm(points - c, axis=1)
        assert np.isclose(distance, r).sum() == 16
    middle = np.isclose(np.linalg.norm(points - path[1], axis=1), radii[1])
    for section_point in points[middle]:
        matches = np.all(mesh.positions == section_point, axis=1)
        assert np.unique(mesh.normals[matches], axis=0).shape == (1, 3)


def test_length_loft_keeps_default_hard_outline_and_accepts_explicit_smoothing():
    rings = [geom.profile_circle(0.08, sides=16)] * 2
    hard = draw_shape(loft(rings, 0.5).to_record())
    soft = draw_shape(loft(rings, 0.5, crease_deg=45).to_record())
    np.testing.assert_array_equal(hard.positions[hard.indices], soft.positions[soft.indices])
    assert not np.array_equal(hard.normals[hard.indices], soft.normals[soft.indices])


@pytest.mark.parametrize("values,reason", [
    ({"length": 1, "path": [(0, 0, 0), (0, 0, 1)]}, "either length or path"),
    ({"path": [(0, 0, 0), (0, 0, 1)], "axis": "+x"}, "axis"),
    ({"path": [(0, 0, 0), (0, 0, 1), (0, 0, 2)]}, "one path point per outline"),
    ({"path": [(0, 0, 0), (0, 0, 0)]}, "same place"),
    ({"length": 1, "crease_deg": 181}, "loft crease_deg"),
])
def test_loft_refuses_bad_station_requests(values, reason):
    with pytest.raises(ValueError, match=reason):
        loft([(0.2, 0.2), (0.2, 0.2)], **values)


def test_worked_soft_form_builds_identical_bytes_on_sdk_cli_and_stdio(workspace):
    docs = read_skill("greenware-author-asset", "references/construction-techniques.md")
    code = next(block for block in docs.split("```") if 'Asset("soft_form")' in block)
    program = Path("programs/soft_form.gw.py")
    program.write_text(code.removeprefix("python\n"), encoding="utf-8")
    digests = []
    for route in (sdk, cli, mcp):
        built = route("build", program=program.as_posix(), out=route.__name__)
        assert built.get("asset") == "soft_form", built
        glb = Path(built["bundle"]) / "soft_form.glb"
        digests.append(hashlib.sha256(glb.read_bytes()).hexdigest())
    assert len(set(digests)) == 1
    result = three_ways("check", bundle=built["bundle"])
    assert result["ok"], result
    folder = Path(built["bundle"])
    record = PartsRecord.model_validate_json((folder / "soft_form.parts.json").read_bytes())
    surfaces, _ = read_surfaces(read_bundle(folder), 0, record.parts)
    assert face_angles(surfaces[0].faces).max() <= 30
    assert set(surfaces) == {0, 1}
