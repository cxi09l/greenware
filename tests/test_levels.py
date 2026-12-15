"""M0-16: far levels from plain rules, one GLB per level, assembled by every importer.

keep draws a group at every level, coarser further out; thin keeps about half its parts each level, widened
by a fixed share (sqrt 2), without calibration; drop(from_level=n) leaves a group out from level n on. Each
level is its own GLB, and the sidecar lists them with their triangles and, but for the last, the detail its
switch is measured by: a level shows until that detail would draw thinner than 1.5 pixels."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from conftest import validate_glbs
from greenware import Asset, box, cylinder, drop, hinge, ribbon, stem
from greenware.bundle.read import read_bundle
from greenware.draw.growing import stations
from greenware.draw.kinds import sides_at, sides_for
from greenware.draw.merge import draw_level
from greenware.levels.rules import WIDEN, details, level_count, present
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways
from test_fingerprint import _move_vertex

POTTED = "programs/potted.gw.py"
FILES = ["potted.glb", "potted.1.glb", "potted.2.glb", "potted.3.glb"]


def record(asset: Asset) -> PartsRecord:
    return PartsRecord.model_validate(asset.to_record(source="0" * 64, params={}))


def parts_in(prims, where: dict) -> set[int]:
    """The part ids a level's primitives hold, read where the sidecar says `part` lives."""
    s, ch = where["set"], "xy".index(where["channel"])
    return {int(i) for p in prims for i in np.unique(np.rint(p.uv_sets[s][:, ch]))}


def test_the_potted_reeds_build_four_levels_three_ways(workspace):
    r = three_ways("build", program=POTTED)
    assert [lv["file"] for lv in r["levels"]] == FILES and r["parts"] == 31
    triangles = [lv["triangles"] for lv in r["levels"]]
    assert triangles == sorted(triangles, reverse=True) and len(set(triangles)) == 4  # a swapped slot shows
    b = read_bundle(workspace / r["bundle"])
    side = b.sidecar
    assert [lv["triangles"] for lv in side["levels"]] == triangles and side["switch"] == {"detail_px": 1.5}
    detail = [lv.get("detail_m") for lv in side["levels"]]
    assert detail[-1] is None and all(a < b for a, b in zip(detail[:-1], detail[1:-1]))
    # The leaves are 35 mm wide: they set level 0's detail, then each level's survivors are sqrt 2 wider.
    assert detail[:3] == [0.035, round(0.035 * math.sqrt(2), 6), 0.07]
    # Which parts each level draws: the pot (0), the stalks, then every 2^k-th leaf; the pebbles only at level 0.
    rec = json.loads((workspace / r["bundle"] / "potted.parts.json").read_text(encoding="utf-8"))
    group = {p["id"]: p["group"] for p in rec["parts"]}
    for k, (_, prims) in enumerate(b.levels):
        shown = parts_in(prims, side["values"]["part"])
        counts = {g: sum(group[i] == g for i in shown) for g in ("pot", "stalk", "leaf", "pebble")}
        assert counts == {"pot": 1, "stalk": 3, "leaf": 24 // 2 ** k, "pebble": 3 if k == 0 else 0}, k
    assert rec["levels"] == {"count": 4, "rules": {"leaf": "thin", "pebble": {"drop": 1}}}
    # The attachment point is in level 0's GLB only.
    assert [n["name"] for n in b.levels[0][0]["nodes"]] == ["potted", "socket_rim"]
    assert all(len(doc["nodes"]) == 1 for doc, _ in b.levels[1:])


def test_every_level_validates_and_checks(workspace):
    built = sdk("build", program=POTTED)
    reports = validate_glbs([workspace / built["bundle"] / f for f in FILES])
    assert all(r["errors"] == 0 and r["warnings"] == 0 for r in reports), reports
    r = three_ways("check", bundle=built["bundle"])
    assert r["ok"] and r["moved"] == [] and r["recorded"] == r["files"] == r["rebuilt"] == built["fingerprint"]


def test_check_names_a_vertex_moved_in_a_far_level(workspace):
    built = sdk("build", program=POTTED)
    _move_vertex(workspace / built["bundle"] / "potted.2.glb", vertex=3, dx=0.001)
    r = three_ways("check", bundle=built["bundle"])
    assert not r["ok"] and r["recorded"] == r["rebuilt"] != r["files"]
    (m,) = r["moved"]
    assert (m["level"], m["value"], m["moved"], m["first"]) == (2, "position", 1, 3)


def test_rebuilding_with_fewer_levels_leaves_none_behind(workspace):
    sdk("build", program=POTTED)
    program = workspace / POTTED
    program.write_text(program.read_text(encoding="utf-8").replace("asset.levels(leaf=", "asset.levels(count=2, leaf="),
                       encoding="utf-8")
    built = sdk("build", program=POTTED)
    folder = workspace / built["bundle"]
    assert sorted(p.name for p in folder.glob("*.glb")) == ["potted.1.glb", "potted.glb"]
    assert [lv["file"] for lv in read_bundle(folder).sidecar["levels"]] == ["potted.glb", "potted.1.glb"]
    assert sdk("check", bundle=built["bundle"])["ok"]


# The rules, level by level.

def _reeds(leaves: int = 8, pebble: float = 0.012, **rules) -> Asset:
    """A pot, a stalk, `leaves` leaves and a pebble, a cube `pebble` metres a side."""
    a = Asset("reeds")
    pot = a.part(cylinder(0.09, 0.16), group="pot", material="stone")
    s = a.part(stem(0.5, (0.006, 0.002), bend=25), group="stalk", material="bark", on=pot, at=(0, 0, 0.16))
    a.parts(ribbon(0.09, 0.035), group="leaf", material="leaf", on=s, along=[0.2 + 0.1 * j for j in range(leaves)])
    a.part(box(pebble, pebble, pebble, at=(0.03, 0, 0.166)), group="pebble", material="stone", on=pot)
    a.levels(**(rules or {"leaf": "thin", "pebble": drop(from_level=1)}))
    return a


def test_thin_keeps_about_half_each_level_spread_along_the_group_and_widens_it():
    rec = record(_reeds())
    leaves = [p.id for p in rec.parts if p.group == "leaf"]
    # Each level keeps every other leaf of the level before, from the first at odd levels and the second at
    # even ones: of eight, 0 2 4 6, then 2 6, then 2, so the survivors stay spread along the stalk.
    want = [leaves, leaves[0::2], leaves[2::4], leaves[2:3]]
    for k in range(4):
        shown = present(rec, k)
        assert [i for i in leaves if shown[i]] == want[k], k
        level = draw_level(rec, k)
        assert {round(level.sizes[i][0], 9) for i in leaves if shown[i]} == {round(0.035 * WIDEN ** k, 9)}


def test_keep_draws_coarser_further_out_and_nests():
    params = {"length": 0.5, "radius": 0.006, "bend": 95}
    n0 = len(stations("stem", params)) - 1
    before = stations("stem", params)
    for k in range(1, 5):
        now = stations("stem", params, k)
        assert len(now) - 1 == max(1, round(n0 * 0.66 ** k)) and set(now) <= set(before) and now[0] == 0 and now[-1] == 1
        before = now
    leaf = {"length": 0.1, "width": 0.04}
    widest = stations("ribbon", leaf)[2]  # the default profile is widest two fifths along
    assert all(widest in stations("ribbon", leaf, k) and len(stations("ribbon", leaf, k)) >= 3 for k in range(6))
    assert [sides_at(sides_for(0.09), k) for k in range(4)] == [32, 20, 12, 8]
    rec = record(_reeds())
    pot = [draw_level(rec, k).sizes for k in range(3)]
    assert pot[0][0][0] == pot[2][0][0]  # a kept part keeps its size; only its sides grow fewer


def test_drop_leaves_a_group_out_and_its_riders_with_it():
    a = Asset("twigs")
    s = a.part(stem(0.5, 0.01), group="culm", material="bark")
    twig = a.part(stem(0.1, 0.003), group="twig", material="bark", on=s, along=0.5)
    a.part(ribbon(0.05, 0.02), group="leaf", material="leaf", on=twig, along=0.5)
    a.levels(count=3, twig=drop(from_level=1))
    rec = record(a)
    assert [present(rec, k) for k in range(3)] == [[True] * 3, [True, False, False], [True, False, False]]
    assert level_count(rec) == 2
    b = Asset("twigs")
    s = b.part(stem(0.5, 0.01), group="culm", material="bark")
    twig = b.part(stem(0.1, 0.003), group="twig", material="bark", on=s, along=0.5)
    b.part(ribbon(0.05, 0.02), group="leaf", material="leaf", on=twig, along=0.5)
    b.levels(count=3, twig=drop(from_level=2))
    with pytest.raises(ValueError, match="never reached"):
        record(b)


def _details(asset: Asset) -> list[float]:
    rec = record(asset)
    return details(rec, [draw_level(rec, k).sizes for k in range(level_count(rec))])


def test_a_thick_dropped_part_sets_the_detail_and_the_details_stay_in_order():
    # A 12 mm pebble is narrower than the 35 mm leaves: the leaves set every detail.
    assert _details(_reeds(pebble=0.012)) == [0.035, round(0.035 * WIDEN, 6), 0.07]
    # A 60 mm pebble, dropped at level 1, sets level 0's. Level 1's leaves, 49.5 mm, would then switch before
    # level 0 did, so its detail is raised to keep the order; level 2's leaves, 70 mm, are past it again.
    assert _details(_reeds(pebble=0.06)) == [0.06, round(0.06 / 0.98, 6), 0.07]


def test_levels_stop_once_nothing_more_thins():
    rec = record(_reeds(leaves=2, **{"leaf": "thin"}))
    assert level_count(rec) == 2  # one leaf left at level 1: level 2 would be the same parts
    a = Asset("still")
    a.part(box(0.1, 0.1, 0.1), group="block", material="stone")
    a.levels(block="keep")
    built = record(a)
    assert level_count(built) == 1


def test_an_asset_without_levels_has_no_far_level(workspace):
    built = sdk("build", program="programs/plant.gw.py")
    side = read_bundle(workspace / built["bundle"]).sidecar
    assert side["levels"] == [{"file": "plant.glb", "triangles": built["levels"][0]["triangles"]}]
    rec = json.loads((workspace / built["bundle"] / "plant.parts.json").read_text(encoding="utf-8"))
    assert "levels" not in rec


REFUSED = {
    "thin on made parts": ("a.levels(pot='thin')", "BAD_RECORD", "thin is for growing parts"),
    "a group the asset lacks": ("a.levels(fern='thin')", "BAD_RECORD", "no group fern"),
    "drop past the last level": ("a.levels(count=2, pebble=drop(from_level=2))", "PROGRAM_FAILED", "past the last"),
    "simplify, which is not built yet": ("a.levels(pot='simplify')", "PROGRAM_FAILED", "'simplify' is not built yet"),
    "a rule that is none": ("a.levels(pot='shrink')", "PROGRAM_FAILED", "'keep', 'thin' or drop"),
    "levels twice": ("a.levels(leaf='thin'); a.levels(leaf='thin')", "PROGRAM_FAILED", "already given"),
    "too many levels": ("a.levels(count=7, leaf='thin')", "PROGRAM_FAILED", "from 2 to 6"),
    "drop from level 0": ("a.levels(pebble=drop(from_level=0))", "PROGRAM_FAILED", "1 or more"),
}


HINGED_LID_WITH_LEVELS = ("a.part(box(0.02, 0.02, 0.02), group='lid', material='stone', on=pot, "
                          "moves=hinge('x', (0, 90))); a.levels(leaf='thin')")


def level_case_program(line):
    return (
        "from greenware import Asset, box, cylinder, drop, hinge, ribbon, stem\n\n\n"
        "def build(p):\n"
        "    a = Asset('refused')\n"
        "    pot = a.part(cylinder(0.09, 0.16), group='pot', material='stone')\n"
        "    s = a.part(stem(0.5, 0.006), group='stalk', material='bark', on=pot, at=(0, 0, 0.16))\n"
        "    a.part(ribbon(0.09, 0.035), group='leaf', material='leaf', on=s, along=0.5)\n"
        "    a.part(box(0.03, 0.03, 0.012), group='pebble', material='stone', on=pot)\n"
        f"    {line}\n"
        "    return a\n")


@pytest.mark.parametrize("case", REFUSED)
def test_bad_level_rules_are_refused_three_ways(workspace, case):
    line, code, words = REFUSED[case]
    (workspace / "programs/refused.gw.py").write_text(level_case_program(line), encoding="utf-8")
    r = three_ways("build", program="programs/refused.gw.py")
    assert r["error"]["code"] == code and words in r["error"]["message"], r["error"]


def test_far_level_rules_coexist_with_a_moving_lid_three_ways(workspace):
    (workspace / "programs/refused.gw.py").write_text(level_case_program(HINGED_LID_WITH_LEVELS), encoding="utf-8")
    result = three_ways("build", program="programs/refused.gw.py")
    assert "error" not in result, result
    bundle = workspace / result["bundle"]
    record = json.loads((bundle / "refused.parts.json").read_bytes())
    side = json.loads((bundle / "refused.gw.json").read_bytes())
    assert record["levels"]["rules"] == {"leaf": "thin"}
    assert [(j["node"], j["limits"]) for j in side["joints"]] == [("lid", [0, 90])]
    # The original fixture has a single leaf. Additional identical levels are intentionally elided.
    assert len(result["levels"]) == 1


def test_the_sdk_refuses_bad_rules_at_once():
    a = Asset("a")
    with pytest.raises(ValueError, match="'card' is not built yet"):
        a.levels(x="card")
    with pytest.raises(ValueError, match="1 or more"):
        drop(from_level=0)
    with pytest.raises(ValueError, match="2 to 6"):
        a.levels(count=1)
    assert hinge  # imported for the refused programs


# Every engine.

@pytest.mark.engine
def test_every_engine_assembles_every_level_and_switches_by_the_rule(workspace):
    """The potted reeds through every engine: every level in one native level group (an Unreal
    static mesh's levels, a Unity LODGroup, Godot visibility ranges, Blender's levels with their distances,
    a three.js LOD), each level's triangles, the last level's corners and values, and one hand-over distance
    per level, the same in every engine, where the level's detail draws 1.5 pixels at 1080 lines and 60
    degrees."""
    from engines.common import keep

    built = sdk("build", program=POTTED)
    result = sdk("matrix", bundle=built["bundle"], engines=["unreal", "unity", "godot", "blender", "three"])
    assert sorted(e["engine"] for e in result["engines"]) == ["blender", "godot", "three", "unity", "unreal"]
    want = [round(d * 540 / math.tan(math.radians(30)) / 1.5, 4) for d in (0.035, round(0.035 * math.sqrt(2), 6), 0.07)]
    for e in result["engines"]:
        assert e["ok"], (e["engine"], e["mismatches"], e["error"])
        c = e["checks"]
        assert c["unmatched"] == 0 and c["facing"] == 1.0 and c["far"]["unmatched"] == 0 and c["far"]["level"] == 3, e
        assert c["switch"]["expected_m"] == want and c["switch"]["worst_relative"] < 1e-4, (e["engine"], c["switch"])
        assert c["sockets"]["sockets"] == 1, (e["engine"], c["sockets"])
    three = next(e for e in result["engines"] if e["engine"] == "three")
    assert three["checks"]["switch"]["measured"] == 6  # either side of each of the three hand-overs
    from helpers.controls import CONTROLS, assert_controls

    b = read_bundle(workspace / built["bundle"])
    for e in result["engines"]:
        receipt = json.loads(Path(e["receipt"]).read_text(encoding="utf-8"))
        assert assert_controls(e["engine"], receipt, b) == len(CONTROLS) * 4
        assert sorted(e["checks"]["levels"]) == ["1", "2", "3"], e["checks"].keys()
    pictures = _level_pictures(workspace / built["bundle"], workspace / "out" / "levels")
    assert [tri for _, tri in pictures] == [lv["triangles"] for lv in built["levels"]]
    keep("M0-16", {"potted.matrix.json": result, "potted.matrix.png": Path(result["sheet"]), "potted.build.json": built,
                   **{f"potted.level-{k}.png": pic for k, (pic, _) in enumerate(pictures)}})


def _level_pictures(bundle: Path, out: Path) -> list[tuple[Path, int]]:
    """Each level's GLB alone in three.js's plain GLTFLoader, as a plain viewer opens it: (picture, triangles)."""
    from playwright.sync_api import sync_playwright

    from greenware.matrix.engines import engine_path
    from greenware.matrix.three import REPO, _load, _png, serve

    out.mkdir(parents=True, exist_ok=True)
    files = [lv["file"] for lv in read_bundle(bundle).sidecar["levels"]]
    server, port = serve({"/repo/importers/": REPO / "importers", "/repo/node_modules/": REPO / "node_modules",
                          "/bundle/": bundle})
    base = f"http://127.0.0.1:{port}/repo/importers/greenware-three/receipt.html?bundle=/bundle/"
    shots = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=str(engine_path("three")),
                                         args=["--use-angle=default", "--enable-gpu"])
            page = browser.new_page(viewport={"width": 512, "height": 512})
            for k, name in enumerate(files):
                r = _load(page, f"{base}&plain={name}")
                (out / f"level-{k}.png").write_bytes(_png(r["picture"]))
                shots.append((out / f"level-{k}.png", int(r["receipt"]["triangles"])))
            browser.close()
    finally:
        server.shutdown()
    return shots


# The compare: each engine's switch receipt made from the rule, then spoiled.

def _switch(unit: str, bundle) -> dict:
    from greenware.matrix.compare import VIEW, switch_distances

    want = switch_distances(bundle.sidecar)
    half = math.tan(math.radians(30))
    lo, hi = bundle.bounds(0)
    if unit == "distance_m":
        return {"view": dict(VIEW), "unit": unit, "values": want,
                "measured": [{"distance_m": d * f, "level": k + (f > 1)} for k, d in enumerate(want) for f in (0.999, 1.001)]}
    if unit == "relative_height":
        size = float((hi - lo).max())
        return {"view": dict(VIEW), "unit": unit, "values": [size / (2 * d * half) for d in want], "size_m": size}
    from greenware.matrix.corners import bundle_corners

    r = float(np.linalg.norm(bundle_corners(bundle, 0).position - (lo + hi) / 2, axis=1).max())
    return {"view": dict(VIEW), "unit": unit, "values": [r / (d * half) for d in want], "sphere_radius_cm": r * 100}


SWITCH_SPOILS = {
    "exact": (lambda s: s, None),
    "one hand-over 1 % late": (lambda s: {**s, "values": [s["values"][0], s["values"][1] * 1.01, s["values"][2]]},
                               "level 1 hands over to 2"),
    "a level short": (lambda s: {**s, "values": s["values"][:2]}, "2 hand-overs, expected 3"),
    "another view": (lambda s: {**s, "view": {"lines": 720, "fov_deg": 60.0}}, "the view is"),
    "no switch at all": (lambda s: None, "switch: missing"),
    "an unknown unit": (lambda s: {**s, "unit": "feet"}, "unit 'feet'"),
}


@pytest.mark.parametrize("unit", ["distance_m", "relative_height", "screen_size"])
@pytest.mark.parametrize("spoil", SWITCH_SPOILS)
def test_the_matrix_finds_a_switch_that_slipped(workspace, unit, spoil):
    from greenware.matrix.compare import compare_switch

    bundle = read_bundle(workspace / sdk("build", program=POTTED)["bundle"])
    change, words = SWITCH_SPOILS[spoil]
    if spoil == "one hand-over 1 % late" and unit != "distance_m":
        # A screen size or a height shrinks as the distance grows.
        change = lambda s: {**s, "values": [s["values"][0], s["values"][1] / 1.01, s["values"][2]]}  # noqa: E731
    sw = change(_switch(unit, bundle))
    out, checks = compare_switch("three", {} if sw is None else {"switch": sw}, bundle)
    if words is None:
        assert out == [] and checks["worst_relative"] < 1e-12, out
    else:
        assert any(words in m for m in out), out


def test_the_matrix_checks_what_the_switch_is_measured_from(workspace):
    from greenware.matrix.compare import compare_switch

    bundle = read_bundle(workspace / sdk("build", program=POTTED)["bundle"])
    unity = _switch("relative_height", bundle)
    out, _ = compare_switch("unity", {"switch": {**unity, "size_m": unity["size_m"] * 1.01}}, bundle)
    assert any("the level group's size" in m for m in out), out
    unreal = _switch("screen_size", bundle)
    out, _ = compare_switch("unreal", {"switch": {**unreal, "sphere_radius_cm": unreal["sphere_radius_cm"] + 0.5}}, bundle)
    assert any("the bounds sphere's radius" in m for m in out), out
    three = _switch("distance_m", bundle)
    wrong = [dict(m, level=0) for m in three["measured"]]
    out, _ = compare_switch("three", {"switch": {**three, "measured": wrong}}, bundle)
    assert sum("the engine shows level 0" in m for m in out) == 5, out  # all but the first stands short of 1


def _distance_to_triangles(point: np.ndarray, tri: np.ndarray) -> float:
    """The least distance from `point` to any of the triangles `tri` (n, 3, 3): to a face, an edge or a corner."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    n = np.cross(b - a, c - a)
    area = np.linalg.norm(n, axis=1)
    unit = n / np.maximum(area, 1e-30)[:, None]
    h = np.einsum("ij,ij->i", point - a, unit)
    q = point - h[:, None] * unit
    inside = (area > 1e-18)
    for s, e in ((a, b), (b, c), (c, a)):
        inside &= np.einsum("ij,ij->i", np.cross(e - s, q - s), unit) >= 0
    best = np.where(inside, np.abs(h), np.inf)
    for s, e in ((a, b), (b, c), (c, a)):
        d = e - s
        t = np.clip(np.einsum("ij,ij->i", point - s, d) / np.maximum(np.einsum("ij,ij->i", d, d), 1e-30), 0, 1)
        best = np.minimum(best, np.linalg.norm(point - (s + t[:, None] * d), axis=1))
    return float(best.min())


def test_far_level_leaves_start_on_their_far_stalk(workspace):
    """Curved stem: a 1.2 m stem bent 150 degrees, eight pointed leaves.
    Level 3 once placed its surviving leaf where level 0's stem runs, 27.7 mm off the coarser stem it draws.
    Each level now places its leaves on the stem as that level draws it: every foot within 0.01 mm of its
    triangles, measured in the GLBs as written."""
    (workspace / "programs" / "curved.gw.py").write_text(
        "from greenware import Asset, ribbon, stem\n\n\n"
        "def build(p):\n"
        "    a = Asset('curved')\n"
        "    s = a.part(stem(1.2, 0.007, sides=8, bend=150), group='culm', material='bark')\n"
        "    for i in range(8):\n"
        "        a.part(ribbon(0.08, 0.02, profile=[0, 1, 0]), group='leaf', material='leaf', on=s,\n"
        "               along=0.43 + i * 0.02, turn=(35, 0, 10))\n"
        "    a.levels(count=4, leaf='thin')\n"
        "    return a\n", encoding="utf-8")
    built = sdk("build", program="programs/curved.gw.py")
    bundle = read_bundle(workspace / built["bundle"])
    assert len(bundle.levels) == 4
    worst = []
    for _, prims in bundle.levels:
        stalk = next(p for p in prims if p.material == "bark")
        leaf = next(p for p in prims if p.material == "leaf")
        tri = stalk.positions.astype(np.float64)[stalk.indices.astype(np.int64)]
        feet = leaf.positions[leaf.uv0[:, 1] == 0].astype(np.float64)
        assert len(feet), "each level keeps a leaf"
        worst.append(max(_distance_to_triangles(f, tri) for f in feet))
    assert max(worst) < 1e-5, [round(w * 1000, 4) for w in worst]  # metres; reported in mm
