"""M0-22 measures the stored geometry and evaluates the author's targets before publication."""

from pathlib import Path

import pytest

from helpers.three_ways import sdk, three_ways


def program(workspace, name, body):
    path = workspace / "programs" / (name + ".gw.py")
    path.write_text(
        "from greenware import Asset, box, ribbon, drop\n\n"
        "def build(p):\n    a = Asset("
        + repr(name)
        + ")\n"
        + "\n".join("    " + line for line in body.splitlines())
        + "\n    return a\n",
        encoding="utf-8",
    )
    return "programs/" + path.name


def test_box_measures_match_the_published_mesh_three_ways(workspace):
    built = three_ways("build", program="programs/box.gw.py")
    summary = three_ways("measure", bundle=built["bundle"])
    assert summary == built["measures"]
    result = three_ways("measure", bundle=built["bundle"], detail="full")
    (level,) = result["levels"]
    assert level["triangles"] == 12
    assert level["bounds_m"] == built["bounds"]
    assert level["values"] == {"part": [0.0, 0.0]}
    assert level["closure"]["0"]["closed"]
    front = next(v for v in level["silhouette"]["views"] if v["yaw_deg"] == 0 and v["elevation_deg"] == 0)
    assert len(front["area_m2"]) == 6
    assert sum(front["area_m2"]) == pytest.approx(0.4 * 0.2)
    assert level["cover"]["band_height_m"] == 0.1
    assert level["cover"]["count"] == 2
    assert level["joins"]["count"] == 0 and level["joins"]["largest_m"] is None


def test_cover_and_silhouette_count_overlapping_faces_once(workspace):
    part = "a.part(box(.6,.6,.2), group='body', material='wood')"
    one = program(workspace, "one", part)
    twice = program(workspace, "twice", part + "\n" + part)
    a, b = [sdk("measure", bundle=sdk("build", program=f)["bundle"], detail="full")["levels"][0] for f in (one, twice)]
    assert a["silhouette"] == b["silhouette"]
    assert a["cover"] == b["cover"]
    # Four cardinal sides are .6 m wide and the four diagonals are .6 * sqrt(2).
    expected = (0.6 + 0.6 * 2**0.5) / 2 / 1.2
    assert a["cover"]["fractions"] == pytest.approx([expected, expected], abs=1e-6)
    assert b["triangles"] == 2 * a["triangles"]


def test_gap_questions_use_the_drawn_parts_and_exact_names(workspace):
    path = program(
        workspace,
        "joins",
        "parent = a.part(box(1,1,.2), group='body', material='wood')\n"
        "a.part(box(.5,.5,.2), group='lid', material='wood', on=parent, at=(0,0,.35))\n"
        "a.part(box(.1,.1,.1), group='knob', material='wood', at=(2,0,0))\n"
        "a.part(box(.1,.1,.1), group='knob', material='wood', at=(3,0,0))",
    )
    built = sdk("build", program=path)
    assert built["measures"]["levels"][0]["joins"]["largest_m"] == pytest.approx(0.15)
    gap = three_ways("measure", bundle=built["bundle"], gap=["body", "lid"])["gap"]
    assert gap["parts"] == [0, 1] and gap["metres"] == pytest.approx(0.15)
    separate = three_ways("measure", bundle=built["bundle"], gap=["2", "3"])["gap"]
    assert separate["metres"] == pytest.approx(0.9)
    assert three_ways("measure", bundle=built["bundle"], gap=["knob", "lid"])["error"]["code"] == "BAD_ARGUMENT"


def test_targets_refuse_before_replacing_a_bundle_and_can_warn(workspace):
    base = "a.part(box(.4,.3,.2), group='body', material='wood')"
    path = program(workspace, "budget", base + "\na.targets(triangles={0:12}, closed='body')")
    good = three_ways("build", program=path)
    assert all(x["passed"] for x in good["measures"]["targets"])
    glb = Path(good["bundle"]) / "budget.glb"
    before = glb.read_bytes()
    program(workspace, "budget", base + "\na.targets(triangles={0:11})")
    err = three_ways("build", program=path)["error"]
    assert err["code"] == "TARGET_FAILED" and "12" in err["message"] and "11" in err["message"]
    assert glb.read_bytes() == before
    assert three_ways("measure", bundle=good["bundle"]) == good["measures"]
    program(workspace, "budget", base + "\na.targets(triangles={0:11}, warn=['triangles'])")
    warned = three_ways("build", program=path)
    assert len(warned["warnings"]) == 1
    (target,) = warned["measures"]["targets"]
    assert not target["passed"] and target["warning"]


def test_open_ribbon_cannot_meet_a_closed_body_target(workspace):
    path = program(
        workspace,
        "openbody",
        "a.part(ribbon(1,.2), group='leaf', material='leaf')\na.targets(closed='leaf', warn=['closed'])",
    )
    result = three_ways("build", program=path)
    assert result["measures"]["levels"][0]["closure"]["open"]["leaf"]["parts"] == [0]
    full = sdk("measure", bundle=result["bundle"], detail="full")
    assert not full["levels"][0]["closure"]["0"]["closed"]
    assert not result["measures"]["targets"][0]["passed"]


def test_every_physical_cover_band_uses_the_same_reference_at_each_level(workspace):
    import greenware

    path = program(
        workspace,
        "bands",
        "a.part(box(.6,.6,.2), group='base', material='wood')\n"
        "a.part(box(.6,.6,.2), group='top', material='wood', at=(0,0,.4), values={'heat':5})\n"
        "a.levels(2, top=drop(1))\na.targets(cover_by_band=.1, triangles={0:24,1:12}, warn='cover_by_band')",
    )
    result = three_ways("build", program=path)
    read = three_ways("measure", bundle=result["bundle"], detail="full")
    base, far = read["levels"]
    for item in (base, far):
        silhouette = item["silhouette"]
        total = sum(sum(view["area_m2"]) for view in silhouette["views"]) / 16
        assert silhouette["mean_total_area_m2"] == pytest.approx(total)
        assert silhouette["area_ratio_to_level_0"] == pytest.approx(total / base["silhouette"]["mean_total_area_m2"])
    assert far["silhouette"]["area_ratio_to_level_0"] < 1
    assert "silhouette" not in result["measures"]["levels"][0]
    report = greenware.measure(result["bundle"], detail="full")
    assert f"{far['silhouette']['area_ratio_to_level_0']:.2%} of level 0" in report.text()
    for level in report.levels:
        del level["silhouette"]["mean_total_area_m2"]
        del level["silhouette"]["area_ratio_to_level_0"]
    assert report.text().count("mean silhouette (m² by band)") == 2
    assert base["values"]["heat"] == [0, 5] and far["values"]["heat"] == [0, 0]
    assert [lv["cover"]["count"] for lv in (base, far)] == [6, 6]
    assert base["cover"]["fractions"][2:4] == [0, 0]
    assert far["cover"]["fractions"][4:] == [0, 0]
    (advisory,) = [t for t in read["targets"] if not t["passed"]]
    assert advisory["name"] == "cover_by_band" and advisory["warning"]
    assert advisory["level"] == 1 and advisory["band"] in (4, 5) and advisory["relative_difference"] == 1
    assert (
        three_ways("measure", bundle=result["bundle"], level=1, gap=["base", "top"])["error"]["code"]
        == "BAD_ARGUMENT"
    )


@pytest.mark.parametrize("first", [None, [0.0] * 6])
def test_a_missing_or_empty_silhouette_never_supplies_a_false_baseline(first):
    from greenware.measure.report import _whole_silhouettes

    levels = [{"level": i, "silhouette": {"mean_area_m2": bands}}
              for i, bands in enumerate((first, [.5] * 6))]
    _whole_silhouettes(levels)
    assert levels[1]["silhouette"]["mean_total_area_m2"] == 3.0
    assert all(level["silhouette"]["area_ratio_to_level_0"] is None for level in levels)


def test_rejected_edit_preserves_source_revision_and_bundle_generation(workspace):
    # The revision store is enabled by the workspace marker written by init.
    made = sdk("init", path="project")
    assert "error" not in made
    folder = workspace / "project"
    path = str(
        folder
        / program(
            folder,
            "jointed",
            "parent = a.part(box(1,1,1), group='body', material='wood')\n"
            "a.part(box(.2,.2,.2), group='lid', material='wood', on=parent, at=(0,0,.75))\n"
            "a.targets(max_gap_m=.2)",
        )
    )
    built = three_ways("build", program=path, out=str(folder / "out"))
    raw = Path(path).read_bytes()
    assert built["measures"]["levels"][0]["joins"]["largest_m"] == pytest.approx(0.15)
    revisions = sorted(p.relative_to(folder) for p in folder.rglob("revision.json"))
    assert len(revisions) == 1
    err = three_ways(
        "edit",
        program=path,
        base=built["source"],
        out=str(folder / "out"),
        replacements=[{"old": "max_gap_m=.2", "new": "max_gap_m=.1"}],
    )["error"]
    assert err["code"] == "TARGET_FAILED" and "gap" in err["message"]
    assert Path(path).read_bytes() == raw and sdk("source", program=path)["source"] == built["source"]
    assert sorted(p.relative_to(folder) for p in folder.rglob("revision.json")) == revisions
    assert three_ways("measure", bundle=built["bundle"]) == built["measures"]


def test_growing_join_checks_the_foot_against_its_own_parent(workspace):
    path = program(
        workspace,
        "feet",
        "p = a.part(box(1,1,1), group='body', material='wood')\n"
        "a.part(ribbon(1,.25), group='leaf', material='leaf', on=p, at=(0,0,.75), turn=(180,0,0))\n"
        "a.part(box(1,1,.1), group='other', material='wood', at=(0,0,.8))",
    )
    built = three_ways("build", program=path)
    # The blade goes through the parent and its foot touches a different box.
    # Both a whole-leaf nearest point and a nearest-any-parent search would report zero.
    assert built["measures"]["levels"][0]["joins"]["largest_m"] == pytest.approx(0.25)
    assert three_ways("measure", bundle=built["bundle"], gap=["leaf", "body"])["gap"]["metres"] == pytest.approx(
        0.25
    )
    assert three_ways("measure", bundle=built["bundle"], gap=["leaf", "other"])["gap"]["metres"] < 1e-6


def test_compressed_cover_preserves_each_physical_row_for_a_tall_asset(workspace):
    path = program(workspace, "tower", "a.part(box(.6,.6,1000), group='body', material='wood')")
    built = sdk("build", program=path)
    cover = sdk("measure", bundle=built["bundle"], detail="full")["levels"][0]["cover"]
    assert cover["count"] == 10000 and cover["bottom_m"] == -500.0
    assert len(cover["linear_runs"]) < 8
    assert cover["linear_runs"][0][0] == 0 and cover["linear_runs"][-1][1] == 10000
    expected = (0.6 + 0.6 * 2**0.5) / 2 / 1.2
    for _, _, a, b in cover["linear_runs"]:
        assert (a, b) == pytest.approx((expected, expected), abs=1e-6)


def test_measure_checks_inventory_before_reading_record(workspace):
    base = sdk("build", program="programs/box.gw.py")
    file = Path(base["bundle"]) / "box.parts.json"
    file.write_bytes(file.read_bytes() + b" ")
    assert three_ways("measure", bundle=base["bundle"])["error"]["code"] == "BAD_BUNDLE"


def test_named_gaps_on_open_surfaces_include_edge_and_face_interiors():
    import numpy as np
    from greenware.measure.surface import Surface, surface_gap

    def face(points):
        return Surface(np.array([points], dtype=float), np.zeros((1, 3, 2)))

    floor = face([(-2, -2, 0), (2, -2, 0), (0, 2, 0)])
    pierces = face([(-3, 0, -1), (3, 0, -1), (0, 0, 1)])
    above = face([(-3, 0, 0.2), (3, 0, 0.2), (0, 0, 2)])
    for a, b in ((floor, pierces), (pierces, floor)):
        assert surface_gap(a, b) == 0
    for a, b in ((floor, above), (above, floor)):
        assert surface_gap(a, b) == pytest.approx(0.2)


@pytest.mark.parametrize(
    "bad",
    [
        {"triangles": {True: 3}},
        {"triangles": {0: 4.5}},
        {"cover_by_band": float("nan")},
        {"max_gap_m": -1},
        {"closed": []},
        {"triangles": {0: 12}, "warn": "closed"},
    ],
)
def test_invalid_targets_fail_at_the_author_call(bad):
    from greenware import Asset

    with pytest.raises(ValueError):
        Asset("test").targets(**bad)


def test_targets_from_separate_calls_are_all_enforced(workspace):
    path = program(
        workspace,
        "missing",
        "a.part(box(.4,.3,.2), group='body', material='wood')\n"
        "a.targets(triangles={1:12}, warn='triangles')\n"
        "a.targets(closed='absent', warn='closed')",
    )
    result = three_ways("build", program=path)
    assert len(result["warnings"]) == 2
    assert "level absent" in result["warnings"][0] and "unknown group" in result["warnings"][1]
    assert all(t["warning"] and not t["passed"] for t in result["measures"]["targets"])


def test_a_bundle_with_no_file_inventory_is_not_measured(workspace):
    import hashlib
    import json
    from greenware.bundle.glb import write_glb
    from greenware.bundle.ids import fingerprint
    from greenware.ops.build import build_bundle

    _, _, built = build_bundle("programs/box.gw.py")
    folder = workspace / "legacy"
    folder.mkdir()
    prims = built["glb_levels"][0]
    side = {k: v for k, v in built["sidecar"].items() if k not in {"files", "recipe", "output_id"}}
    side["fingerprint"] = fingerprint([prims], side)
    original = json.dumps(side).encode()
    digest = hashlib.sha256(original).hexdigest()
    (folder / "box.gw.json").write_bytes(original)
    (folder / "box.glb").write_bytes(
        write_glb("box", prims, {"greenware": {"sidecar": "box.gw.json", "sha256": digest}})
    )
    (folder / "box.parts.json").write_bytes(built["files"]["box.parts.json"])
    (folder / "box.gw.py").write_text("raise RuntimeError('the archived source was run')\n", encoding="utf-8")
    assert three_ways("measure", bundle="legacy")["error"]["code"] == "BAD_BUNDLE"


def test_strip_integral_matches_independent_clipped_areas_including_holes():
    import shapely
    from greenware.measure.projection import Strip, YAWS

    shape = shapely.Polygon(
        [(-0.45, 0.03), (0.49, 0.12), (0.36, 0.82), (0.2, 0.98), (-0.4, 0.93)],
        holes=[[(-0.21, 0.3), (0.25, 0.31), (0.08, 0.77), (-0.19, 0.72)]],
    )
    height, width = 1.36, 1.7
    strip = Strip(-0.7, height)
    for _ in YAWS:
        strip.polygon(shape, width, height)
    expected = []
    for i in range(strip.count):
        box = shapely.box(-0.6 / width, 0.1 * i / height, 0.6 / width, 0.1 * (i + 1) / height)
        expected.append(shapely.intersection(shape, box).area * width * height / 0.12)
    assert strip.report()["fractions"] == pytest.approx(expected, abs=2e-12)


def test_open_sheet_joins_measure_edges_that_cross_with_neither_endpoint_inside():
    import numpy as np
    from greenware.measure.surface import Surface, surface_gap

    first = np.array(
        [[[-4, -0.05, 0], [4, -0.05, 0], [4, 0.05, 0]], [[-4, -0.05, 0], [4, 0.05, 0], [-4, 0.05, 0]]]
    )
    second = first[:, :, [1, 0, 2]].copy()
    second[:, :, 2] += 0.125
    zero_uv = np.zeros((2, 3, 2))
    assert surface_gap(Surface(first, zero_uv), Surface(second, zero_uv)) == pytest.approx(0.125)
