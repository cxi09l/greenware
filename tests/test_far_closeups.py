"""Each far level drawn close up on the review sheet, and the note when a far level switches in so far off that the
asset will hardly show (proposals, 12 December 2026)."""

import re
from pathlib import Path

import numpy as np
from PIL import Image

from greenware.view.sheets import sheet_layout
from helpers.three_ways import every_route, sdk

PUMP = Path(__file__).parent / "fixtures" / "far_levels" / "pump.gw.py"
SHARE = 0.15  # a close-up's silhouette height is within this share of the near view's: a far level may leave out
# detail at the top, as the pump's level 3 leaves out its grip (12 % of its height)


def _pump(workspace, text: str | None = None) -> str:
    path = workspace / "programs" / "pump.gw.py"
    path.write_text(PUMP.read_text(encoding="utf-8") if text is None else text, encoding="utf-8", newline="\n")
    return "programs/pump.gw.py"


def _cells(answer) -> list[tuple[dict, np.ndarray]]:
    """Each cell of sheet.png with its tile, read where the sheet lays it out."""
    tiles = [t for t in answer["tiles"] if t["kind"] in ("side", "distance", "scale")]
    close = sum(1 for t in tiles if t["kind"] == "side" and t["level"])
    size, rectangles = sheet_layout(len(tiles), 3, close_ups=close)
    (sheet,) = [p for p in answer["pictures"] if p.endswith("sheet.png")]
    with Image.open(sheet) as image:
        assert image.size == size, (image.size, size)
        pixels = np.asarray(image.convert("RGB")).astype(int)
    return [(t, pixels[y0:y1, x0:x1]) for t, (x0, y0, x1, y1) in zip(tiles, rectangles)]


def _shape(cell: np.ndarray) -> tuple[float, int, int]:
    """The share of the cell the asset covers, its silhouette's height in pixels and its lowest row: what differs
    from the sky, read at the cell's top corners, by more than a little."""
    sky = np.concatenate([cell[:3, :3], cell[:3, -3:]]).reshape(-1, 3).mean(axis=0)
    covered = np.abs(cell - sky).sum(axis=2) > 30
    rows = np.nonzero(covered.sum(axis=1) > 2)[0]
    if not len(rows):
        return float(covered.mean()), 0, -1
    return float(covered.mean()), int(rows.max() - rows.min() + 1), int(rows.max())


def test_the_sheet_draws_each_of_three_far_levels_close_up_as_large_as_the_near_view(workspace):
    built = sdk("build", program=_pump(workspace))
    assert "error" not in built and len(built["levels"]) == 4, built
    answer = every_route("sheet", bundle=built["bundle"])
    cells = _cells(answer)
    (near, near_cell), = [(t, c) for t, c in cells if t["kind"] == "side" and t["side"] == "front" and not t["level"]]
    close = [(t, c) for t, c in cells if t["kind"] == "side" and t["level"]]
    assert [t["level"] for t, _ in close] == [1, 2, 3]
    assert all(t["side"] == "front" and t["width_m"] == near["width_m"] for t, _ in close), close
    assert [round(t["from_m"]) for t, _ in close] == [108, 110, 112]
    share, height, ground = _shape(near_cell)
    assert share > 0.05 and height > 100, (share, height)
    for tile, cell in close:
        covered, tall, low = _shape(cell)
        assert covered > 0.5 * share, (tile, covered, share)  # not blank: the level is drawn, close up
        assert low == ground, (tile, low, ground)  # the same framing: it stands on the near view's ground
        assert abs(tall - height) <= SHARE * height, (tile, tall, height)
    # The sheet the build wrote is the one sheet draws.
    (written,) = [p for p in built["pictures"] if p.endswith("sheet.png")]
    (drawn,) = [p for p in answer["pictures"] if p.endswith("sheet.png")]
    assert Path(written).read_bytes() == Path(drawn).read_bytes()


def test_close_ups_take_a_row_of_their_own_below_the_cells_that_were_there():
    for cells in (7, 8, 9, 10, 12):
        for close in (1, 2, 3, 5):
            size, rectangles = sheet_layout(cells + close, 3, close_ups=close)
            before_size, before = sheet_layout(cells, 3)
            assert rectangles[:cells] == before and size[0] == before_size[0]
            first = rectangles[cells]
            assert first[0] == before[0][0] and first[1] > max(r[1] for r in before)
    assert sheet_layout(10, 3) == sheet_layout(10, 3, close_ups=0)


def test_an_asset_without_far_levels_has_the_sheet_it_had(workspace):
    built = sdk("build", program="programs/box.gw.py")
    assert len(built["levels"]) == 1
    answer = sdk("sheet", bundle=built["bundle"])
    assert [(t["kind"], t.get("side"), t.get("level")) for t in answer["tiles"] if t["kind"] != "value"] == [
        *[("side", s, 0) for s in ("front", "right", "back", "left", "top", "bottom")], ("scale", None, None)]
    (sheet,) = [p for p in answer["pictures"] if p.endswith("sheet.png")]
    with Image.open(sheet) as image:
        assert image.size == (792, 898)  # as on 12 December 2026, before the close-ups


def _followed(note: str, text: str) -> str:
    """The program with each of the note's "write X in place of Y" replacements made, each Y found once."""
    pairs = re.findall(r"(\w+=\S+?) in place of (\w+=\w+\(\d\))", note)
    assert pairs, note
    for new, old in pairs:
        assert text.count(old) == 1, (old, text)
        text = text.replace(old, new)
    return text


def _far_notes(answer) -> list[str]:
    return [w for w in answer["warnings"] if w.startswith("far level")]


def test_far_levels_that_switch_in_where_the_pump_hardly_shows_give_a_note_whose_step_works(workspace):
    program = _pump(workspace)
    built = every_route("build", program=program)
    assert "error" not in built, built
    (note,) = _far_notes(built)
    assert "far level 1 switches in at 108 m" in note and "levels 2 and 3 follow at 110 and 112 m" in note, note
    assert re.search(r"where pump, 1\.36 m at its largest, is 11\.8 pixels across", note), note
    assert "kerb, 17.3 cm" in note, note
    text = _followed(note, PUMP.read_text(encoding="utf-8"))
    again = sdk("build", program=_pump(workspace, text))  # the step, word for word
    assert "error" not in again and len(again["levels"]) == 4, again
    assert _far_notes(again) == [], again["warnings"]


def test_a_far_level_that_switches_in_near_gives_no_note(workspace):
    built = sdk("build", program="programs/rifle.gw.py")
    assert "error" not in built and len(built["levels"]) == 2, built
    assert _far_notes(built) == [], built["warnings"]


def _fixture(workspace, name: str) -> tuple[Path, str]:
    path = workspace / "programs" / f"{name}.gw.py"
    path.write_text((PUMP.parent / f"{name}.gw.py").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    return path, f"programs/{name}.gw.py"


def test_a_thinned_last_level_that_hardly_shows_gives_the_step_of_fewer_levels(workspace):
    path, program = _fixture(workspace, "tuft")
    built = sdk("build", program=program)
    assert "error" not in built and len(built["levels"]) == 5, built
    (note,) = _far_notes(built)
    assert note.startswith("far level 3 switches in at 24.9 m") and "level 4 follows at 35.3 m" in note, note
    step = re.search(r"ask for fewer: asset\.levels\(count=(\d), \.\.\.\), taking out (\S+)$", note)
    assert step and step[2] == "seed=drop(4)", note
    text = path.read_text(encoding="utf-8")
    assert text.count("a.levels(count=5, ") == 1 and text.count(", " + step[2]) == 1
    text = text.replace("a.levels(count=5, ", f"a.levels(count={step[1]}, ").replace(", " + step[2], "")
    path.write_text(text, encoding="utf-8", newline="\n")
    again = sdk("build", program=program)  # the step, followed
    assert "error" not in again and len(again["levels"]) == 3, again
    assert _far_notes(again) == [], again["warnings"]


def test_a_first_far_level_that_hardly_shows_for_a_stand_in_gives_the_step_to_leave_levels_out(workspace):
    path, program = _fixture(workspace, "stand")
    built = sdk("build", program=program)
    assert "error" not in built and len(built["levels"]) == 2, built
    (note,) = _far_notes(built)
    assert note.startswith("far level 1 switches in at 187 m") and "is 8.0 pixels across" in note, note
    assert note.endswith("leave levels() out, removing the asset.levels(...) call and every part of awning, which "
                         "shows only at far levels"), note
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    gone = [line for line in lines if line.strip().startswith("a.levels(") or 'group="awning"' in line]
    assert len(gone) == 2, gone
    path.write_text("".join(line for line in lines if line not in gone), encoding="utf-8", newline="\n")
    again = sdk("build", program=program)  # the step, followed
    assert "error" not in again and len(again["levels"]) == 1, again
    assert _far_notes(again) == [], again["warnings"]


def test_the_potted_reeds_give_no_note(workspace):
    """Their last level shows at 13.8 px, over the proposed 13."""
    built = sdk("build", program="programs/potted.gw.py")
    assert "error" not in built and len(built["levels"]) == 4, built
    assert _far_notes(built) == [], built["warnings"]


def test_a_scene_that_places_the_pump_gives_its_note_naming_it(workspace):
    _pump(workspace)
    (workspace / "programs" / "yard.scene.gw.py").write_text(
        "from greenware import Scene\n\n\ndef build(p):\n    scene = Scene('yard')\n    pump = scene.asset('pump.gw.py')\n"
        "    scene.place(pump)\n    scene.place(pump, at=(3, 0, 0))\n    return scene\n", encoding="utf-8", newline="\n")
    built = every_route("build", program="programs/yard.scene.gw.py")
    assert "error" not in built, built
    (note,) = [w for w in built["warnings"] if "far level" in w]
    assert note.startswith("pump: far level 1 switches in at 108 m") and "write kerb='keep' in place of kerb=drop(1)" in note


def test_keeping_the_group_moves_the_later_rules_down_so_the_step_builds(workspace):
    path, program = _fixture(workspace, "depot")
    built = sdk("build", program=program)
    assert "error" not in built and len(built["levels"]) == 3, built
    (note,) = _far_notes(built)
    assert "write awning='keep' in place of awning=drop(1) and latch=drop(1) in place of latch=drop(2)" in note, note
    path.write_text(_followed(note, path.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    again = sdk("build", program=program)  # the step, word for word
    assert "error" not in again and len(again["levels"]) == 2, again
    assert _far_notes(again) == [], again["warnings"]


def test_the_values_picture_does_not_draw_the_close_ups(workspace, monkeypatch):
    import greenware.view.worker as worker
    from greenware.ops.picture import _review

    built = sdk("build", program=_pump(workspace))
    asked = {}

    def seen(bundle, **kw):
        asked[len(asked)] = kw["close_ups"]
        raise RuntimeError("not drawn")

    monkeypatch.setattr(worker, "draw_in_worker", seen)
    monkeypatch.delenv("GREENWARE_VIEW_IN_PROCESS", raising=False)
    for kind in ("values", "distances", "sheet"):
        try:
            _review(built["bundle"], kind, None, "auto", [])
        except RuntimeError:
            pass
    assert asked == {0: False, 1: True, 2: True}
