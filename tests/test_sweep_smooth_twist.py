"""Sweep shading, per-station twist, and the worked bent-frame program."""
import hashlib
from pathlib import Path

import numpy as np
import pytest

from greenware import geom, sweep
from greenware.draw.kinds import draw_shape
from greenware.guide import read_skill
from helpers.three_ways import cli, mcp, sdk, three_ways
from test_profile_solids import closed, faces_out


def draw(**options):
    return draw_shape(sweep(geom.profile_circle(0.05, sides=16), [(0, 0, 0), (0, 0, 0.6),
                                                                 (0, 0, 1.2)], **options).to_record())


def test_round_ring_normals_are_shared_through_uv_splits_but_caps_stay_hard():
    faceted, smooth = draw(), draw(crease_deg=45)
    assert closed(smooth) and faces_out(smooth)
    assert np.array_equal(faceted.positions[faceted.indices], smooth.positions[smooth.indices])
    assert np.array_equal(faceted.uv0[faceted.indices], smooth.uv0[smooth.indices])
    middle = smooth.positions[np.isclose(smooth.positions[:, 2], 0.6)]
    for point in np.unique(middle, axis=0):
        same = np.all(smooth.positions == point, axis=1)
        assert np.unique(smooth.normals[same], axis=0).shape == (1, 3)
        assert np.allclose(smooth.normals[same, :2], point[:2] / 0.05)
    assert np.any(np.all(smooth.normals == [0, 0, -1], axis=1))
    assert np.any(np.all(smooth.normals == [0, 0, 1], axis=1))


def test_each_open_point_has_its_own_angle_and_local_twist_adds_stations():
    pts = [(0, 0, 0), (0, 0, 0.25), (0, 0, 2)]
    shape = sweep((0.1, 0.04), pts, twist=np.array([0, 90, 90]))
    mesh = draw_shape(shape.to_record())
    assert closed(mesh) and faces_out(mesh)
    first = mesh.positions[np.isclose(mesh.positions[:, 2], 0)]
    middle = mesh.positions[np.isclose(mesh.positions[:, 2], 0.25)]
    end = mesh.positions[np.isclose(mesh.positions[:, 2], 2)]
    assert np.allclose(np.ptp(middle[:, :2], axis=0), np.ptp(first[:, :2], axis=0)[::-1])
    assert np.allclose(np.ptp(end[:, :2], axis=0), np.ptp(middle[:, :2], axis=0))
    assert np.unique(mesh.positions[(mesh.positions[:, 2] > 0) & (mesh.positions[:, 2] < 0.25), 2]).size > 2
    assert not np.any((mesh.positions[:, 2] > 0.25) & (mesh.positions[:, 2] < 2))


def test_closed_list_checks_the_relative_end_turn_and_welds_a_shifted_seam():
    pts = geom.rounded_path([(0, 0, 0), (0.8, 0, 0), (0.8, 0.7, 0), (0, 0.7, 0)], 0.2, closed=True)
    end_angles = np.linspace(20, 110, len(pts))
    mesh = draw_shape(sweep((0.032, 0.032), pts, closed=True, twist=end_angles, crease_deg=45).to_record())
    assert closed(mesh) and faces_out(mesh)
    same_points = np.vstack([pts, pts[0]])
    explicit = draw_shape(sweep((0.032, 0.032), same_points, closed=True,
                                twist=np.r_[end_angles, end_angles[-1]], crease_deg=45).to_record())
    assert np.array_equal(explicit.positions, mesh.positions)
    across_seam = draw_shape(sweep((0.032, 0.032), same_points, closed=True,
                                   twist=np.r_[np.linspace(20, 80, len(pts)), 110]).to_record())
    assert closed(across_seam) and faces_out(across_seam)
    assert len(across_seam.positions) > len(mesh.positions)
    with pytest.raises(ValueError, match="ends cannot meet") as refused:
        draw_shape(sweep((0.032, 0.032), pts, closed=True, twist=np.linspace(20, 100, len(pts))).to_record())
    assert refused.value.next == "make the final angle minus the first a multiple of 90 degrees for this outline"


@pytest.mark.parametrize("bad", [[0], [0, float("inf")], [False, 20], [0, "90"], [[0], [90]]])
def test_twist_list_needs_one_finite_angle_for_each_point(bad):
    with pytest.raises(ValueError, match="sweep twist"):
        sweep((0.1, 0.04), [(0, 0, 0), (0, 0, 1)], twist=bad)


def test_huge_twist_is_refused_before_allocating_rings():
    with pytest.raises(ValueError, match="one part may have"):
        sweep((0.1, 0.04), [(0, 0, 0), (0, 0, 1)], twist=[-1e300, 1e300])


@pytest.mark.parametrize("bad", [True, -1, 181, float("nan"), "bad", np.complex128(45)])
def test_sweep_crease_must_be_an_angle_in_range(bad):
    with pytest.raises(ValueError, match="sweep crease_deg"):
        sweep((0.1, 0.04), [(0, 0, 0), (0, 0, 1)], crease_deg=bad)


def test_worked_bent_frame_builds_and_checks_on_sdk_cli_and_stdio(workspace):
    docs = read_skill("greenware-author-asset", "references/construction-techniques.md")
    example = next(block for block in docs.split("```") if 'Asset("bent_frame")' in block)
    program = Path("programs/bent_frame.gw.py")
    program.write_text(example.removeprefix("python\n"), encoding="utf-8")
    digests = []
    for route in (sdk, cli, mcp):
        built = route("build", program=program.as_posix(), out=route.__name__)
        assert built.get("asset") == "bent_frame", built
        glb = Path(built["bundle"]) / "bent_frame.glb"
        digests.append(hashlib.sha256(glb.read_bytes()).hexdigest())
    assert len(set(digests)) == 1
    result = three_ways("check", bundle=built["bundle"])
    assert result["ok"], result



def test_the_pilot_bench_still_folds_at_its_briefed_width():
    # Centreline from the brief: 2.40 m straight runs, 0.195 m bends, and a half-turn on the +X end.
    radius, center = 0.195, 0.225
    x = np.linspace(-1.2, 1.2, 96, endpoint=False)
    angle = np.linspace(0, np.pi, 120, endpoint=False)
    top = np.column_stack([x, np.zeros_like(x), np.full_like(x, 0.42)])
    floor = np.column_stack([-x, np.zeros_like(x), np.full_like(x, 0.03)])
    end = np.column_stack([1.2 + radius * np.sin(angle), np.zeros_like(angle), center + radius * np.cos(angle)])
    other = end * [-1, 1, -1] + [0, 0, 2 * center]
    loop = np.vstack([top, end, floor, other])
    ease = np.clip((np.degrees(angle) - 40) / 100, 0, 1)
    authored_twist = np.r_[np.zeros(len(x)), 180 * ease**2 * (3 - 2 * ease),
                           np.full(len(x) + len(angle), 180.)]
    untwisted = draw_shape(sweep((0.40, 0.06), loop, closed=True).to_record())
    assert closed(untwisted)
    for twist in (180, authored_twist):
        with pytest.raises(ValueError, match="path bends more tightly there than the outline is wide; ease the bend"):
            draw_shape(sweep((0.40, 0.06), loop, closed=True, twist=twist).to_record())



def test_symmetry_refusal_names_the_fix_through_each_route(workspace):
    program = Path("programs/bad_seam.gw.py")
    program.write_text(
        "from greenware import Asset, sweep\n"
        "PARAMS = {}\n"
        "def build(p):\n"
        "    a = Asset('bad_seam')\n"
        "    a.material('steel')\n"
        "    path = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]\n"
        "    a.part(sweep((0.1, 0.1), path, closed=True, twist=[10, 20, 40, 90]), "
        "material='steel', group='frame')\n"
        "    return a\n",
        encoding="utf-8",
    )
    error = three_ways("build", program=program.as_posix())["error"]
    assert error["code"] == "BAD_GEOMETRY"
    assert "80 degrees" in error["message"] and "ends cannot meet" in error["message"]
    assert error["next"] == "make the final angle minus the first a multiple of 90 degrees for this outline"
