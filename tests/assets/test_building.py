"""Measure the visitor shelter in metres, directly from the imported triangles and collision."""
import json
from pathlib import Path

import numpy as np
import pytest

from greenware.matrix.corners import level_corners
from greenware.matrix.engines import FRAMES
from helpers.three_ways import sdk, three_ways


PROGRAM = "programs/building.gw.py"
BOUNDS = [[-3.20, -2.25, 0.00], [3.20, 2.25, 3.55]]
PIVOT = [-1.59, -2.035, .17]
TOL = .0001


def test_building_has_cut_walls_a_hinged_leaf_and_a_near_only_interior(workspace):
    built = three_ways("build", program=PROGRAM)
    assert "error" not in built, built
    folder = Path(built["bundle"])
    record = json.loads((folder / "building.parts.json").read_bytes())
    groups = {p["group"]: p for p in record["parts"]}
    assert {"front_cladding", "east_cladding", "door", "floor", "roof", "inside"} <= groups.keys()
    assert all(groups[g]["shape"]["kind"] == "cut" for g in ("front_cladding", "east_cladding"))
    assert groups["door"]["moves"]["kind"] == "hinge"
    assert record["levels"]["rules"]["inside"] == {"drop": 1}
    assert len(built["levels"]) == 2
    assert built["levels"][0]["triangles"] > built["levels"][1]["triangles"] > 0
    for groups in (["door", "handle"], ["door", "hinge_jamb"], ["door", "latch_jamb"],
                   ["door", "head_jamb"], ["front_cladding", "hinge_jamb"]):
        gap = sdk("measure", bundle=built["bundle"], gap=groups)["gap"]["metres"]
        assert gap < TOL, (groups, gap)


def crossings(triangles, axis, point, interval):
    """Intersect a finite axis-parallel line with the triangle soup, including shared edges."""
    plane = [i for i in range(3) if i != axis]
    flat = triangles[:, :, plane]
    a, b, c = flat[:, 0], flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]
    delta = np.array(point) - a

    def det(u, v):
        return u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]

    den = det(b, c)
    keep = np.abs(den) > 1e-10
    t = det(delta[keep], c[keep]) / den[keep]
    u = det(b[keep], delta[keep]) / den[keep]
    z = triangles[keep, :, axis]
    hits = z[:, 0] + t * (z[:, 1] - z[:, 0]) + u * (z[:, 2] - z[:, 0])
    inside = (t >= -1e-7) & (u >= -1e-7) & (t + u <= 1 + 1e-7)
    return hits[inside & (hits >= interval[0]) & (hits <= interval[1])]


def assert_building_import(entry, native):
    engine = entry["engine"]
    assert entry["ok"], (engine, entry["mismatches"], entry["error"])
    frame = FRAMES[engine]
    assert len(native["levels"]) == 2
    errors = []
    for level in range(2):
        corners = frame.to_program(level_corners(native, level)["position"])
        triangles = corners.reshape(-1, 3, 3)
        bounds = np.stack([corners.min(axis=0), corners.max(axis=0)])
        errors.append(float(np.max(np.abs(bounds - BOUNDS))))
        assert errors[-1] < TOL, (engine, level, bounds)
        # Front and east wall thickness, clear apertures and adjacent solid wall.
        for axis, reach, holes, solids in (
            (1, (-2.001, -1.799), [(-1.42, .43), (-.56, 1.99), (.62, 1.18), (2.17, 1.98)],
             [(-1.75, 1.10), (-.27, 1.80), (-1.12, 2.46), (1.32, .87), (1.32, 2.35)]),
            (0, (2.799, 3.001), [(-.78, 1.17), (.82, 1.98)],
             [(-1.08, 1.34), (1.11, 1.34), (.31, .87), (.31, 2.36)]),
        ):
            for point in holes:
                assert not len(crossings(triangles, axis, point, reach)), (engine, level, point)
            for point in solids:
                hits = crossings(triangles, axis, point, reach)
                assert len(hits) >= 2 and np.ptp(hits) == pytest.approx(.18, abs=TOL), (engine, point, hits)
        # Each ray meets two distinct faces on the same plane: the rear of the closed
        # leaf and the front of its jamb, or the rear of the handle and the leaf face.
        contacts = [("hinge jamb", -1.583, 1.243, -2.035), ("latch jamb", -.417, 1.243, -2.035),
                    ("head jamb", -1.117, 2.252, -2.035), ("handle", -.545, 1.197, -2.075)]
        for label, x, z, plane in contacts:
            hits = crossings(triangles, 1, (x, z), (plane-TOL, plane+TOL))
            assert len(hits) == 2, (engine, level, label, "contact faces", hits)
        # A vertical line through the bench seat should cross the seat only at level 0.
        seat = crossings(triangles, 2, (.38, 1.18), (.50, .80))
        assert bool(len(seat)) == (level == 0), (engine, level, seat)

    joint, = native["joints"]
    assert (joint["node"], joint["kind"], sorted(joint["limits"])) == ("door", "hinge", [-90, 0])
    assert np.max(np.abs(frame.to_program(joint["pivot"]) - PIVOT)) < TOL
    poses = {m["at"]: frame.to_program(m["corners"]["position"]).reshape(-1, 3, 3) for m in joint["moved"]}
    for z in (.17, 2.26):
        for angle, free in ((0, [-.41, -2.035, z]), (-90, [-1.59, -3.215, z])):
            vertices = poses[angle].reshape(-1, 3)
            for target in ([-1.59, -2.035, z], free):
                assert np.min(np.linalg.norm(vertices - target, axis=1)) < TOL, (engine, angle, target)
    assert len(crossings(poses[0], 1, (-1.08, 1.38), (-2.11, -1.79)))
    assert not len(crossings(poses[-90], 1, (-1.08, 1.38), (-3.3, -1.79)))

    # Sweep a 0.60 m wide, 1.80 m tall visitor from outside through the opening.
    bodies = {}
    for collider in native["collision"]:
        points = frame.to_program(collider["corners"] if collider["shape"] == "box" else collider["points"])
        bodies[collider["group"]] = (points.min(axis=0), points.max(axis=0))

    def obstacles(lo, hi):
        return {name for name, (a, b) in bodies.items() if np.all(hi > a) and np.all(lo < b)}

    assert not obstacles(np.array([-1.30, -3.0, .18]), np.array([-.70, -.8, 1.98]))
    for x, group in ((-1.72, "front_left"), (-.28, "front_middle")):
        assert group in obstacles(np.array([x-.02, -2.10, .2]), np.array([x+.02, -1.74, 1.96]))
    for x, z, group in ((1.25, 1.65, None), (1.25, .85, "front_sill"), (1.25, 2.38, "front_header")):
        hits = obstacles(np.array([x-.02, -2.10, z-.02]), np.array([x+.02, -1.74, z+.02]))
        assert hits == ({group} if group else set()), (engine, x, z, hits)
    for y, z, group in ((.22, 1.65, None), (.22, .85, "east_sill"), (.22, 2.38, "east_header")):
        hits = obstacles(np.array([2.78, y-.02, z-.02]), np.array([3.10, y+.02, z+.02]))
        assert hits == ({group} if group else set()), (engine, y, z, hits)
    assert {"floor", "roof", "west", "back", "hinge_jamb", "latch_jamb", "head_jamb"} <= bodies.keys()
    return {"bounds_worst_mm": 1000 * max(errors), "collision_shapes": len(bodies), "levels": 2,
            "hinge_limits_deg": sorted(poses), "visitor_clearance_m": [.60, 1.80]}


@pytest.mark.engine
def test_building_geometry_door_and_collision_in_five_engines(workspace):
    built = sdk("build", program=PROGRAM)
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    assert {entry["engine"] for entry in result["engines"]} == set(FRAMES)
    for entry in result["engines"]:
        assert_building_import(entry, json.loads(Path(entry["receipt"]).read_bytes()))
