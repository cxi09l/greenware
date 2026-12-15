"""The two canopies share a ruler, at rest, without rescaling the smaller plant."""
from pathlib import Path
import shutil

import pytest

from helpers.three_ways import three_ways
from scripts.compare_mallotus import compare, check_reference, cameras


def wall(width, height):
    a, b, c, d = [-width / 2, 0, 0], [width / 2, 0, 0], [width / 2, 0, height], [-width / 2, 0, height]
    return [a, b, c, a, c, d]


def test_cover_counts_the_same_centimetres_even_where_the_second_tree_stops():
    tall, short = wall(60, 100), wall(60, 50)
    result = compare([tall, tall], [short, short])
    assert result["strip"]["count"] == 10
    assert result["strip"]["band_height_m"] == 0.1
    assert result["strip"]["strip_width_m"] == 1.2
    assert len(result["strip"]["yaws_deg"]) == 8
    for pair in result["levels"]:
        assert pair["greenware"]["size_m"] == [0.6, 0.0, 0.5]
        assert pair["reference"]["triangles"] == 2
        delta = pair["greenware_minus_reference"]
        assert delta["cover"][:5] == pytest.approx([0] * 5, abs=1e-11)
        assert max(delta["cover"][5:]) < -0.1
        assert len(delta["mean_area_m2"]) == 6
        assert sum(delta["mean_area_m2"]) < 0
        assert len(delta["views"]) == 16
    assert result["levels"][1]["greenware"]["max_cover_change"] == 0


def test_floor_is_five_percent_and_the_silhouette_counts_outer_branches():
    slim = wall(1, 200)
    wider = wall(2, 200)
    a, b = compare([slim, wider], [wall(200, 200), wall(400, 200)])["levels"]
    change = b["reference"]["max_cover_change"]
    assert 0 < change < 0.2
    assert change == pytest.approx(a["reference"]["cover"][0] / .05)
    assert sum(b["greenware"]["mean_area_m2"]) == pytest.approx(2 * sum(a["greenware"]["mean_area_m2"]))


def test_missing_or_unreadable_levels_never_compare_equal():
    canopy = wall(60, 100)
    with pytest.raises(ValueError, match="level"):
        compare([canopy, canopy], [canopy])
    for bad in ([], canopy[:-1], [[float("nan"), 0, 0]] * 3, [[0, 0, 0]] * 3):
        with pytest.raises(ValueError, match="render data"):
            compare([canopy], [bad])


def test_lab_views_agree_on_a_point_between_the_two_trunks():
    import math

    for distance, pose in zip((1500, 4000), cameras().values(), strict=True):
        x, y, z = pose["position_cm"]
        assert (x, y) == (0, distance)
        assert z + math.tan(math.radians(pose["pitch_deg"])) * y == pytest.approx(87.5, abs=.0001)
        assert pose["yaw_deg"] == -90
        assert pose["fov_deg"] == 90


def test_a_renamed_unverified_reference_is_refused_before_opening_the_editor(tmp_path):
    file = tmp_path / "SM_Mallotus_0.uasset"
    file.write_bytes(b"other tree")
    with pytest.raises(ValueError, match="SHA-256"):
        check_reference(file)
    assert file.read_bytes() == b"other tree"


def test_lab_counts_match_the_bark_revision_and_every_render_buffer():
    from scripts.compare_mallotus import TRIANGLES, check_render_counts

    assert TRIANGLES == [9776, 1516, 576, 220]
    corners = [[None] * (n * 3) for n in TRIANGLES]
    rows = [dict(triangles=n, sections=1, slots=[0]) for n in TRIANGLES]
    rows[0].update(sections=2, slots=[0, 1])
    rows[3].update(slots=[2])
    check_render_counts("reference", corners, rows, TRIANGLES)
    with pytest.raises(ValueError, match="triangle"):
        check_render_counts("reference", corners, [dict(rows[0], triangles=9274), *rows[1:]], TRIANGLES)
    with pytest.raises(ValueError, match="triangle"):
        check_render_counts("reference", [corners[0][:-1], *corners[1:]], rows, TRIANGLES)
    for damaged in (dict(rows[0], sections=1), dict(rows[0], slots=[1])):
        with pytest.raises(ValueError, match="bark"):
            check_render_counts("reference", corners, [damaged, *rows[1:]], TRIANGLES)
    with pytest.raises(ValueError, match="slots"):
        check_render_counts("reference", corners, [*rows[:3], dict(rows[3], slots=[0])], TRIANGLES)
    check_render_counts("greenware", [[None] * 9], [dict(triangles=3, sections=1, slots=[0])], [3])


def test_same_size_geometry_from_another_revision_cannot_claim_the_original_target_results(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from greenware.bundle import read
    from scripts import compare_mallotus as lab

    name = "mallotus.glb"
    (tmp_path / name).write_bytes(b"original")
    pinned = SimpleNamespace(path=tmp_path, generation="v1", sidecar={"levels": [{"file": name}]})
    monkeypatch.setattr(read, "open_bundle", lambda path: nullcontext(pinned))
    wrong = {"loaded": [{"file": name, "sha256": "b" * 64, "bytes": 8}]}
    monkeypatch.setattr(lab, "_capture", lambda *args: wrong)
    with pytest.raises(ValueError, match="changed since"):
        lab.verified_capture(None, tmp_path, None, None, "v0")
    with pytest.raises(ValueError, match="SHA-256"):
        lab.verified_capture(None, tmp_path, None, None, "v1")


def test_the_calibrated_seed_keeps_its_scale_and_reports_the_authored_targets(tmp_path, monkeypatch):
    program = Path(__file__).resolve().parent / "programs" / "calibrated" / "mallotus.gw.py"
    shutil.copy(program, tmp_path)
    monkeypatch.chdir(tmp_path)
    made = three_ways("build", program=program.name, out="out")
    assert "error" not in made
    measured = three_ways("measure", bundle="out/mallotus", detail="full")
    levels = measured["levels"]
    assert len(levels) == 4 and 7.30 <= levels[0]["bounds_m"]["max"][2] <= 7.50
    assert [t["limit"] for t in measured["targets"] if t["name"] == "cover_by_band"] == [.10, .30, .45]
    assert all(t["passed"] for t in measured["targets"])
