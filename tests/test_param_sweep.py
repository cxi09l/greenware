"""A build across a program's declared parameters: `build(program, extremes=N)`.

It builds the defaults, then each declared parameter alone at its lowest and its highest, each other option of a
choice and the other state of a toggle, up to N builds. Each build goes through a normal build's checks and is written
under `out/<asset>.extremes/`, never over the program's own bundle. One row for each build says whether it built, its
targets, triangles, draws and warnings; a build that fails or misses a target names the parameter and the value. One
sheet shows each parameter's values side by side, from one view at one scale.

Fixtures: tests/fixtures/extremes/, a figure whose height comes from a skier family and a ski with a length range."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

import greenware
from greenware.errors import GreenwareError
from helpers import three_ways as tw

FIXTURES = Path(__file__).parent / "fixtures" / "extremes"
FIGURE, SKI = "programs/figure.gw.py", "programs/ski.gw.py"


@pytest.fixture
def kit(workspace):
    for name in ("figure.gw.py", "ski.gw.py", "skier.py"):
        shutil.copy(FIXTURES / name, workspace / "programs" / name)
    return workspace


def _rows(answer: dict) -> dict:
    return {row["build"]: row for row in answer["builds"]}


def _same_view_cells(answer: dict, sheet_path: Path) -> dict:
    """Each built cell of the sheet, cropped, by its build."""
    from PIL import Image

    with Image.open(sheet_path) as image:
        sheet = np.asarray(image.convert("RGB"), dtype=np.int16)
    return {cell["build"]: sheet[cell["rectangle"][1]:cell["rectangle"][3], cell["rectangle"][0]:cell["rectangle"][2]]
            for cell in answer["sheet_cells"]}


def _drawn_rows(cell: np.ndarray) -> int:
    """How many rows of pixels the asset covers: those with a pixel far from the cell's empty corner."""
    background = cell[1, 1]
    covered = (np.abs(cell - background).sum(axis=2) > 40).any(axis=1)
    found = np.nonzero(covered)[0]
    return int(found[-1] - found[0] + 1) if len(found) else 0


def test_a_figure_s_height_from_its_family_on_three_routes(kit):
    from greenware.measure.report import REPORT_CHARS

    answer = tw.every_route("build", program=FIGURE, extremes=8)
    assert answer["ok"] is True, answer
    rows = _rows(answer)
    assert list(rows) == ["default", "height-lowest", "height-highest"]
    assert rows["default"]["param"] is None and rows["default"]["value"] is None
    assert (rows["height-lowest"]["param"], rows["height-lowest"]["value"], rows["height-lowest"]["at"]) == \
        ("height", 1.5, "lowest")
    assert (rows["height-highest"]["value"], rows["height-highest"]["at"]) == (2.0, "highest")
    assert rows["height-highest"]["family"] == "skier" and "family" not in rows["default"]
    for row in rows.values():
        assert row["built"] and not row["targets_missed"] and "error" not in row, row
        assert row["triangles"] == [36] and row["draws"] == [3], row
        assert Path(row["bundle"]).as_posix().startswith("out/figure.extremes/")
    # Colours are left out, named; the program's own bundle is not written.
    assert any("coat" in line and "colour" in line for line in answer["left_out"]), answer["left_out"]
    assert answer["combinations_left_out"] == 0 and answer["not_built"] == []
    assert not (kit / "out" / "figure").exists()
    assert answer["folder"] == "out/figure.extremes" and answer["pictures"] == ["out/figure.extremes/extremes.png"]
    assert len(json.dumps(answer)) <= REPORT_CHARS
    # Every row in full beside the sheet, with what Greenware wrote there.
    table = json.loads((kit / "out" / "figure.extremes" / "extremes.json").read_text(encoding="utf-8"))
    assert [row["build"] for row in table["builds"]] == list(rows) and table["written"]


def test_the_sheet_shows_the_taller_figure_taller_from_one_view(kit):
    from PIL import Image

    answer = greenware.build(program=FIGURE, extremes=8).model_dump(mode="json")
    sheet = kit / answer["pictures"][0]
    with Image.open(sheet) as image:
        assert list(image.size) == answer["sheet_size"]
        assert str(image.info.get("Greenware", "")).startswith("look-1/figure/extremes")
    cells = _same_view_cells(answer, sheet)
    assert set(cells) == {"default", "height-lowest", "height-highest"}
    shapes = {cell.shape for cell in cells.values()}
    assert len(shapes) == 1, shapes  # one size for every cell
    for build, cell in cells.items():
        assert cell.std() > 1.0, f"{build}: a blank cell"
    low, mid, high = (_drawn_rows(cells[b]) for b in ("height-lowest", "default", "height-highest"))
    assert 0 < low < mid < high, (low, mid, high)
    # One scale: the drawn heights keep the figures' own proportion, 1.5 m to 2.0 m.
    assert abs(high / low - 2.0 / 1.5) < 0.06, (low, high)


def test_a_ski_s_length_and_tip(kit):
    answer = greenware.build(program=SKI, extremes=8).model_dump(mode="json")
    assert answer["ok"] is True
    rows = _rows(answer)
    assert list(rows) == ["default", "length-lowest", "length-highest", "tip-off"]
    assert rows["tip-off"]["value"] is False and rows["tip-off"]["at"] == "other state"
    assert rows["length-lowest"]["triangles"] == [156] and rows["length-highest"]["triangles"] == [252]
    # Three lengths and two tips make six combinations: four are built, and the two with both changed are left out.
    assert answer["combinations_left_out"] == 2, answer
    assert answer["view"], answer
    cells = _same_view_cells(answer, Path(answer["pictures"][0]))
    assert set(cells) == set(rows)


PLANTED_TARGET = ("    return a\n", "    a.targets(triangles={0: 240})\n    return a\n")


def test_a_target_missed_only_at_the_highest_length_is_found_and_named_on_three_routes(kit):
    path = kit / "programs" / "ski.gw.py"
    path.write_text(path.read_text(encoding="utf-8").replace(*PLANTED_TARGET), encoding="utf-8")
    answer = tw.every_route("build", program=SKI, extremes=8)
    assert answer["ok"] is False
    rows = _rows(answer)
    missed = [b for b, row in rows.items() if row["targets_missed"]]
    assert missed == ["length-highest"], rows
    row = rows["length-highest"]
    assert row["built"] is True and row["targets_met"] == 0
    error = row["error"]
    assert error["code"] == "TARGET_FAILED"
    assert "length" in error["message"] and "2.0" in error["message"] and "highest" in error["message"], error
    assert "252" in error["message"] and error["next"].strip(), error
    # Every other build met the target, and the sheet still came back with the missed one drawn.
    assert all(rows[b]["targets_met"] == 1 and "error" not in rows[b] for b in rows if b != "length-highest")
    assert {cell["build"] for cell in answer["sheet_cells"]} == set(rows)
    # What it drew is marked failed, as a missed build's folder is: check and matrix refuse it.
    bundle = row["bundle"]
    side = json.loads((kit / bundle / "ski.gw.json").read_text(encoding="utf-8"))
    assert side["failed"] and side["failed"][0]["target"]
    for op, kw in (("check", {"bundle": bundle}), ("matrix", {"bundle": bundle, "engines": ["three"]}),
                   ("roblox", {"bundle": bundle})):
        with pytest.raises(GreenwareError) as refused:
            getattr(greenware, op)(**kw)
        assert refused.value.code == "FAILED_BUNDLE", (op, refused.value)
        assert "triangles" in refused.value.message and "picture" in refused.value.next


PLANTED_REFUSAL = ("    h = p.height\n",
                   "    h = p.height\n    if h < 1.55:\n        raise ValueError('the legs are too short to stand')\n")


def test_a_build_refused_at_the_lowest_height_names_the_parameter_and_value(kit):
    path = kit / "programs" / "figure.gw.py"
    path.write_text(path.read_text(encoding="utf-8").replace(*PLANTED_REFUSAL), encoding="utf-8")
    answer = greenware.build(program=FIGURE, extremes=8).model_dump(mode="json")
    assert answer["ok"] is False
    rows = _rows(answer)
    row = rows["height-lowest"]
    assert row["built"] is False and row["bundle"] is None and row["triangles"] == []
    assert "height" in row["error"]["message"] and "1.5" in row["error"]["message"], row
    assert "too short" in row["error"]["message"] and row["error"]["next"].strip()
    assert rows["height-highest"]["built"] and "error" not in rows["height-highest"]
    cells = _same_view_cells(answer, Path(answer["pictures"][0]))
    assert set(cells) == set(rows) and cells["height-lowest"].std() > 1.0  # it says so in its cell


def test_the_cap_names_the_builds_it_left_out(kit):
    answer = greenware.build(program=SKI, extremes=2).model_dump(mode="json")
    assert [row["build"] for row in answer["builds"]] == ["default", "length-lowest"]
    assert len(answer["not_built"]) == 2, answer["not_built"]
    assert "length" in answer["not_built"][0] and "2.0" in answer["not_built"][0]
    assert "tip" in answer["not_built"][1]
    assert any("extremes=4" in line for line in answer["warnings"]), answer["warnings"]
    alone = greenware.build(program=SKI, extremes=1).model_dump(mode="json")
    assert [row["build"] for row in alone["builds"]] == ["default"] and len(alone["not_built"]) == 3
    assert [cell["build"] for cell in alone["sheet_cells"]] == ["default"]
    for wrong in (0, 33, True, 2.5):
        with pytest.raises(GreenwareError) as refused:
            greenware.build(program=SKI, extremes=wrong)
        assert refused.value.code == "BAD_ARGUMENT" and refused.value.next.strip(), wrong


def test_a_program_with_nothing_declared_has_nothing_to_vary(kit):
    error = tw.every_route("build", program="programs/box.gw.py", extremes=4)["error"]
    assert error["code"] == "NOTHING_TO_VARY", error
    assert "declare" in error["next"], error
    (kit / "programs" / "swatch.gw.py").write_text(
        "from greenware import Asset, box, declare\n\nPARAMS = {'paint': declare.color('#203040'), "
        "'seed': declare.seed(3)}\n\n\ndef build(p):\n    a = Asset('swatch')\n"
        "    a.material('paint', base_color=p.paint)\n    a.part(box(1, 1, 0.1), group='s', material='paint')\n"
        "    return a\n", encoding="utf-8")
    with pytest.raises(GreenwareError) as refused:
        greenware.build(program="programs/swatch.gw.py", extremes=4)
    assert refused.value.code == "NOTHING_TO_VARY" and "paint" in refused.value.message
    assert "seed" in refused.value.message


def test_values_given_with_extremes_are_refused(kit):
    with pytest.raises(GreenwareError) as refused:
        greenware.build(program=SKI, extremes=4, params={"tip": False})
    assert refused.value.code == "BAD_ARGUMENT" and "params and extremes were given together" in refused.value.message
    assert "leave params out" in refused.value.next


def test_the_good_bundle_stays_and_the_next_run_clears_only_what_greenware_wrote(kit):
    good = greenware.build(program=SKI)
    before = {p.relative_to(kit / "out" / "ski").as_posix(): p.read_bytes()
              for p in (kit / "out" / "ski").rglob("*") if p.is_file()}
    greenware.build(program=SKI, extremes=8)
    folder = kit / "out" / "ski.extremes"
    (folder / "mine.txt").write_text("the author's own", encoding="utf-8")
    greenware.picture(bundle="out/ski.extremes/length-highest")  # as a missed build's next step says to
    greenware.sheet(bundle="out/ski.extremes/tip-off")
    again = greenware.build(program=SKI, extremes=2)  # fewer builds: the stale ones go, with what was drawn of them
    assert again.warnings[-1].endswith("left there as they were: mine.txt"), again.warnings
    assert sorted(p.name for p in folder.iterdir()) == ["default", "extremes.json", "extremes.png",
                                                        "length-lowest", "mine.txt"]
    assert (folder / "mine.txt").read_text(encoding="utf-8") == "the author's own"
    after = {p.relative_to(kit / "out" / "ski").as_posix(): p.read_bytes()
             for p in (kit / "out" / "ski").rglob("*") if p.is_file()}
    assert after == before and good.bundle == "out/ski"
    # A folder of that name Greenware did not write is refused, untouched.
    shutil.rmtree(kit / "out" / "figure.extremes", ignore_errors=True)
    stranger = kit / "out" / "figure.extremes"
    stranger.mkdir(parents=True)
    (stranger / "notes.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(GreenwareError) as refused:
        greenware.build(program=FIGURE, extremes=4)
    assert refused.value.code == "EXTREMES_FOLDER_TAKEN" and refused.value.next.strip()
    assert [p.name for p in stranger.iterdir()] == ["notes.txt"]


def test_a_run_that_stops_part_way_is_cleared_by_the_next(kit, monkeypatch):
    from greenware.ops import extremes

    def broken(*_args, **_kw):
        raise GreenwareError("DEVICE_LOST", "the drawing device was lost", "build again")

    with monkeypatch.context() as patched, pytest.raises(GreenwareError):
        patched.setattr(extremes, "_sheet", broken)
        greenware.build(program=SKI, extremes=8)
    assert (kit / "out" / "ski.extremes" / "default" / "ski.gw.json").is_file()
    answer = greenware.build(program=SKI, extremes=8)
    assert answer.ok and not answer.warnings, answer.warnings


MANY = """from greenware import Asset, box, declare

PARAMS = {"style": declare.choice("o0", [f"o{i}" for i in range(40)]),
          **{f"plain_value_with_a_long_name_{i:03d}": i for i in range(300)}}


def build(p):
    if p.style != "o0":
        raise ValueError("this style is refused, at length: " + "a long reason " * 200)
    a = Asset("many")
    a.part(box(1, 1, 1, at=(0, 0, 0.5)), group="b", material="wood")
    return a
"""


def test_the_answer_keeps_to_a_build_report_s_limit_and_the_table_keeps_everything(kit):
    from greenware.measure.report import REPORT_CHARS

    (kit / "programs" / "many.gw.py").write_text(MANY, encoding="utf-8")
    answer = greenware.build(program="programs/many.gw.py", extremes=32)
    text = answer.model_dump_json()
    assert len(text) <= REPORT_CHARS, len(text)
    assert answer.ok is False and len(answer.builds) == 32 and answer.shown_in_short
    assert all(row.error and "style" in row.error["message"] for row in answer.builds[1:])
    table = json.loads((kit / "out" / "many.extremes" / "extremes.json").read_text(encoding="utf-8"))
    assert len(table["not_built"]) == 8 and len(table["left_out"]) == 300
    assert len(table["builds"][1]["error"]["message"]) > 2000


def test_discover_leads_to_extremes_from_its_words(kit):
    found = greenware.discover(query="extremes").model_dump(mode="json")
    assert found["matches"][0]["id"] == "api:build", found["matches"][:3]
