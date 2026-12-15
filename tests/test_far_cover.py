"""M1-13: fold groups, and calibrate far-level cover by measuring.

fold(into) makes a group go where the parts of another it is tied to go: a stalk is left out with its leaf, and the
widening of the leaves that remain covers what the stalks covered. A program with a cover target has its thinned
groups calibrated by the build: survivors chosen and widened until every 10 cm band of the 1.2 m strip is within the
target of level 0, searched on the grid and confirmed by today's measure; the levels stop at the first that cannot
hold, and the build says why. A program without one builds as before, byte for byte.

Each kept level is checked here independently: the stored GLBs are read back and measured with today's measure,
and every band is judged by this file's own arithmetic. Set GREENWARE_TABLES to a folder to have the per-band tables
written there as text.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, fold, ribbon, stem
from greenware.bundle.frame import from_gltf
from greenware.bundle.read import read_bundle
from greenware.levels.rules import fold_ties, level_count, present
from greenware.measure import projection
from greenware.measure.report import _cover_comparison
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

MALLOTUS = "programs/calibrated/mallotus.gw.py"
STALKED = "programs/stalked.gw.py"
POTTED = "programs/potted.gw.py"
FLOOR = 0.05  # a band is judged against level 0's cover, or 5% of the strip where level 0 covers less

# The potted reeds have no cover target, so they build as on main before M1-13 (b8afe9c4, measured 12 December 2026).
POTTED_FINGERPRINT = "99f821837c62960100e7af5818ea095ecc0bc674c09a228256223a9316e2c4c3"
POTTED_OUTPUT = "9976a6fb403cffd65218309a84202d7186ff47ceb491700e5327c0e9bb0fdac1"


def record(asset: Asset) -> PartsRecord:
    return PartsRecord.model_validate(asset.to_record(source="0" * 64, params={}))


def stalked_by_hand(rules: dict) -> Asset:
    """One culm, eight stalks on it, a leaf on each stalk and a vein on each leaf."""
    a = Asset("hand")
    culm = a.part(stem(1.0, 0.02), group="culm", material="bark")
    for i in range(8):
        stalk = a.part(stem(0.1, 0.003), group="stalk", material="bark", on=culm, along=0.2 + 0.1 * i,
                       turn=(60, 0, 90 * i))
        leaf = a.part(ribbon(0.1, 0.05), group="leaf", material="leaf", on=stalk, along=1.0)
        a.part(stem(0.04, 0.001), group="vein", material="leaf", on=leaf, along=0.5)
    a.levels(4, **rules)
    return a


def test_fold_takes_each_stalk_where_its_leaf_goes():
    rec = record(stalked_by_hand(dict(leaf="thin", stalk=fold("leaf"), vein=fold("leaf"))))
    groups = [p.group for p in rec.parts]
    ties = fold_ties(rec)
    for p in rec.parts:
        if p.group == "stalk":  # tied to the leaf that grows on it
            assert ties[p.id] == [p.id + 1] and groups[p.id + 1] == "leaf"
        if p.group == "vein":  # tied to the leaf it grows on
            assert ties[p.id] == [p.id - 1]
    assert level_count(rec) == 4
    for k in range(4):
        shown = present(rec, k)
        leaves = [p.id for p in rec.parts if p.group == "leaf"]
        assert sum(shown[i] for i in leaves) == (8, 4, 2, 1)[k]
        for leaf in leaves:  # the stalk and the vein are drawn exactly when their leaf is
            assert shown[leaf - 1] == shown[leaf] == shown[leaf + 1], (k, leaf)
    # Without the fold, the stalks are kept and drawn at every level, bare where their leaf was thinned away.
    kept = record(stalked_by_hand(dict(leaf="thin")))
    assert all(present(kept, 3)[p.id] for p in kept.parts if p.group == "stalk")


def test_a_part_tied_to_nothing_is_kept_and_a_fold_chain_settles_in_order():
    a = Asset("chain")
    culm = a.part(stem(1.0, 0.02), group="culm", material="bark")
    a.part(stem(0.1, 0.003), group="spur", material="bark", on=culm, along=0.9)  # no leaf on it or under it
    for i in range(4):
        twig = a.part(stem(0.1, 0.003), group="twig", material="bark", on=culm, along=0.2 + 0.1 * i)
        stalk = a.part(stem(0.05, 0.002), group="stalk", material="bark", on=twig, along=1.0)
        a.part(ribbon(0.1, 0.05), group="leaf", material="leaf", on=stalk, along=1.0)
    a.levels(3, leaf="thin", stalk=fold("leaf"), twig=fold("stalk"), spur=fold("leaf"))
    rec = record(a)
    for k in range(3):
        shown = present(rec, k)
        assert shown[1], "the spur carries no leaf and grows on none, so it is kept"
        for p in rec.parts:
            if p.group == "twig":
                assert shown[p.id] == shown[p.id + 1] == shown[p.id + 2], (k, p.id)


@pytest.mark.parametrize("rules, words", [
    (dict(leaf="thin", stalk=fold("twig")), "stalk folds into twig, a group the asset does not have; fold it into one of"),
    (dict(leaf="thin", stalk=fold("stalk")), "stalk folds into itself"),
    (dict(leaf=fold("stalk"), stalk=fold("leaf")), "the folds go round in a loop (leaf into stalk into leaf)"),
])
def test_a_fold_that_cannot_be_followed_is_refused_with_the_next_step(rules, words):
    with pytest.raises(ValueError) as found:
        record(stalked_by_hand(rules))
    assert words in str(found.value)


def test_fold_is_refused_by_the_build_with_a_next_step(workspace):
    path = workspace / "programs" / "folded.gw.py"
    path.write_text(
        "from greenware import Asset, fold, ribbon, stem\n\n"
        "def build(p):\n"
        "    a = Asset('folded')\n"
        "    c = a.part(stem(1, 0.02), group='culm', material='bark')\n"
        "    s = a.part(stem(0.1, 0.003), group='stalk', material='bark', on=c, along=0.5)\n"
        "    a.part(ribbon(0.1, 0.05), group='leaf', material='leaf', on=s, along=1.0)\n"
        "    a.levels(3, leaf='thin', stalk=fold('twig'))\n"
        "    return a\n", encoding="utf-8")
    answer = three_ways("build", program="programs/folded.gw.py")
    assert answer["error"]["code"] == "BAD_RECORD"
    assert "stalk folds into twig" in answer["error"]["message"] and answer["error"]["next"]
    with pytest.raises(ValueError, match="fold needs the group"):
        Asset("x").levels(3, stalk="fold")


def test_without_a_cover_target_the_potted_reeds_build_byte_for_byte_as_before(workspace):
    built = sdk("build", program=POTTED)
    assert built["fingerprint"] == POTTED_FINGERPRINT and built["output_id"] == POTTED_OUTPUT
    assert "calibrating" not in built["timing_s"]
    rec = json.loads((workspace / built["bundle"] / "potted.parts.json").read_bytes())
    assert "calibrated" not in rec["levels"]


def test_an_empty_or_nearly_empty_band_stays_defined():
    base = {"fractions": [0.0, 0.01, 0.40, 0.0]}
    same = _cover_comparison(base, base)
    assert same["relative_difference"] == 0.0 and same["band"] == 0
    # A leaf's tip in a band empty at level 0: 0.4% of the strip is 8% of the 5% floor.
    tip = _cover_comparison(base, {"fractions": [0.0, 0.01, 0.40, 0.004]})
    assert tip["band"] == 3 and abs(tip["relative_difference"] - 0.08) < 1e-12
    # A nearly empty band losing all its 1% is judged against the floor: 20%.
    lost = _cover_comparison(base, {"fractions": [0.0, 0.0, 0.40, 0.0]})
    assert lost["band"] == 1 and abs(lost["relative_difference"] - 0.2) < 1e-12
    # Above the floor nothing changes: 10% of 0.40.
    less = _cover_comparison(base, {"fractions": [0.0, 0.01, 0.36, 0.0]})
    assert less["band"] == 2 and abs(less["relative_difference"] - 0.1) < 1e-12


# Independent checks, from the stored GLBs.

def stored_strips(folder) -> tuple[list[np.ndarray], float]:
    """Each stored level's strip cover by 10 cm band, measured from its GLB with today's measure, and the bottom."""
    bundle = read_bundle(folder)
    faces = [np.concatenate([from_gltf(pos)[prim.indices] for prim, pos, _ in bundle.at_rest(k)])
             for k in range(len(bundle.levels))]
    measured = projection.views(faces, strip_only=True)
    return [np.array(cover["fractions"]) for _, cover in measured], measured[0][1]["bottom_m"]


def own_strips(folder) -> list[np.ndarray]:
    """Each stored level's strip cover by 10 cm band, by this file's own arithmetic and not the project's measure:
    for each of the eight side views, the shapely union of the level's triangles projected to (across, up) about the
    centre of all levels' bounds, clipped to the 1.2 m strip in each 10 cm band, as a share of 1.2 m x 0.1 m,
    averaged over the views. The bands start at the lowest point of any level."""
    import math

    import shapely

    bundle = read_bundle(folder)
    faces = [np.unique(np.concatenate([from_gltf(pos)[prim.indices] for prim, pos, _ in bundle.at_rest(k)])
                       .reshape(-1, 9), axis=0).reshape(-1, 3, 3) for k in range(len(bundle.levels))]
    points = np.concatenate([f.reshape(-1, 3) for f in faces])
    low, high = points.min(axis=0), points.max(axis=0)
    centre, count = (low + high) / 2, math.ceil(round((high[2] - low[2]) / 0.1, 6))
    boxes = shapely.box(-0.6, low[2] + 0.1 * np.arange(count), 0.6, low[2] + 0.1 * np.arange(1, count + 1))
    out = []
    for f in faces:
        rows = np.zeros(count)
        for yaw in range(0, 360, 45):
            c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
            seen = np.stack(((f[:, :, 0] - centre[0]) * c + (f[:, :, 1] - centre[1]) * s, f[:, :, 2]), axis=-1)
            a, b = seen[:, 1] - seen[:, 0], seen[:, 2] - seen[:, 0]
            flat = shapely.union_all(shapely.polygons(seen[(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) != 0]))
            rows += shapely.area(shapely.intersection(flat, boxes)) / 0.12
        out.append(rows / 8)
    return out


def limit_at(limit, level):
    """A level's own cover target: one share for every far level, or a share by level (None: not judged)."""
    return limit.get(level) if isinstance(limit, dict) else limit


def table(name: str, strips: list[np.ndarray], bottom: float, limit) -> tuple[str, list[float]]:
    """The per-band table: level 0's cover and each far level's, with its change as this file judges it."""
    shown = ", ".join(f"level {k} {limit_at(limit, k):.0%}" if limit_at(limit, k) is not None else f"level {k} none"
                      for k in range(1, max(2, len(strips))))
    head = f"{name}: strip cover by 10 cm band, today's measure from the stored GLBs; targets {shown}\n"
    head += "band  height_m     level0" + "".join(f"   level{k}  change{k}" for k in range(1, len(strips))) + "\n"
    rows, worst = [], [0.0] * len(strips)
    for b, ref in enumerate(strips[0]):
        row = f"{b:4d}  {bottom + 0.1 * b:5.2f}-{bottom + 0.1 * (b + 1):5.2f}  {ref:7.4f}"
        for k in range(1, len(strips)):
            value = strips[k][b]
            change = abs(value - ref) / max(ref, FLOOR)
            worst[k] = max(worst[k], change)
            row += f"   {value:7.4f}  {change:7.2%}"
        rows.append(row)
    foot = "worst " + "  ".join(f"level {k}: {worst[k]:.2%}" for k in range(1, len(strips))) + "\n"
    return head + "\n".join(rows) + "\n" + foot, worst[1:]


def keep_table(name: str, text: str) -> None:
    folder = os.environ.get("GREENWARE_TABLES")
    if folder:
        Path(folder).mkdir(parents=True, exist_ok=True)
        (Path(folder) / f"{name}.txt").write_text(text, encoding="utf-8")


STOPPED = re.compile(r"far level (\d+) was left out: .* height band (\d+) \(.*\) covers ([\d.]+)% of the 1\.2 m strip "
                     r"against ([\d.]+)% at level 0, a ([\d.]+)% change")


def check_plant(workspace, program, params, name, limit):
    built = sdk("build", program=program, params=params)
    assert "error" not in built, built.get("error")
    folder = workspace / built["bundle"]
    measured = three_ways("measure", bundle=built["bundle"])  # the summary the build gave, on every route
    assert measured["targets"] == built["measures"]["targets"]
    strips, bottom = stored_strips(folder)
    text, worst = table(name, strips, bottom, limit)
    rec = json.loads(next(folder.glob("*.parts.json")).read_bytes())
    settled = rec["levels"]["calibrated"]
    text += f"kept levels 0 to {len(strips) - 1}; stopped: {settled.get('stopped')}\n"
    text += f"build timing_s: {built['timing_s']}\n"
    keep_table(name, text)
    assert len(strips) == 1 + len(settled["widths"]) == len(built["levels"])
    for k, w in enumerate(worst, start=1):  # every kept level holds its own target, judged by this file
        assert limit_at(limit, k) is None or w <= limit_at(limit, k), (k, text)
    own = own_strips(folder)  # and measured by this file: the strip agrees with the build's to a hundredth of a point
    assert max(float(np.abs(a - b).max()) for a, b in zip(own, strips)) < 1e-4
    for k in range(1, len(own)):
        change = max(abs(v - r) / max(r, FLOOR) for r, v in zip(own[0], own[k]))
        assert limit_at(limit, k) is None or change <= limit_at(limit, k) + 1e-3, (k, change)
    rows = [t for t in built["measures"]["targets"] if t["name"] == "cover_by_band"]
    cover = [t for t in rows if t.get("judged", True)]
    assert all(t["passed"] and not t["warning"] for t in cover)
    judged = [k for k in range(1, len(strips)) if limit_at(limit, k) is not None]
    assert [t["level"] for t in cover] == judged
    # A level calibration left out is listed as not judged, with why, never as a pass against level 0.
    assert [(t["level"], t["message"].endswith(settled["stopped"])) for t in rows if not t.get("judged", True)] == (
        [(len(strips), True)] if settled.get("stopped") else [])
    for t in cover:
        assert abs(t["relative_difference"] - worst[t["level"] - 1]) < 1e-9 and t["limit"] == limit_at(limit, t["level"])
    side = read_bundle(folder).sidecar  # each kept far level's own target beside its figure
    for k in range(1, len(strips)):
        assert side["levels"][k]["cover"] == {"limit": limit_at(limit, k), "change": round(worst[k - 1], 6)}, k
    for k, widths in enumerate(settled["widths"], start=1):
        assert all(0.5 <= w <= 2.5 for w in widths.values()), k
    return built, rec, strips, settled


MALLOTUS_COVER = {1: 0.10, 2: 0.30, 3: 0.45}


def test_an_advisory_cover_measurement_keeps_the_same_meshes_as_no_target(workspace):
    path = Path("programs/stalked.gw.py")
    source = path.read_text(encoding="utf-8")
    call = "shrub.targets(cover_by_band=p.cover)"
    assert source.count(call) == 1
    path.write_text(source.replace(call, ""), encoding="utf-8")
    plain = sdk("build", program=str(path), out="plain")
    path.write_text(source.replace(call, "shrub.targets(cover_by_band=0., warn='cover_by_band')"), encoding="utf-8")
    seen = sdk("build", program=str(path))
    assert len(plain["levels"]) == len(seen["levels"]) == 4
    rows = [t for t in seen["measures"]["targets"] if t["name"] == "cover_by_band"]
    assert len(rows) == 3 and all(t["warning"] for t in rows) and not all(t["passed"] for t in rows)
    for (_, near), (_, other) in zip(*(read_bundle(r["bundle"]).levels for r in (plain, seen)), strict=True):
        for a, b in zip(near, other, strict=True):
            np.testing.assert_array_equal(a.indices, b.indices)
            np.testing.assert_array_equal(a.positions, b.positions)


def test_the_mallotus_keeps_four_levels_each_within_its_own_target(workspace):
    built, rec, strips, settled = check_plant(workspace, MALLOTUS, None, "mallotus-1901", MALLOTUS_COVER)
    assert rec["levels"]["rules"] == {"culm": "keep", "leaf": "thin"}
    assert rec["targets"]["cover_by_band"] == {"1": 0.10, "2": 0.30, "3": 0.45}
    assert [lv["triangles"] for lv in built["levels"]] == [5546, 2432, 1247, 956]
    assert settled.get("stopped") is None and "calibrating" in built["timing_s"]
    leaves = [p["id"] for p in rec["parts"] if p["group"] == "leaf"]
    for k, widths in enumerate(settled["widths"], start=1):  # as many survivors as thin keeps, from the level before
        assert len(widths) == (316, 158, 79, 40)[k] == len(leaves) // 2 ** k + (k == 3)
        if k > 1:
            assert set(widths) <= set(settled["widths"][k - 2])
    text = sdk("measure", bundle=built["bundle"])
    allowed = [t["message"] for t in text["targets"] if t["name"] == "cover_by_band"]
    assert [m.rsplit("allowed ", 1)[1] for m in allowed] == ["10.00%", "30.00%", "45.00%"]


def test_the_sheet_shows_each_far_levels_cover_beside_its_target(workspace):
    built = sdk("build", program=MALLOTUS)
    side = read_bundle(workspace / built["bundle"]).sidecar
    sheet = sdk("sheet", bundle=built["bundle"])
    far = [t for t in sheet["tiles"] if t["kind"] == "distance"]
    assert [t["level"] for t in far] == [1, 2, 3]
    for t in far:  # the tile's caption reads "cover 9.7% of 10%", from these
        assert t["cover"] == side["levels"][t["level"]]["cover"], t


def test_a_level_not_named_in_a_cover_target_by_level_is_not_judged_and_does_not_stop(workspace):
    path = workspace / "programs" / "named.gw.py"
    text = (workspace / "programs" / "stalked.gw.py").read_text(encoding="utf-8")
    path.write_text(text.replace('Asset("stalked")', 'Asset("named")').replace(
        "shrub.targets(cover_by_band=p.cover)", "shrub.targets(cover_by_band={1: p.cover})"), encoding="utf-8")
    built = sdk("build", program="programs/named.gw.py")
    assert "error" not in built, built.get("error")
    assert [lv["triangles"] for lv in built["levels"]][1:] and len(built["levels"]) == 4  # levels 2 and 3 are kept
    cover = [t for t in built["measures"]["targets"] if t["name"] == "cover_by_band"]
    assert [t["level"] for t in cover] == [1] and cover[0]["passed"]
    notes = [w for w in built["warnings"] if "no cover target" in w]
    assert notes and "far levels 2 and 3" in notes[0], built["warnings"]
    side = read_bundle(workspace / built["bundle"]).sidecar
    assert side["levels"][2]["cover"]["limit"] is None and side["levels"][3]["cover"]["limit"] is None


@pytest.mark.parametrize("given, words", [
    ({0: 0.1}, "level 0 is the reference"),
    ({1: -0.1}, "finite, non-negative"),
    ({1: True}, "finite, non-negative"),
    ({"one": 0.1}, "far levels from 1"),
    ({}, "at least one far level"),
    ({1: 0.1, "1": 0.2}, "two cover targets name level 1"),
])
def test_a_bad_cover_target_by_level_is_refused_with_a_step(given, words):
    with pytest.raises(ValueError, match=re.escape(words)):
        Asset("x").targets(cover_by_band=given)


def test_a_cover_target_by_level_is_kept_as_written():
    a = Asset("x")
    a.part(stem(1, 0.02), group="culm", material="bark")
    a.targets(cover_by_band={2: 0.3, 1: 0.1})
    assert record(a).targets["cover_by_band"] == {"1": 0.1, "2": 0.3}
    a = Asset("y")
    a.part(stem(1, 0.02), group="culm", material="bark")
    a.targets(cover_by_band=0.2)
    assert record(a).targets["cover_by_band"] == 0.2


@pytest.mark.parametrize("program, params, name, limit", [
    (MALLOTUS, {"seed": 1902}, "mallotus-1902", MALLOTUS_COVER),
    (STALKED, None, "stalked", 0.15),
])
def test_other_plants_hold_their_cover_target_at_every_level_they_keep(workspace, program, params, name, limit):
    built, rec, strips, settled = check_plant(workspace, program, params, name, limit)
    if program == STALKED:  # each stalk is drawn exactly when its leaf is
        bundle = read_bundle(workspace / built["bundle"])
        where = bundle.sidecar["values"]["part"]
        group = {p["id"]: p["group"] for p in rec["parts"]}
        for k, (_, prims) in enumerate(bundle.levels):
            shown = {int(i) for p in prims for i in np.unique(np.rint(p.uv_sets[where["set"]][:, "xy".index(where["channel"])]))}
            stalks = {i for i in shown if group[i] == "stalk"}
            assert stalks == {i - 1 for i in shown if group[i] == "leaf"}, k
            assert sum(group[i] == "leaf" for i in shown) == (98, 49, 24, 12)[k]


def test_a_target_too_tight_to_reach_stops_at_level_one_and_says_why(workspace):
    built = sdk("build", program=STALKED, params={"cover": 0.05})
    assert "error" not in built and [lv["level"] for lv in built["levels"]] == [0]
    rec = json.loads((workspace / built["bundle"] / "stalked.parts.json").read_bytes())
    stopped = rec["levels"]["calibrated"]["stopped"]
    assert rec["levels"]["calibrated"]["widths"] == [] and stopped in built["warnings"]
    level, band, value, ref, change = STOPPED.search(stopped).groups()
    assert level == "1" and float(change) > 5.0 and "keeps level 0 only" in stopped
    strips, bottom = stored_strips(workspace / built["bundle"])
    assert abs(float(ref) / 100 - strips[0][int(band)]) < 0.0006
    keep_table("stalked-rejected", table("stalked, cover_by_band=0.05", strips, bottom, 0.05)[0]
               + f"stopped: {stopped}\n")


def test_calibration_gives_the_same_bytes_on_a_second_build(workspace):
    first = sdk("build", program=STALKED)
    again = sdk("build", program=STALKED)
    assert first["fingerprint"] == again["fingerprint"] and first["output_id"] == again["output_id"]


PAINTED = """from greenware import Asset, ribbon, stem

def dry(positions, normals):
    return positions[:, 0] * 2.0 + positions[:, 1]

def build(p):
    a = Asset('painted')
    c = a.part(stem(1, 0.02), group='culm', material='bark')
    for i in range(16):
        a.part(ribbon(0.1, 0.05), group='leaf', material='leaf', on=c, along=0.3 + 0.04 * i,
               turn=(60, 0, 137.5 * i), values={'dry': dry})
    a.levels(3, leaf='thin')
    a.targets(cover_by_band={1: 0.6, 2: 0.9})
    return a
"""


def test_a_function_on_a_calibrated_part_is_called_on_the_vertices_each_level_draws(workspace):
    """The spec's "Values from functions": a thinned part's function is called again at each far level with the
    vertices that level draws; calibrated, those are the calibrated level's."""
    import greenware

    (workspace / "programs" / "painted.gw.py").write_text(PAINTED, encoding="utf-8")
    built = sdk("build", program="programs/painted.gw.py")
    assert "error" not in built, built.get("error")
    assert len(built["levels"]) == 3
    rec = json.loads((workspace / built["bundle"] / "painted.parts.json").read_bytes())
    widths = rec["levels"]["calibrated"]["widths"]
    from greenware.draw.merge import world_transforms

    parsed = PartsRecord.model_validate(rec)
    for k in (1, 2):
        drawn = greenware.read(built["bundle"], level=k)
        leaves = [part for part in drawn.parts if part.group == "leaf"]
        assert sorted(part.id for part in leaves) == sorted(int(i) for i in widths[k - 1])
        worlds = world_transforms(parsed, k)
        for part in leaves:  # the value is the function of where the calibrated vertex is, in the part's frame
            local = np.c_[part.positions, np.ones(len(part.positions))] @ np.linalg.inv(worlds[part.id]).T
            assert np.allclose(part.values["dry"], local[:, 0] * 2.0 + local[:, 1], atol=1e-5), (k, part.id)


TOO_TIGHT_WITH_STAND_IN = ("shrub.levels(4, leaf=\"thin\", stalk=fold(\"leaf\"))",
                           "shrub.part(stem(0.3, 0.05), group=\"far\", material=\"bark\", on=trunk)\n"
                           "    shrub.levels(4, leaf=\"thin\", stalk=fold(\"leaf\"), far=show_from(3))")


def test_left_out_levels_are_said_in_the_summary_measure_and_the_sheet(workspace):
    built = sdk("build", program=STALKED, params={"cover": 0.05})
    stopped = json.loads((workspace / built["bundle"] / "stalked.parts.json").read_bytes())["levels"]["calibrated"]["stopped"]
    summary = sdk("measure", bundle=built["bundle"])
    cover = [t for t in summary["targets"] if t["name"] == "cover_by_band"]
    # Every far level was left out: no pass at level 0 against itself, but a target not judged, and why.
    assert [(t["level"], t["judged"]) for t in cover] == [(1, False)] and stopped in cover[0]["message"]
    assert "not judged" in three_ways("measure", bundle=built["bundle"])["targets"][-1]["message"]
    sheet = sdk("sheet", bundle=built["bundle"])
    assert stopped in sheet["notes"]


def test_a_stand_in_past_where_calibration_stops_is_named(workspace):
    text = (workspace / "programs" / "stalked.gw.py").read_text(encoding="utf-8")
    old, new = TOO_TIGHT_WITH_STAND_IN
    assert old in text
    (workspace / "programs" / "standin.gw.py").write_text(
        text.replace(old, new).replace('Asset("stalked")', 'Asset("standin")').replace(
            "from greenware import Asset, fold,", "from greenware import Asset, fold, show_from,"), encoding="utf-8")
    built = sdk("build", program="programs/standin.gw.py")
    assert "error" not in built, built.get("error")
    assert len(built["levels"]) == 2  # calibration stops at level 2 (the shrub's level 2 cannot hold 15%)
    named = [w for w in built["warnings"] if "show_from(3)" in w]
    assert named and "far" in named[0] and "never drawn" in named[0] and "show_from(1)" in named[0], built["warnings"]


def test_each_engine_is_asked_for_each_far_level_and_a_picture_of_another_level_fails(workspace):
    """The engines draw each far level alone through the sheet's front camera (sheet-views.json "far"); a picture
    passes as level k only when its outline is level k's, so level 0 drawn again in its place fails."""
    from greenware.matrix.sheet import FAR_FILE, engine_views, far_check, far_masks

    built = sdk("build", program=STALKED)
    bundle = read_bundle(workspace / built["bundle"])
    count = len(bundle.levels)
    for engine in ("unreal", "unity", "godot", "blender", "three"):
        spec = engine_views(engine, bundle)
        assert spec["level"] == 0 and spec["far"] == {"view": "front", "levels": list(range(1, count)), "file": FAR_FILE}
    masks = far_masks(bundle)
    for k in range(1, count):
        alpha = np.where(masks[k], 255, 0)
        assert far_check(alpha, masks, k)["passed"]
        wrong = far_check(np.where(masks[0], 255, 0), masks, k)
        assert not wrong["passed"] and wrong["nearest"] == 0, wrong
    single = sdk("build", program=STALKED, params={"cover": 0.05})
    assert "far" not in engine_views("three", read_bundle(workspace / single["bundle"]))
