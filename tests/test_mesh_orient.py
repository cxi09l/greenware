"""Closed-shell winding repair, with real authored vertex seams."""
import hashlib
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, mesh
from greenware.errors import GreenwareError
from greenware.guide import read_skill
from helpers.three_ways import cli, mcp, sdk, three_ways
from test_mesh_followups import INWARD, TETRA, drawn
from test_profile_solids import volume

POS = np.asarray(TETRA[0], dtype=np.float64)
FACES = np.asarray(TETRA[1], dtype=np.uint32)


def asset_mesh(positions, faces, **options):
    asset = Asset("winding")
    asset.material("paint")
    asset.part(mesh(positions, faces, **options), material="paint", group="solid")
    return asset


def test_an_inward_tetrahedron_is_repaired_only_when_requested():
    inward = FACES[:, ::-1]
    legacy = drawn(asset_mesh(POS, inward)).primitives[0].mesh
    repaired = drawn(asset_mesh(POS, inward, orient="outward")).primitives[0].mesh
    assert volume(legacy) == pytest.approx(-1 / 6)
    assert volume(repaired) == pytest.approx(1 / 6)
    np.testing.assert_array_equal(repaired.positions, legacy.positions)


def test_each_closed_component_picks_its_own_outside_even_far_from_origin():
    positions = np.vstack([POS, POS + [25000, -40000, 20000], POS + [-7000, 35000, 20000]])
    faces = np.vstack([FACES, FACES[:, ::-1] + 4, FACES + 8])
    faces[9] = faces[9, ::-1]
    oriented = drawn(asset_mesh(positions, faces, orient="outward")).primitives[0].mesh
    expected = np.vstack([FACES, FACES + 4, FACES + 8])
    np.testing.assert_array_equal(np.sort(oriented.indices, axis=1), np.sort(expected, axis=1))
    for i in range(0, len(oriented.indices), 4):
        ids = oriented.indices[i:i + 4]
        tri = oriented.positions[ids] - oriented.positions[ids[0, 0]]
        six_volume = np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum()
        assert six_volume == pytest.approx(1.0)


def test_uv_seams_and_original_binary_array_contents_survive_mixed_winding():
    rendered = POS[FACES].reshape(-1, 3)
    # Offset face normals toward each face's neighbouring directions, like independently authored shading.
    tri = POS[FACES]
    nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) + 0.04
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    supplied = np.repeat(nrm, 3, axis=0)
    uv = np.linspace(0, 1, 24).reshape(-1, 2)
    rgba = np.linspace(0, 1, 48).reshape(-1, 4)
    wear = np.linspace(0, 1, 12)
    correct = np.arange(12, dtype=np.uint32).reshape(-1, 3)
    mixed = correct.copy()
    mixed[1::2] = mixed[1::2, ::-1]
    params = {"normals": supplied, "uv0": uv, "colors": rgba, "values": {"wear": wear}}
    original = asset_mesh(rendered, mixed, **params)
    wanted = asset_mesh(rendered, correct, **params)
    auto = asset_mesh(rendered, mixed, orient="outward", **params)
    legacy_ok = drawn(wanted).primitives[0].mesh
    repaired = drawn(auto).primitives[0].mesh
    original.to_record(source="s", params={})
    assert auto.binary_bytes() == original.binary_bytes()
    np.testing.assert_array_equal(repaired.positions, legacy_ok.positions)
    np.testing.assert_array_equal(repaired.normals, legacy_ok.normals)
    np.testing.assert_array_equal(repaired.uv0, legacy_ok.uv0)
    np.testing.assert_array_equal(repaired.colors, legacy_ok.colors)
    np.testing.assert_array_equal(repaired.values["wear"], legacy_ok.values["wear"])
    assert len(repaired.positions) == 12 and volume(repaired) == pytest.approx(1 / 6)


def test_a_closed_mesh_with_outward_authored_normals_keeps_them_bit_for_bit():
    outward = -INWARD + [0.041, 0.016, -0.09]
    legacy = drawn(asset_mesh(POS, FACES, normals=outward)).primitives[0].mesh
    oriented = drawn(asset_mesh(POS, FACES, normals=outward, orient="outward")).primitives[0].mesh
    np.testing.assert_array_equal(oriented.indices, legacy.indices)
    np.testing.assert_array_equal(oriented.normals, legacy.normals)


def test_opposing_supplied_normals_still_refuse_with_a_working_step():
    with pytest.raises(GreenwareError) as e:
        drawn(asset_mesh(POS, FACES[:, ::-1], normals=INWARD, orient="outward"))
    assert e.value.code == "BAD_GEOMETRY"
    assert "face against their normals" in e.value.message
    assert "omit normals" in e.value.next and "outward" in e.value.next
    assert volume(drawn(asset_mesh(POS, FACES[:, ::-1], orient="outward")).primitives[0].mesh) > 0


@pytest.mark.parametrize("positions,faces,why", [
    (POS, FACES[:-1], "boundary edge"),
    (np.vstack([POS, POS[2:] + [0, 0, -2]]),
     np.vstack([FACES, np.array([0, 1, 4, 5])[FACES]]), "nonmanifold edge"),
    (np.vstack([POS, -POS[1:]]),
     np.vstack([FACES, np.array([0, 4, 5, 6])[FACES]]), "separate face fans"),
    (np.vstack([POS, POS[FACES[0]]]),
     np.vstack([FACES, [4, 5, 6]]), "same three positions"),
])
def test_outward_refuses_a_surface_without_a_clear_closed_topology(positions, faces, why):
    with pytest.raises(GreenwareError) as e:
        drawn(asset_mesh(positions, faces, orient="outward"))
    assert e.value.code == "BAD_GEOMETRY" and why in e.value.message
    assert e.value.next


def test_nonorientable_closed_edges_refuse_after_winding_constraints_conflict():
    # The six-vertex projective plane has two incidences per edge but contradictory orientation.
    pos = np.array([[x, x**2, x**3] for x in range(6)])
    faces = np.array([[1, 2, 3], [1, 2, 4], [1, 3, 5], [1, 4, 6], [1, 5, 6],
                      [2, 3, 6], [2, 4, 5], [2, 5, 6], [3, 4, 5], [3, 4, 6]]) - 1
    with pytest.raises(GreenwareError, match="conflicting winding"):
        drawn(asset_mesh(pos, faces, orient="outward"))


def test_no_clear_interior_is_refused_even_when_every_edge_is_paired():
    flat = POS.copy()
    flat[-1] = [1, 1, 0]
    with pytest.raises(GreenwareError, match="no clear enclosed volume"):
        drawn(asset_mesh(flat, FACES, orient="outward"))


@pytest.mark.parametrize("orient", ["inward", True, ["outward"]])
def test_orient_only_takes_the_supported_opt_in(orient):
    with pytest.raises(ValueError, match="mesh orient"):
        mesh(POS, FACES, orient=orient)


def test_an_open_mesh_can_omit_orient_or_close_the_reported_edge_three_ways(workspace):
    program = Path("programs/winding.gw.py")
    program.write_text(
        f"from greenware import Asset, mesh\n"
        f"def build(p):\n"
        f"    a = Asset('winding')\n"
        f"    a.part(mesh({POS.tolist()}, {FACES[:-1].tolist()}, orient='outward'), group='solid', material='paint')\n"
        f"    return a\n",
        encoding="utf-8",
    )
    error = three_ways("build", program=program.as_posix())["error"]
    assert error["code"] == "BAD_GEOMETRY"
    assert "boundary edge" in error["message"] and "omit orient" in error["next"]
    repaired = program.read_text().replace(", orient='outward'", "")
    program.write_text(repaired, encoding="utf-8")
    assert three_ways("build", program=program.as_posix())["asset"] == "winding"


def test_worked_orientation_program_emits_identical_bundles_three_ways(workspace):
    docs = read_skill("greenware-author-asset", "references/construction-techniques.md")
    code = next(block for block in docs.split("```") if 'Asset("oriented_mesh")' in block)
    program = Path("programs/oriented_mesh.gw.py")
    program.write_text(code.removeprefix("python\n"), encoding="utf-8")
    digests = []
    for route in (sdk, cli, mcp):
        built = route("build", program=program.as_posix(), out=route.__name__)
        assert built.get("asset") == "oriented_mesh", built
        root = Path(built["bundle"])
        digests.append(tuple(hashlib.sha256((root / file).read_bytes()).hexdigest()
                             for file in ("oriented_mesh.glb", "oriented_mesh.parts.bin")))
    assert len(set(digests)) == 1
