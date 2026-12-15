"""M0-19: collision and gameplay data reach the sidecar, alike through the SDK, the CLI and MCP.

`collision(groups=, shape=)` fits one shape per group to the group's level-0 vertices, in the asset's frame: an
oriented box, a capsule or a convex hull, each containing every vertex. `gameplay(surface=, mass_kg=, project=)`
names each group's surface, the mass, and a project's own data under its own namespace, which the importers carry
without reading and report as skipped. An asset that says neither keeps `"gameplay": {}` and its fingerprint."""
from __future__ import annotations

import hashlib
import json
import math
import re

import numpy as np
import pytest

from greenware.bundle.frame import from_gltf
from greenware.bundle.read import read_bundle
from helpers.three_ways import every_route, sdk, three_ways

CRATE = "programs/crate.gw.py"

def _side(workspace, program: str = CRATE, params: dict | None = None) -> dict:
    r = sdk("build", program=program, params=params or {})
    return json.loads((workspace / r["bundle"] / f"{r['asset']}.gw.json").read_text(encoding="utf-8"))

def _group_points(workspace, program: str, group: str) -> np.ndarray:
    """The group's level-0 vertices as written (float32), in the asset's frame (Z up, metres)."""
    r = sdk("build", program=program)
    b = read_bundle(workspace / r["bundle"])
    side = b.sidecar
    ids = [p["id"] for p in side["parts"] if p["group"] == group]
    where = side["values"]["part"]
    points = []
    for prim, pos, _ in b.at_rest(0):
        part = np.rint(prim.uv_sets[where["set"]][:, "xy".index(where["channel"])]).astype(int)
        points.append(from_gltf(pos)[np.isin(part, ids)])
    return np.concatenate(points)

def _inside_box(points, shape, tol=1e-6) -> bool:
    axes = np.asarray(shape["axes"], dtype=np.float64)
    local = (points - np.asarray(shape["center"])) @ axes.T
    return bool(np.all(np.abs(local) <= np.asarray(shape["size"]) / 2 + tol))

def _inside_capsule(points, shape, tol=1e-6) -> bool:
    c, a = np.asarray(shape["center"]), np.asarray(shape["axis"])
    half = shape["length"] / 2
    t = np.clip((points - c) @ a, -half, half)
    return bool(np.all(np.linalg.norm(points - (c + np.outer(t, a)), axis=1) <= shape["radius"] + tol))

def _inside_hull(points, shape, tol=1e-6) -> bool:
    """Every point on the inner side of each face of the hull of the shape's points (Manifold's faces wind
    counter-clockwise seen from outside)."""
    import manifold3d  # noqa: PLC0415 (only for this check)
    mesh = manifold3d.Manifold.hull_points(np.asarray(shape["points"], dtype=np.float64)).to_mesh()
    v = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
    tri = np.asarray(mesh.tri_verts)
    a, b, c = v[tri[:, 0]], v[tri[:, 1]], v[tri[:, 2]]
    n = np.cross(b - a, c - a)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    return bool(np.all(points @ n.T - np.einsum("ij,ij->i", a, n) <= tol))

def test_the_crate_carries_its_collision_and_gameplay_three_ways(workspace):
    r = three_ways("build", program=CRATE)
    side = json.loads((workspace / r["bundle"] / "crate.gw.json").read_text(encoding="utf-8"))
    g = side["gameplay"]
    assert [(s["group"], s["shape"]) for s in g["collision"]] == [("body", "box"), ("handle", "capsule"),
                                                                  ("lid", "hull")], g
    assert g["surface"] == {"body": "wood", "handle": "metal", "lid": "wood"} and g["mass_kg"] == 12.5, g
    assert g["project"] == {"studio": {"loot_table": "crate_small", "breakable": True}}, g

@pytest.mark.parametrize("group, inside", [("body", _inside_box), ("handle", _inside_capsule), ("lid", _inside_hull)])
def test_each_shape_holds_every_vertex_of_its_group(workspace, group, inside):
    side = _side(workspace)
    (shape,) = [s for s in side["gameplay"]["collision"] if s["group"] == group]
    assert inside(_group_points(workspace, CRATE, group), shape), shape

def test_a_box_part_gets_its_own_box_back(workspace):
    """The crate's body is one turned box: its collision box is that box, to the micrometre, turned with it."""
    side = _side(workspace)
    (body,) = [s for s in side["gameplay"]["collision"] if s["group"] == "body"]
    assert np.allclose(sorted(body["size"]), sorted([0.6, 0.4, 0.35]), atol=2e-6), body
    assert np.allclose(np.abs(np.linalg.det(np.asarray(body["axes"]))), 1.0), body

def test_an_asset_without_collision_or_gameplay_is_unchanged(workspace):
    assert _side(workspace, "programs/box.gw.py")["gameplay"] == {}


def test_a_hulls_corners_are_vertices_of_its_group(workspace):
    side = _side(workspace)
    (lid,) = [s for s in side["gameplay"]["collision"] if s["group"] == "lid"]
    have = {tuple(round(float(c), 6) + 0.0 for c in v) for v in _group_points(workspace, CRATE, "lid")}
    assert lid["points"] and {tuple(p) for p in lid["points"]} <= have, lid


HEAD = ("from greenware import Asset, box, hinge\n\n\ndef build(p):\n    a = Asset('refused')\n"
        "    body = a.part(box(0.4, 0.3, 0.2), group='body', material='wood')\n")
FLAP = ("    a.part(box(0.1, 0.01, 0.1), group='flap', material='wood', on=body, at=(0, -0.15, 0.2),\n"
        "           moves=hinge('x', (0, 90)))\n")
THIN = ("    a.part(box(0.3, 0.2, 0.0005), group='sheet', material='wood', on=body, at=(0, 0, 0.3),\n"
        "           turn=(20, 10, 30))\n")
LINE = ("    a.part(box(0.3, 0.0004, 0.0004), group='wire', material='wood', on=body, at=(0, 0, 0.3),\n"
        "           turn=(0, 0, 30))\n")
# Each case: the program's lines after the body, and what the refusal must say, so each is refused for its own
# reason (the code alone would pass a case refused for another).
REFUSED = {
    "an unknown group": ("    a.collision(groups=['nothing'], shape='box')\n", "no group nothing"),
    "a group named twice": ("    a.collision(groups=['body'], shape='box')\n"
                            "    a.collision(groups=['body'], shape='hull')\n", "body is named twice"),
    "a group named twice in one call": ("    a.collision(groups=['body', 'body'], shape='box')\n",
                                        "body is named twice"),
    "an unknown shape": ("    a.collision(groups=['body'], shape='sphere')\n", "'sphere' is not one of"),
    "groups given as one name": ("    a.collision(groups='body', shape='box')\n", "takes a list of group names"),
    "a proxy on the moving flap": (FLAP + "    a.collision(groups=['flap'], shape='box')\n",
                                   "proxy needs a fixed group"),
    "a box thinner than 1 mm": (THIN + "    a.collision(groups=['sheet'], shape='box')\n", "under the 1 mm"),
    "a hull thinner than 1 mm": (THIN + "    a.collision(groups=['sheet'], shape='hull')\n", "under the 1 mm"),
    "a capsule around a line": (LINE + "    a.collision(groups=['wire'], shape='capsule')\n", "under the 1 mm"),
    "a surface for an unknown group": ("    a.gameplay(surface={'nothing': 'wood'})\n",
                                       "group the asset does not have"),
    "a surface name with spaces": ("    a.gameplay(surface={'body': 'old wood'})\n", "must be a lower-case name"),
    "a mass of zero": ("    a.gameplay(mass_kg=0)\n", "above 0"),
    "a mass that is not finite": ("    a.gameplay(mass_kg=float('inf'))\n", "finite number"),
    "a mass past the limit": ("    a.gameplay(mass_kg=2e9)\n", "at most"),
    "gameplay given twice": ("    a.gameplay(mass_kg=1)\n    a.gameplay(mass_kg=2)\n", "already given"),
    "gameplay with nothing in it": ("    a.gameplay()\n", "needs surface=, mass_kg= or project="),
    "a project namespace that is not a name": ("    a.gameplay(project={'My Studio': {}})\n",
                                               "namespace 'My Studio'"),
    "project data that is not JSON": ("    a.gameplay(project={'studio': {'when': object()}})\n", "plain JSON"),
    "project data that is too large": ("    a.gameplay(project={'studio': 'x' * 70000})\n",
                                       "more than 65536 bytes"),
}


FIXED_BODY_WITH_FLAP = HEAD + FLAP + "    a.collision(groups=['body'], shape='box')\n    return a\n"


def test_fixed_body_collision_coexists_with_a_moving_flap_three_ways(workspace):
    (workspace / "programs/refused.gw.py").write_text(FIXED_BODY_WITH_FLAP, encoding="utf-8")
    result = three_ways("build", program="programs/refused.gw.py")
    assert "error" not in result, result
    side = json.loads((workspace / result["bundle"] / "refused.gw.json").read_bytes())
    assert [(c["group"], c["shape"]) for c in side["gameplay"]["collision"]] == [("body", "box")]
    assert [(j["node"], j["limits"]) for j in side["joints"]] == [("flap", [0, 90])]


@pytest.mark.parametrize("case", sorted(REFUSED))
def test_bad_collision_and_gameplay_are_refused_for_their_own_reason(workspace, case):
    lines, says = REFUSED[case]
    program = workspace / "programs" / "refused.gw.py"
    program.write_text(HEAD + lines + "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/refused.gw.py")
    assert "error" in r and r["error"]["code"] in ("BAD_RECORD", "BAD_GEOMETRY", "PROGRAM_FAILED"), (case, r)
    assert says in r["error"]["message"], (case, r["error"])


def test_the_refused_programs_parts_build_without_the_faults(workspace):
    """The body, the thin sheet and the wire build, with the shapes and data each can take (the wire, 0.4 mm
    thin, takes none), so each refusal above is its fault's alone."""
    program = workspace / "programs" / "refused.gw.py"
    program.write_text(HEAD + THIN + LINE + "    a.collision(groups=['body'], shape='hull')\n"
                       "    a.collision(groups=['sheet'], shape='capsule')\n"
                       "    a.gameplay(surface={'body': 'wood'}, mass_kg=1, project={'studio': {'n': 1}})\n"
                       "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/refused.gw.py")
    assert "error" not in r, r


# The crate's fingerprint, the same on 3.13 and 3.11 and on the Linux test machine: it holds the fitted shapes, the hull's
# corners and the rounded axes, so a fit that moves by a micrometre moves it.
CRATE_PINNED = "4e675918abd2020f78aff30a8e65e209986057ee85a08bf8148d42ebc9b7c2e6"


def test_the_crate_is_pinned(workspace):
    assert sdk("build", program=CRATE)["fingerprint"] == CRATE_PINNED


NAMED = "programs/named_collision.gw.py"
LONG_NAME = "wide_deck_capsule_proxy_with_its_entire_authored_name"
NAMED_PROGRAM = """from greenware import Asset, box, capsule, hinge

PARAMS = {"colliders": 1}

def build(p):
    asset = Asset("named_collision")
    rail = asset.part(box(0.6, 0.2, 0.2), at=(0.4, 0.1, 0.5), turn=90, group="rail", material="wood")
    asset.part(box(0.8, 0.8, 0.2), group="deck", material="wood")
    flap = asset.part(box(0.35, 0.11, 0.17, at=(0.10, 0, 0)), at=(0.1, -0.7, 0.3),
                      turn=(10, 5, 30), moves=hinge("z", (-35, 80)), key="moving_flap",
                      group="flap", material="wood")
    if p.colliders:
        asset.collider(box(0.2, 0.05, 0.1), on=rail, at=(0.1, 0.02, 0), turn=90, name="rail_stop")
        asset.collider(capsule(0.025, 0.15, axis="+x"), at=(-0.2, 0.2, 0), name="long_name_here")
        asset.collider(box(0.15, 0.06, 0.12), at=(0.12, 0, 0), on=flap, name="flap_stop")
    return asset
""".replace("long_name_here", LONG_NAME)


def test_named_colliders_are_independent_of_drawing_and_build_three_ways(workspace):
    (workspace / NAMED).write_text(NAMED_PROGRAM, encoding="utf-8")
    bare = sdk("build", program=NAMED, params={"colliders": 0})
    assert "error" not in bare, bare
    bare_bundle = read_bundle(workspace / bare["bundle"])
    result = three_ways("build", program=NAMED)
    assert "error" not in result, result
    assert bare["warnings"] == result["warnings"] == []
    built = read_bundle(workspace / result["bundle"])
    assert bare["levels"][0]["draw_calls"] == result["levels"][0]["draw_calls"]
    assert bare_bundle.sidecar["levels"] == built.sidecar["levels"]
    assert bare_bundle.sidecar["parts"] == built.sidecar["parts"]
    assert result["fingerprint"] != bare["fingerprint"]
    rail, deck, flap = built.sidecar["gameplay"]["collision"]
    assert rail["name"] == "rail_stop" and rail["shape"] == "box"
    assert rail["center"] == [0.38, 0.2, 0.5]
    assert rail["axes"] == [[-1, 0, 0], [0, -1, 0], [0, 0, 1]]
    assert rail["size"] == [0.2, 0.05, 0.1]
    assert deck["name"] == LONG_NAME and deck["shape"] == "capsule"
    assert deck["center"] == [-0.125, 0.2, 0] and deck["length"] == 0.1
    assert flap["name"] == "flap_stop" and flap["node"] == "moving_flap"


def test_named_collider_warnings_distinguish_bounds_air_and_intersection(workspace):
    body = """    a.part(box(0.2, 0.2, 0.2), at=(0.8, 0, 0), group='far', material='wood')
    a.collider(box(0.05, 0.05, 0.05), name='outside', at=(2, 0, 0))
    a.collider(box(0.05, 0.05, 0.05), name='air', at=(0.4, 0, 0))
    a.collider(box(0.05, 0.05, 0.05), name='contained')
    a.collider(box(0.05, 0.05, 0.05), name='touches_edge', at=(0.225, 0, 0))
    return a
"""
    (workspace / NAMED).write_text(HEAD.replace("refused", "named_collision") + body, encoding="utf-8")
    result = three_ways("build", program=NAMED)
    assert "error" not in result, result
    assert result["warnings"] == [
        "collider outside extends outside the asset's bounds; check its at=, turn= and size",
        "collider outside touches no drawn part; check its at=, turn= and on=",
        "collider air touches no drawn part; check its at=, turn= and on=",
    ]
    report = three_ways("measure", bundle=result["bundle"], detail="full")
    assert report["warnings"] == result["warnings"]


@pytest.mark.parametrize(("lines", "message"), [
    ("    a.collider(box(.02,.02,.02), name='Wall')\n"
     "    a.collider(box(.02,.02,.02), name='wall')\n", "named twice"),
    ("    a.collider(box(.02,.02,.02), name='body')\n"
     "    a.collision(groups=['body'], shape='box')\n", "named twice"),
    ("    a.collider(box(.02,.02,.0005), name='thin')\n", "at least 1 mm"),
    ("    a.collider(box(.02,.02,.02, radius=.001), name='round')\n", "sharp box"),
    ("    a.collider(box(.02,.02,.02), name='bad_turn', turn=float('nan'))\n", "finite"),
])
def test_invalid_named_colliders_are_refused_three_ways(workspace, lines, message):
    (workspace / NAMED).write_text(HEAD + lines + "    return a\n", encoding="utf-8")
    result = three_ways("build", program=NAMED)
    assert message in result["error"]["message"], result


# M1-42: a hull of more corners than the engines hold is reduced to as many as they do.

FRAME = "programs/tube_frame.gw.py"
# A chair's frame of four bent round tubes, 52 sides each: one group, whose convex hull has about a thousand corners.
FRAME_PROGRAM = """import math

from greenware import Asset, sweep

SIDES, STEPS, TUBE, BEND = 52, 12, 0.014, 0.07


def bent(points):
    # The path through these points, each corner of it rounded to an arc of radius BEND.
    path = [points[0]]
    for a, b, c in zip(points, points[1:], points[2:]):
        u, v = ([(q - p) / math.dist(a, b) for p, q in zip(b, a)], [(q - p) / math.dist(b, c) for p, q in zip(b, c)])
        cos = sum(p * q for p, q in zip(u, v))
        half = math.acos(cos) / 2
        back, centre = BEND / math.tan(half), BEND / math.sin(half)
        mid = [(p + q) / math.sqrt(2 + 2 * cos) for p, q in zip(u, v)]
        o = [p + centre * m for p, m in zip(b, mid)]
        s, e = ([p + back * w - x for p, w, x in zip(b, way, o)] for way in (u, v))
        turn = math.pi - 2 * half
        for k in range(STEPS + 1):
            f, g = (math.sin(turn * t) / math.sin(turn) for t in (1 - k / STEPS, k / STEPS))
            path.append([x + f * p + g * q for x, p, q in zip(o, s, e)])
    return [[round(x, 6) for x in p] for p in path + [points[-1]]]


def build(p):
    asset = Asset("tube_frame")
    round_tube = [(TUBE * math.cos(math.tau * k / SIDES), TUBE * math.sin(math.tau * k / SIDES)) for k in range(SIDES)]
    for x in (-1, 1):  # each side: front leg, seat rail, back; and the back leg with its foot
        for points in ([(x * 0.27, -0.28, 0.02), (x * 0.25, -0.24, 0.45), (x * 0.23, 0.18, 0.43), (x * 0.21, 0.27, 0.88),
                        (0, 0.28, 0.90 + x * 0.01)],
                       [(x * 0.24, 0.10, 0.42), (x * 0.26, 0.30, 0.03), (x * 0.08, 0.34, 0.02)]):
            asset.part(sweep(round_tube, bent(points), crease_deg=30), group="frame", material="metal")
    asset.collision(groups=["frame"], shape="hull")
    return asset
"""
LIMIT = 129  # Unity's convex colliders hold 255 triangles, and a hull of 129 corners has at most 254


def _program(workspace, name: str, body: str) -> str:
    entry = f"programs/{name}.gw.py"
    (workspace / entry).write_text("import numpy as np\nfrom greenware import Asset, box, capsule, mesh, sphere\n\n\n"
                                   "def build(p):\n" + body, encoding="utf-8")
    return entry


def _frame(workspace) -> str:
    (workspace / FRAME).write_text(FRAME_PROGRAM, encoding="utf-8")
    return FRAME


def _true_hull(points) -> np.ndarray:
    """The triangles of the points' own convex hull."""
    import manifold3d  # noqa: PLC0415 (only for this check)
    hull = manifold3d.Manifold.hull_points(np.unique(np.round(points, 6), axis=0)).to_mesh64()
    return np.asarray(hull.vert_properties)[:, :3][np.asarray(hull.tri_verts)]


def _standing_out_mm(points, shape) -> float:
    """The furthest any of the shape's corners is from the triangles of the points' own hull. A convex shape stands
    out furthest at a corner, so this is its growth, and no code of the reduction's own measures it."""
    from greenware.measure.surface import point_faces  # noqa: PLC0415
    faces = _true_hull(points)
    return max(float(np.sqrt(point_faces(np.asarray(c), faces).min())) for c in shape["points"]) * 1000


def _strictly_inside(points, shape) -> bool:
    return _inside_hull(points, shape, tol=0.0)


def test_a_tube_frames_hull_is_reduced_and_still_holds_every_vertex(workspace):
    (shape,) = _side(workspace, _frame(workspace))["gameplay"]["collision"]
    assert set(shape) == {"group", "shape", "points", "reduced"} and shape["shape"] == "hull"
    assert len(shape["points"]) <= LIMIT and shape["reduced"]["corners"] > 900, (len(shape["points"]), shape["reduced"])
    points = _group_points(workspace, FRAME, "frame")
    assert _strictly_inside(points, shape)
    # Stored to the micrometre, in order, each once.
    assert shape["points"] == sorted([round(x, 6) for x in p] for p in shape["points"])
    assert len({tuple(p) for p in shape["points"]}) == len(shape["points"])
    measured = _standing_out_mm(points, shape)
    assert 0 < measured <= 2, measured  # 1.6 mm on a chair 0.9 m high
    assert abs(shape["reduced"]["growth_mm"] - measured) <= 0.002, (shape["reduced"], measured)


def test_the_growth_is_told_on_every_route(workspace):
    entry = _frame(workspace)
    built = every_route("build", program=entry)
    (shape,) = json.loads((workspace / built["bundle"] / "tube_frame.gw.json").read_bytes())["gameplay"]["collision"]
    reduced = shape["reduced"]
    said = [f"collision: frame's hull is reduced from {reduced['corners']} corners to {len(shape['points'])}, and "
            f"stands out at most {reduced['growth_mm']:g} mm from the group's own hull"]
    assert built["warnings"] == said
    assert every_route("measure", bundle=built["bundle"], detail="full")["warnings"] == said


PYRAMID = """    a = Asset('pyramid')
    n = {sides}
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    base = np.stack([0.4 * np.cos(t), 0.3 * np.sin(t), 0 * t], axis=1)
    k = np.arange(n)
    sides = np.stack([k, (k + 1) % n, np.full(n, n)], axis=1)
    under = np.stack([np.full(n - 2, 0), k[2:], k[1:-1]], axis=1)
    a.part(mesh(np.concatenate([base, [[0.02, 0.01, 0.5]]]), np.concatenate([sides, under]), crease_deg=20),
           group='pyramid', material='stone')
    a.collision(groups=['pyramid'], shape='hull')
    return a
"""


@pytest.mark.parametrize("corners", [LIMIT, LIMIT + 1])
def test_only_a_hull_over_the_limit_is_changed(workspace, corners):
    entry = _program(workspace, "pyramid", PYRAMID.format(sides=corners - 1))
    (shape,) = _side(workspace, entry)["gameplay"]["collision"]
    points = _group_points(workspace, entry, "pyramid")
    have = {tuple(round(float(c), 6) + 0.0 for c in v) for v in points}
    if corners == LIMIT:
        assert set(shape) == {"group", "shape", "points"}, sorted(shape)
        assert len(shape["points"]) == LIMIT and {tuple(p) for p in shape["points"]} == have
    else:
        assert shape["reduced"]["corners"] == LIMIT + 1 and len(shape["points"]) <= LIMIT
        assert not {tuple(p) for p in shape["points"]} <= have  # its corners stand outside the group
        assert _strictly_inside(points, shape)
        assert abs(shape["reduced"]["growth_mm"] - _standing_out_mm(points, shape)) <= 0.002, shape["reduced"]


def test_a_hull_within_the_limit_says_nothing_new(workspace):
    built = sdk("build", program=CRATE)
    side = json.loads((workspace / built["bundle"] / "crate.gw.json").read_bytes())
    assert built["warnings"] == []
    assert all("reduced" not in s for s in side["gameplay"]["collision"])


# Two balls nearly in one place: a ball is the shape whose hull grows the most, past what is allowed.
DUMBBELL = """    a = Asset('dumbbell')
    a.part(sphere(0.25), at=(-0.02, 0, 0), group='{left}', material='metal')
    a.part(sphere(0.25), at=(0.02, 0, 0), group='{right}', material='metal')
    a.part(box(0.5, 0.04, 0.04, at=(0, 0, -0.02)), group='{bar}', material='metal')
{collision}    return a
"""
WHOLE = dict.fromkeys(("left", "right", "bar"), "dumbbell")


def test_too_much_growth_is_refused_and_each_thing_the_step_names_works(workspace):
    one = "    a.collision(groups=['dumbbell'], shape='hull')\n"
    entry = _program(workspace, "dumbbell", DUMBBELL.format(**WHOLE, collision=one))
    error = three_ways("build", program=entry)["error"]
    assert error["code"] == "BAD_GEOMETRY", error
    said = re.fullmatch(r"collision: dumbbell has a convex hull of (\d+) corners, more than 129 \(Unity's convex "
                        r"colliders hold at most 255 triangles\), and reduced to 129 it would stand out ([\d.]+) mm, "
                        r"over the ([\d.]+) mm allowed \(20 mm for each metre of its longest side, and never under "
                        r"1 mm\)", error["message"])
    assert said, error
    corners, growth, allowed = int(said[1]), float(said[2]), float(said[3])
    assert corners > LIMIT and growth > allowed
    assert allowed == pytest.approx(0.54 * 20, abs=0.01)  # it is 0.54 m long
    for words in ("fit it with shape='box' or shape='capsule'", "split it into smaller groups and give each its own "
                  "collision(groups=[...], shape=...)", "place a named box or capsule with collider()"):
        assert words in error["next"], error
    apart = {"left": "left", "right": "right", "bar": "bar"}
    followed = {
        "a box": (WHOLE, one.replace("'hull'", "'box'")),
        "a capsule": (WHOLE, one.replace("'hull'", "'capsule'")),
        "smaller groups": (apart, "    a.collision(groups=['left', 'right'], shape='capsule')\n"
                                  "    a.collision(groups=['bar'], shape='hull')\n"),
        "named shapes": (WHOLE, "    a.collider(capsule(0.25, 0.5), at=(-0.02, 0, -0.25), name='left')\n"
                                "    a.collider(box(0.5, 0.5, 0.5), at=(0.02, 0, -0.25), name='right')\n"),
    }
    for step, (groups, lines) in followed.items():
        entry = _program(workspace, "dumbbell", DUMBBELL.format(**groups, collision=lines))
        assert "error" not in sdk("build", program=entry), step


def test_a_small_group_may_always_grow_a_millimetre(workspace):
    """Two hundredths of a 30 mm ball is 0.6 mm, less than an engine's physics can tell."""
    entry = _program(workspace, "ball", "    a = Asset('ball')\n    a.part(sphere(0.015, segments=32), group='ball', material='metal')\n"
                                        "    a.collision(groups=['ball'], shape='hull')\n    return a\n")
    (shape,) = _side(workspace, entry)["gameplay"]["collision"]
    assert 0.6 < shape["reduced"]["growth_mm"] <= 1, shape["reduced"]
    assert _strictly_inside(_group_points(workspace, entry, "ball"), shape)


def _round(sides: int, size, at=(0, 0, 0)) -> np.ndarray:
    """A ball's vertices, stretched to `size`, as a bundle stores them."""
    a, b = np.meshgrid(np.linspace(0, 2 * np.pi, sides, endpoint=False), np.linspace(0, np.pi, sides // 2 + 1))
    ball = np.stack([np.sin(b) * np.cos(a), np.sin(b) * np.sin(a), np.cos(b)], axis=-1).reshape(-1, 3)
    return np.float32(ball / 2 * size + at).astype(np.float64)


def _fitted(points) -> dict:
    """The hull `collision` fits to these points, about the points' own middle, so a check has room for its floats."""
    from greenware.draw import collision  # noqa: PLC0415
    shape = collision._hull("group", points, np.eye(3))
    middle = points.mean(axis=0)
    return {**shape, "points": (np.asarray(shape["points"]) - middle).tolist(), "middle": middle}


def test_the_point_of_a_cone_stays_one_corner():
    """Merging corners leaves several a few micrometres apart where many faces meet, and an engine gets slivers."""
    for sides in (150, 700):  # merged as it is; wrapped in planes first
        turn = np.linspace(0, 2 * np.pi, sides, endpoint=False)
        cone = np.vstack([np.stack([0.4 * np.cos(turn), 0.4 * np.sin(turn), 0 * turn], axis=1), [[0, 0, 0.5]]])
        shape = _fitted(cone)
        corners = np.asarray(shape["points"])
        apart = np.linalg.norm(corners[:, None] - corners[None], axis=2) + 9 * np.eye(len(corners))
        assert shape["reduced"]["corners"] == sides + 1 and apart.min() > 0.8 / 10_000, apart.min()
        assert _strictly_inside(cone - shape["middle"], shape)


def test_a_small_group_far_from_the_origin_is_reduced_like_any_other():
    """Manifold's tolerance grows with the distance from the origin: 1 km out it drops corners this pebble has."""
    pebble = _round(40, (0.05, 0.03, 0.02), at=(700, 700, 40))
    shape = _fitted(pebble)
    assert len(shape["points"]) <= LIMIT < shape["reduced"]["corners"]
    assert _strictly_inside(pebble - shape["middle"], shape)


def test_a_needles_growth_is_measured_exactly():
    k = np.arange(600) + 0.5
    z, turn = 1 - k / 300, np.pi * (1 + 5 ** 0.5) * k
    across = np.sqrt(1 - z * z)
    needle = np.stack([0.002 * across * np.cos(turn), 0.002 * across * np.sin(turn), 10 * z], axis=1)
    shape = _fitted(needle)
    measured = _standing_out_mm(needle - shape["middle"], shape)
    assert abs(shape["reduced"]["growth_mm"] - measured) <= 0.002, (shape["reduced"], measured)


def test_the_growth_refusal_takes_its_numbers_from_the_limits(monkeypatch):
    from greenware.draw import collision  # noqa: PLC0415
    from greenware.errors import GreenwareError  # noqa: PLC0415
    monkeypatch.setitem(collision.LIMITS, "hull_growth", 0.0075)
    monkeypatch.setitem(collision.LIMITS, "hull_growth_m", 0.002)
    with pytest.raises(GreenwareError, match=r"\(7.5 mm for each metre of its longest side, and never under 2 mm\)"):
        _fitted(_round(40, 1))


def _cloud() -> np.ndarray:
    """About a thousand corners from whole numbers alone, so no machine's sine can move one: points on a lopsided
    egg, to the micrometre."""
    seed, out = 20261210, []
    while len(out) < 1400:
        v = []
        for _ in range(3):
            seed = (seed * 1103515245 + 12345) % 2 ** 31
            v.append(seed // 2 ** 11 - 2 ** 19)
        square = v[0] ** 2 + v[1] ** 2 + v[2] ** 2
        if 0 < square < 2 ** 38:
            length = math.isqrt(square * 10 ** 6)
            out.append([c * k * 1000 // length / 1e6 for c, k in zip(v, (400_000, 250_000, 900_000))])
    pts = np.array(out)
    pts[:, 2] += pts[:, 0] * pts[:, 0]
    return np.unique(np.round(pts, 6), axis=0)


def _corner_digest(shape) -> str:
    text = json.dumps([shape["points"], shape["reduced"]], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


# The reduced corners and their growth, the same on Python 3.13 and 3.11 and on Linux. The cloud tests the reduction
# alone; the frame, the geometry before it too. So if the frame's moves and the cloud's does not, look at the drawing.
CLOUD_PINNED = "8ee8af491f755a219139ce45ce7d35cce39d4f4f7d5231beec42801bd075e494"
FRAME_PINNED = "d601e92a70a83bcd3cfc30515d4cfb2b03ff3990b0b56bff453a84f40098c66b"


def test_the_reduced_corners_are_pinned(workspace, monkeypatch):
    from greenware.draw import collision  # noqa: PLC0415
    monkeypatch.setitem(collision.LIMITS, "hull_growth", 0.1)  # an egg grows past the limit; its corners are the point
    pts = _cloud()
    shape = collision._hull("cloud", pts, np.eye(3))
    assert len(shape["points"]) <= LIMIT and shape["reduced"]["corners"] > 900, shape["reduced"]
    assert _strictly_inside(pts, shape)
    assert _corner_digest(shape) == CLOUD_PINNED
    # The order the points come in changes nothing.
    assert collision._hull("cloud", pts[::-1], np.eye(3)) == shape


def test_the_frames_reduced_corners_are_pinned(workspace):
    (shape,) = _side(workspace, _frame(workspace))["gameplay"]["collision"]
    assert _corner_digest(shape) == FRAME_PINNED
