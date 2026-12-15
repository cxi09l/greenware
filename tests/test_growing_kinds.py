"""M0-13: growing things: ribbon, stem and tube, placed along their parents, sharing their wind beat."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, box, ribbon, stem, tube
from greenware.bundle.read import read_bundle
from greenware.draw.kinds import draw_shape, sides_for
from greenware.draw.merge import draw_level, phases, world_transforms
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways
from test_cut import closed, faces_out, volume

PLANT = "programs/plant.gw.py"


def record(asset: Asset) -> PartsRecord:
    return PartsRecord.model_validate(asset.to_record(source="", params={}))


def test_a_ribbon_is_a_blade_facing_its_front():
    mesh = draw_shape(ribbon(0.12, 0.05).to_record())
    assert len(mesh.indices) == 9  # four quads and a pointed tip
    assert faces_out(mesh) and np.allclose(mesh.normals, [0, -1, 0])
    assert mesh.uv0[:, 1].min() == 0 and mesh.uv0[:, 1].max() == 1
    assert mesh.positions[:, 2].max() == pytest.approx(0.12)
    assert mesh.positions[:, 0].max() == pytest.approx(0.025)  # the widest station is the full width
    p, t = mesh.positions, mesh.indices.astype(int)
    area = np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1)
    assert area.min() > 1e-9, "the pointed tip leaves no zero-area triangle"


def test_a_profile_shapes_the_blade():
    mesh = draw_shape(ribbon(1.0, 0.2, profile=[1, 1]).to_record())
    assert len(mesh.indices) == 2 and np.allclose(np.abs(mesh.positions[:, 0]), 0.1)


def test_a_stem_is_a_closed_three_sided_stalk():
    mesh = draw_shape(stem(0.5, 0.02).to_record())
    assert closed(mesh.positions, mesh.indices) and faces_out(mesh)
    assert volume(mesh) == pytest.approx(3 / 2 * 0.02 ** 2 * math.sin(2 * math.pi / 3) * 0.5)


def test_a_stem_tapering_to_a_point_stays_closed():
    mesh = draw_shape(stem(0.5, (0.02, 0.0)).to_record())
    assert closed(mesh.positions, mesh.indices) and faces_out(mesh)
    assert np.all(np.linalg.norm(mesh.normals, axis=1) > 0.99)
    assert volume(mesh) == pytest.approx(3 / 2 * 0.02 ** 2 * math.sin(2 * math.pi / 3) * 0.5 / 3)


def test_a_tube_is_round():
    mesh = draw_shape(tube(0.3, (0.05, 0.04)).to_record())
    n = sides_for(0.05)
    assert closed(mesh.positions, mesh.indices) and faces_out(mesh)
    assert len(mesh.indices) == 2 * n + 2 * n


def test_a_bend_curls_toward_minus_y():
    mesh = draw_shape(stem(1.0, 0.01, bend=90).to_record())
    assert closed(mesh.positions, mesh.indices) and faces_out(mesh)
    r = 1.0 / (math.pi / 2)
    tip = mesh.positions[np.argmin(mesh.positions[:, 1])]
    assert tip[1] == pytest.approx(-r, abs=0.011) and tip[2] == pytest.approx(r, abs=0.011)


def _plant_on(parent):
    asset = Asset("p")
    trunk = asset.part(parent, group="culm", material="bark")
    asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=trunk, along=0.5, turn=(90, 0, 0))
    asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=trunk, along=0.25, turn=(90, 0, 90))
    asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=trunk, along=1.0)
    return world_transforms(record(asset))


def polygon_reach(radius: float, sides: int, toward_deg: float) -> float:
    """How far a regular polygon of `sides` with a corner at 0 degrees reaches toward `toward_deg`: from its
    centre to its outline in that direction, worked out from the polygon alone."""
    step = 2 * math.pi / sides
    phi = math.radians(toward_deg) % (2 * math.pi)
    side = (math.floor(phi / step) + 0.5) * step  # the middle of the side that direction crosses
    return radius * math.cos(math.pi / sides) / math.cos(phi - side)


@pytest.mark.parametrize("parent, sides", [(stem(0.4, 0.02), 3), (tube(0.4, 0.02), sides_for(0.02))])
def test_along_starts_on_the_parents_surface(parent, sides):
    # The surface as drawn, in the direction the child leans: for three sides, a corner at +X and 11.5 mm
    # toward -Y; for a tube, whose corners include both directions, its full radius.
    front, right = polygon_reach(0.02, sides, 270), polygon_reach(0.02, sides, 0)
    _, toward_front, toward_right, tip = _plant_on(parent)
    assert np.allclose(toward_front[:3, 3], [0, -front, 0.2])  # leaning toward -Y, out on that side
    assert np.allclose(toward_front[:3, :3] @ [0, 0, 1], [0, -1, 0])
    assert np.allclose(toward_right[:3, 3], [right, 0, 0.1])  # turned 90 about the stem: toward +X
    assert np.allclose(toward_right[:3, :3] @ [0, 0, 1], [1, 0, 0])
    assert np.allclose(tip[:3, 3], [0, 0, 0.4]) and np.allclose(tip[:3, :3], np.eye(3))  # straight on


def test_the_opposite_side_of_three_is_a_flat():
    asset = Asset("p")
    trunk = asset.part(stem(0.4, 0.02), group="culm", material="bark")
    asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=trunk, along=0.5, turn=(90, 0, -90))
    left = world_transforms(record(asset))[1]
    assert np.allclose(left[:3, 3], [-0.02 * math.cos(math.pi / 3), 0, 0.2])  # the flat, at its inradius


def test_along_at_the_ends_leans_out_to_the_rim():
    asset = Asset("p")
    capped = asset.part(tube(0.3, (0.03, 0.01)), group="culm", material="bark")
    pointed = asset.part(stem(0.4, (0.02, 0.0)), group="culm", material="bark", at=(1, 0, 0))
    for on, share in ((capped, 0.0), (capped, 1.0), (pointed, 1.0)):
        asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=on, along=share, turn=(90, 0, 90))
    foot, top, tip = (m[:3, 3] for m in world_transforms(record(asset))[2:])
    n = sides_for(0.03)
    assert np.allclose(foot, [polygon_reach(0.03, n, 0), 0, 0])  # the foot ring, not the cap's centre
    assert np.allclose(top, [polygon_reach(0.01, n, 0), 0, 0.3])
    assert np.allclose(tip, [1, 0, 0.4])  # a point tip is all surface


def foot_of(mesh) -> np.ndarray:
    """The foot of a pointed child ribbon (profile [0, 1]): its one vertex at the start."""
    (i,) = np.flatnonzero(mesh.uv0[:, 1] == 0)
    return mesh.positions[i].astype(np.float64)


def distance_to_mesh(point: np.ndarray, mesh) -> float:
    """The shortest distance from a point to a mesh's triangles: measured, independent of placement."""
    tri = mesh.positions.astype(np.float64)[mesh.indices.astype(np.int64)]
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    normal = np.cross(b - a, c - a)
    area = np.linalg.norm(normal, axis=1)
    a, b, c, normal = a[area > 1e-15], b[area > 1e-15], c[area > 1e-15], normal[area > 1e-15]
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    height = np.einsum("ij,ij->i", point - a, normal)
    flat = point - height[:, None] * normal
    inside = np.ones(len(a), dtype=bool)
    for x, y in ((a, b), (b, c), (c, a)):
        inside &= np.einsum("ij,ij->i", np.cross(y - x, flat - x), normal) >= -1e-12
    best = np.where(inside, np.abs(height), np.inf)
    for x, y in ((a, b), (b, c), (c, a)):
        edge = y - x
        s = np.clip(np.einsum("ij,ij->i", point - x, edge) / np.einsum("ij,ij->i", edge, edge), 0, 1)
        best = np.minimum(best, np.linalg.norm(point - x - s[:, None] * edge, axis=1))
    return float(best.min())


LEANS = {"front": (90, 0, 0), "right": (90, 0, 90), "left": (90, 0, -90), "oblique": (60, 0, 35),
         "straight": None, "spiral": (0, 0, 137.5)}


@pytest.mark.parametrize("parent", [
    stem(0.4, 0.02),
    stem(0.4, (0.02, 0.0), bend=45),
    tube(0.3, (0.03, 0.01), bend=30),
    tube(0.3, 0.02, at=(0.1, 0.0, 0.05), turn=(10, 20, 30)),
    ribbon(0.4, 0.04, profile=[1, 1], bend=10),
    ribbon(0.3, 0.05, bend=60),
], ids=["three-sided", "bent-pointed", "bent-tube", "placed-tube", "bent-sheet", "curled-leaf"])
@pytest.mark.parametrize("share", [0.0, 0.33, 0.5, 1.0])
def test_along_feet_lie_on_the_drawn_parent(parent, share):
    asset = Asset("p")
    trunk = asset.part(parent, group="culm", material="parent")
    for name, turn in LEANS.items():
        asset.part(ribbon(0.05, 0.01, profile=[0, 1]), group="leaf", material=name, on=trunk, along=share,
                   turn=turn)
    meshes = {p.material: p.mesh for p in draw_level(record(asset)).primitives}
    for name in LEANS:
        gap = distance_to_mesh(foot_of(meshes[name]), meshes["parent"])
        assert gap < 1e-6, f"{name}: the foot is {gap * 1000:.3f} mm off the drawn parent"


def test_an_unturned_child_starts_on_the_side_it_faces():
    """A child that grows straight on from inside the stalk must still start on its
    surface. Proposal: on the side it faces, its own -Y, so a turn about the axis alone picks the side."""
    def feet(sides_turns):
        asset = Asset("p")
        trunk = asset.part(stem(0.4, 0.02), group="culm", material="bark")
        for i, (share, turn) in enumerate(sides_turns):
            asset.part(ribbon(0.05, 0.01, profile=[0, 1]), group="leaf", material=f"m{i}", on=trunk,
                       along=share, turn=turn)
        meshes = {p.material: p.mesh for p in draw_level(record(asset)).primitives}
        return meshes, [foot_of(meshes[f"m{i}"]) for i in range(len(sides_turns))]

    cases = [(0.37, None), (0.5, (0, 0, 90)), (0.5, (0, 0, 137.5)), (1.0, None)]
    meshes, (front, right, spiral, tip) = feet(cases)
    assert np.allclose(front, [0, -polygon_reach(0.02, 3, 270), 0.4 * 0.37])  # its front: -Y
    assert np.allclose(right, [polygon_reach(0.02, 3, 0), 0, 0.2])  # turned 90 about the axis: +X, a corner
    reach_ = polygon_reach(0.02, 3, 270 + 137.5)
    angle = math.radians(270 + 137.5)
    assert np.allclose(spiral, [reach_ * math.cos(angle), reach_ * math.sin(angle), 0.2])
    assert np.allclose(tip, [0, 0, 0.4])  # at the end: the cap's centre, already surface
    for foot in (front, right, spiral, tip):
        assert distance_to_mesh(foot, meshes["bark"]) < 1e-6
    _, again = feet(cases)
    assert all(np.array_equal(a, b) for a, b in zip((front, right, spiral, tip), again))  # deterministic


def test_along_follows_a_bent_parent():
    *_, tip = _plant_on(stem(1.0, 0.01, bend=90))
    r = 1.0 / (math.pi / 2)
    assert np.allclose(tip[:3, 3], [0, -r, r]) and np.allclose(tip[:3, :3] @ [0, 0, 1], [0, -1, 0])


def test_the_wind_beat_is_shared_down_on():
    from greenware.draw.merge import beat_at

    asset = Asset("p")
    a = asset.part(stem(0.4, 0.02), group="culm", material="bark")
    b = asset.part(stem(0.4, 0.02), group="culm", material="bark", at=(1, 0, 0))
    leaf = asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=a, along=0.5, turn=(60, 0, 0))
    asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=leaf, along=0.5)
    asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=b, along=0.5, turn=(60, 0, 0))
    asset.behaviour("wind")
    beat = phases(record(asset))
    assert beat[2] == beat[3] == beat[0] and beat[4] == beat[1] and beat[0] != beat[1]
    level = draw_level(record(asset))
    for prim in level.primitives:
        for pid in np.unique(prim.mesh.values["part"]).astype(int):
            mask = prim.mesh.values["part"] == pid
            assert np.allclose(prim.mesh.values["phase"][mask], beat_at(beat[pid], prim.mesh.positions[mask]))


def test_made_things_carry_no_wind_beat():
    asset = Asset("b")
    asset.part(box(1, 1, 1), group="g", material="stone")
    values = draw_level(record(asset)).primitives[0].mesh.values
    assert "phase" not in values and "kind" not in values


def test_along_is_refused_where_it_means_nothing(workspace):
    asset = Asset("p")
    trunk = asset.part(stem(0.4, 0.02), group="culm", material="bark")
    with pytest.raises(ValueError, match="needs on="):
        asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", along=0.5)
    with pytest.raises(ValueError, match="not both"):
        asset.part(ribbon(0.1, 0.04), group="leaf", material="leaf", on=trunk, along=0.5, at=(0, 0, 0))
    (workspace / "programs" / "along.gw.py").write_text(
        "from greenware import Asset, box, ribbon\n\n\n"
        "def build(p):\n"
        "    a = Asset('along')\n"
        "    b = a.part(box(1, 1, 1), group='base', material='stone')\n"
        "    a.part(ribbon(0.1, 0.04), group='leaf', material='leaf', on=b, along=0.5)\n"
        "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/along.gw.py")
    assert r["error"]["code"] == "BAD_RECORD" and "growing parent" in r["error"]["message"]


def test_plant_builds_alike_three_ways(workspace):
    r = three_ways("build", program=PLANT)
    assert r["parts"] == 2 + 4 + 12 and r["materials"] == ["stone", "bark", "leaf"]
    b = read_bundle(workspace / r["bundle"])
    side = b.sidecar
    # Without behaviour("wind"), only `part` is packed.
    assert set(side["values"]) == {"part"}
    assert sum(1 for p in side["parts"] if p["group"] == "leaf") == 12
    for prim in b.levels[0][1]:
        assert closed(prim.positions, prim.indices) or prim.material == "leaf"


@pytest.mark.engine
def test_plant_lands_alike_in_all_five(workspace):
    from engines.common import keep

    built = sdk("build", program=PLANT)
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        assert e["checks"]["unmatched"] == 0 and e["checks"]["facing"] == 1.0, e
    keep("M0-13", {"plant.matrix.json": result, "plant.matrix.png": Path(result["sheet"]),
                   "plant.build.json": built})


def test_sheets_are_drawn_two_sided(workspace):
    """A ribbon is a sheet with no inside: its material is two-sided in the GLB and the sidecar; the
    other materials stay one-sided, written exactly as before."""
    r = sdk("build", program=PLANT)
    b = read_bundle(workspace / r["bundle"])
    assert b.sidecar["materials"] == {"stone": {"role": "stone"}, "bark": {"role": "bark"},
                                      "leaf": {"role": "leaf", "two_sided": True}}
    doc, _ = b.levels[0]
    assert {m["name"]: m.get("doubleSided", False) for m in doc["materials"]} == {
        "stone": False, "bark": False, "leaf": True}
    box = sdk("build", program="programs/box.gw.py")
    assert box["fingerprint"].startswith("4ab9a171")  # an asset without sheets is unchanged


def test_matrix_checks_which_materials_are_two_sided(workspace):
    from greenware.matrix.compare import compare

    b = read_bundle(workspace / sdk("build", program=PLANT)["bundle"])

    def two_sided_mismatches(receipt: dict) -> list[str]:
        return [m for m in compare("blender", receipt, b)[0] if m.startswith("two-sided")]

    assert two_sided_mismatches({"two_sided": ["leaf"]}) == []
    assert two_sided_mismatches({}) == ["two-sided materials: missing from the receipt"]
    assert two_sided_mismatches({"two_sided": []}) == ["two-sided materials: [], expected ['leaf']"]
    assert two_sided_mismatches({"two_sided": ["bark", "leaf"]}) == [
        "two-sided materials: ['bark', 'leaf'], expected ['leaf']"]


def test_a_malformed_two_sided_list_is_a_mismatch_and_later_engines_still_report(workspace):
    """An object, null or a mixed list must not pass or stop the matrix."""
    from unittest.mock import patch

    from greenware import matrix
    from greenware.matrix.corners import bundle_corners

    built = sdk("build", program=PLANT)
    b = read_bundle(workspace / built["bundle"])
    corners = bundle_corners(b)
    receipt = {"asset": built["asset"], "bounds": built["bounds"], "picture": "picture.png",
               "levels": [{"level": 0, "triangles": built["levels"][0]["triangles"],
                           "materials": built["materials"]}],
               "corners": {"position": corners.position.tolist(), "normal": corners.normal.tolist(),
                           "uv": {str(k): a.tolist() for k, a in corners.uv.items()},
                           "material": corners.material.tolist()}}
    sent = {}

    def readback(engine, bundle_dir, out):
        from helpers.stand_in import comparison, loaded

        out.mkdir(parents=True, exist_ok=True)
        return {**receipt, "two_sided": sent[engine], "loaded": loaded(bundle_dir), **comparison(engine, bundle_dir, out)}, 0.0

    for bad in ({"leaf": False}, None, ["leaf", 1]):
        sent.update(blender=bad, godot=["leaf"])
        with patch("greenware.matrix.run.run_engine", readback):
            result = matrix(built["bundle"], ["blender", "godot"])
        blender, godot = result.engines
        assert not result.ok and not blender.ok
        assert f"two-sided materials: {bad!r} is not a list of material names" in blender.mismatches
        assert godot.engine == "godot" and not any(m.startswith("two-sided") for m in godot.mismatches)
    sent.update(blender=["leaf"])
    with patch("greenware.matrix.run.run_engine", readback):
        good = matrix(built["bundle"], ["blender"])
    assert good.ok, good.engines[0].mismatches
