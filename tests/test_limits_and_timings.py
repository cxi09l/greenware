"""The limits and the time an author plans around, and where to note a fault in Greenware itself.

- `discover(capabilities=True)` lists, in plain words with units, the limits an author can reach, read from the one
  table in greenware.record.limits, and the program's time limit, alike on the SDK, the command line and MCP.
- A build's answer says how long it took, by stage. Times differ from run to run, so they are in no fingerprint,
  recipe, stored revision or bundle file, and check compares none.
- Each skill, and the workspace guide, says where to note a fault in Greenware itself."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import greenware
from greenware.guide import read_skill, skill_names
from greenware.record.limits import AUTHOR_LIMITS, LIMITS
from greenware.run.native import TIMEOUT_S
from helpers.three_ways import cli, every_route, mcp, sdk

STAGES = ["program", "drawing", "far_levels", "measuring", "pictures", "writing", "total"]


def test_the_capabilities_answer_lists_the_limits_in_words_on_three_routes(workspace):
    caps = every_route("discover", capabilities=True)["capabilities"]
    said = caps["author_limits"]
    operations = ["picture_views", "picture_size", "picture_seconds", "levels", "value_slots", "engine_seconds",
                  "discover_ids"]
    assert list(said) == ["program_seconds", *AUTHOR_LIMITS, *operations]
    assert f"at most {TIMEOUT_S} s" in said["program_seconds"] and "PROGRAM_TIMEOUT" in said["program_seconds"]
    for key, (unit, *_rest) in AUTHOR_LIMITS.items():
        assert key in LIMITS, key  # read from the one table: no limit of its own
        assert unit in said[key], (key, said[key])
    assert "100,000 parts" in said["parts"] and "1,048,576 bytes (1 MiB)" in said["program_bytes"]
    assert "at least 0.0001 m" in said["bevel_least_m"]
    assert "20 mm for each metre" in said["hull_points"] and "1 mm" in said["hull_points"]
    assert caps["limits"] == LIMITS  # the raw table is still given as it was
    # The operations' own limits, each read from its one constant.
    from greenware.guide.catalog import MAX_DETAIL_IDS
    from greenware.matrix.run import TIMEOUTS
    from greenware.view.asks import MAX_SIDE, MAX_VIEWS, MIN_SIDE
    from greenware.view.labelled import MAX_SHEET_PIXELS

    assert f"at most {MAX_VIEWS}" in said["picture_views"]
    assert f"from {MIN_SIDE} to {MAX_SIDE:,} pixels" in said["picture_size"] and f"{MAX_SHEET_PIXELS:,}" in said["picture_size"]
    assert "from 2 to 6" in said["levels"] and "at most 6" in said["value_slots"]
    assert all(f"{engine} {seconds:,} s" in said["engine_seconds"] for engine, seconds in TIMEOUTS.items())
    assert f"at most {MAX_DETAIL_IDS}" in said["discover_ids"]


ROUND = [("cylinder", lambda n: greenware.cylinder(0.1, 0.2, sides=n), "sides"),
         ("stem", lambda n: greenware.stem(0.3, 0.02, sides=n), "sides"),
         ("sphere", lambda n: greenware.sphere(0.1, rings=n, segments=3), "rings"),
         ("sphere", lambda n: greenware.sphere(0.1, segments=n, rings=2), "segments"),
         ("capsule", lambda n: greenware.capsule(0.1, 0.4, sides=n, rings=1), "sides"),
         ("revolve", lambda n: greenware.revolve([(0, 0), (0.1, 0), (0, 0.1)], sides=n), "sides")]


@pytest.mark.parametrize("kind, make, name", ROUND, ids=[f"{k}-{n}" for k, _, n in ROUND])
def test_every_round_part_holds_to_the_listed_sides(kind, make, name):
    """The capabilities answer says sides, rings or segments of one round part are at most round_sides: each round
    kind that takes them refuses one more, in the same words, and keeps the limit itself as a plain whole number."""
    most = LIMITS["round_sides"]
    with pytest.raises(ValueError, match=f"{kind} {name} must be a whole number from \\d+ to {most}"):
        make(most + 1)
    assert make(most).to_record()["params"][name] == most
    assert type(make(32).to_record()["params"][name]) is int


@pytest.mark.parametrize("kind", ["cylinder", "stem"])
def test_a_record_past_the_round_limit_is_refused_too(kind):
    """A parts record written by hand, not through the shape functions, is held to the same limit."""
    from greenware.record.schema import ShapeRecord

    params = {"radius": 0.1, "length": 0.2, "axis": "+z"} if kind == "cylinder" else {"length": 0.3, "radius": 0.02}
    ShapeRecord(kind=kind, params={**params, "sides": LIMITS["round_sides"]})
    with pytest.raises(ValueError, match=f"{kind} sides must be a whole number from 3 to {LIMITS['round_sides']}"):
        ShapeRecord(kind=kind, params={**params, "sides": LIMITS["round_sides"] + 1})


def test_the_capabilities_text_shows_the_limits_and_the_time(workspace):
    text = greenware.discover(capabilities=True).text()
    assert "\nlimits\n" in text and f"at most {TIMEOUT_S} s" in text and "at most 32 replacements" in text
    done = subprocess.run([sys.executable, "-m", "greenware", "discover", "--capabilities"], capture_output=True,
                          text=True, encoding="utf-8")
    assert done.returncode == 0 and f"at most {TIMEOUT_S} s" in done.stdout


def _timing_ok(timing: dict) -> None:
    assert list(timing) == STAGES, timing
    assert all(isinstance(v, (int, float)) and v >= 0 for v in timing.values()), timing
    assert timing["total"] >= max(v for k, v in timing.items() if k != "total")


def test_a_build_says_how_long_each_stage_took_on_every_route(workspace):
    sdk("init", path=".")
    answers = [route("build", program="programs/rifle.gw.py", out=f"out-{route.__name__}")
               for route in (sdk, cli, mcp)]
    for answer in answers:
        _timing_ok(answer["timing_s"])
    assert len(answers[0]["levels"]) > 1  # a far level was drawn and timed
    # The routes give the same answer but for the times (and the folder each was asked for).
    every_route("build", program="programs/rifle.gw.py")
    text = greenware.build(program="programs/rifle.gw.py").text()
    assert "\ntime       program " in text and " total " in text


def test_times_enter_no_fingerprint_recipe_revision_or_bundle_file(workspace):
    sdk("init", path=".")
    # The notes file the skills point a puzzled author to disturbs nothing Greenware keeps there.
    Path(".greenware/notes.md").write_text("built the crate twice\n", encoding="utf-8")
    first = sdk("build", program="programs/crate.gw.py")
    second = sdk("build", program="programs/crate.gw.py")
    for key in ("fingerprint", "source", "recipe_id", "output_id", "bundle_generation"):
        assert first[key] == second[key], key
    bundle = Path(first["bundle"])
    for path in [*bundle.rglob("*"), *Path(".greenware").rglob("*")]:
        if path.is_file() and path.suffix in (".json", ".gw.py", ".py", ""):
            assert b"timing_s" not in path.read_bytes(), path
    checked = sdk("check", bundle=first["bundle"])
    assert checked["ok"] and "timing_s" not in json.dumps(checked)
    edited = sdk("edit", program="programs/crate.gw.py", base=first["source"],
                 replacements=[{"old": "def build(p):", "new": "def build(p):  # edited"}])
    assert "error" not in edited, edited
    assert Path(".greenware/notes.md").read_text(encoding="utf-8") == "built the crate twice\n"


def test_the_times_digits_never_change_what_a_report_cuts(workspace):
    """The report is cut to its size on everything but the times, with a fixed allowance for them, so two answers
    that differ only in their times' digits leave out the same rows."""
    from greenware.ops.build import BuildResult

    built = greenware.build(program="programs/box.gw.py").model_dump(mode="json")
    long = [f"file_{i:03d}_" + "x" * 90 for i in range(400)]
    cuts = []
    for seconds in (0.0, 1.5, 99999.99):
        answer = BuildResult(**{**built, "files": list(long), "files_not_shown": 0,
                                "timing_s": {k: seconds for k in built["timing_s"]}}).within()
        cuts.append((answer.files_not_shown, answer.materials_not_shown, answer.size is None))
    assert cuts[0][0] > 0 and len(set(cuts)) == 1, cuts


def test_a_report_that_fits_is_never_marked_over_its_limit(workspace):
    """The rows cut are decided with the times at their longest, but `size`, which says the report could not be
    kept inside its limit, is set from the report as it is: a report a few characters under the limit, with
    nothing left to cut and short times, carries no size."""
    from greenware.measure.report import REPORT_CHARS, TIMING_CHARS
    from greenware.ops.build import BuildResult

    built = greenware.build(program="programs/box.gw.py").model_dump(mode="json")
    plain = {**built, "files": [], "materials": [], "timing_s": {k: 0.0 for k in built["timing_s"]}}
    base = len(BuildResult(**{**plain, "warnings": [""]}).model_dump_json())
    for short in (1, 10, TIMING_CHARS // 2):  # within the window where the longest times would not fit
        answer = BuildResult(**{**plain, "warnings": ["w" * (REPORT_CHARS - base - short)]}).within()
        assert len(answer.model_dump_json()) <= REPORT_CHARS and answer.size is None, (short, answer.size)
    over = BuildResult(**{**plain, "warnings": ["w" * (REPORT_CHARS - base + 5)]}).within()
    assert over.size == {"characters": len(over.model_dump_json()), "limit": REPORT_CHARS}


def test_an_edit_and_a_scene_build_say_their_times_too(workspace):
    sdk("init", path=".")
    built = sdk("build", program="programs/box.gw.py")
    text = Path("programs/box.gw.py").read_text(encoding="utf-8")
    old = next(line for line in text.splitlines() if "box(" in line)
    edited = sdk("edit", program="programs/box.gw.py", base=built["source"],
                 replacements=[{"old": old, "new": old + "  # edited"}])
    assert "error" not in edited, edited
    _timing_ok(edited["timing_s"])
    Path("programs/two.scene.gw.py").write_text(
        "from greenware import Scene\n\n\ndef build(p):\n    s = Scene('two')\n    box = s.asset('box.gw.py')\n"
        "    s.place(box)\n    s.place(box, at=(1, 0, 0))\n    return s\n", encoding="utf-8")
    scene = sdk("build", program="programs/two.scene.gw.py")
    assert "error" not in scene, scene
    assert list(scene["timing_s"]) == ["program", "assets", "writing", "total"]
    assert all(v >= 0 for v in scene["timing_s"].values())


def test_each_skill_and_the_guide_say_where_to_note_a_fault_in_greenware():
    for name in skill_names():
        body = read_skill(name)
        assert ".greenware/notes.md" in body and "tell the user" in body, name
    from greenware.ops.init import guide_text

    guide = guide_text([".agents/skills"], [("greenware-author-asset", "a new asset.")], "python")
    assert "`notes.md` in `.greenware/`" in guide


STOOL = '''from greenware import Asset, box, cylinder


def build(p):
    a = Asset("stool")
    a.material("oak", base_color=(0.5, 0.35, 0.2))
    a.part(box(0.4, 0.4, 0.04), group="seat", material="oak", at=(0, 0, 0.47))
    for x, y in ((-0.15, -0.15), (0.15, -0.15), (-0.15, 0.15), (0.15, 0.15)):
        a.part(cylinder(0.02, 0.45), group="legs", material="oak", at=(x, y, 0))
    return a
'''


def test_what_the_author_skill_says_each_parts_argument_takes(workspace):
    """The author skill: measure's gap takes a group that names one part, or a part id as a string; picture's parts
    take group names, drawing every part of each, and refuse a part id; sheet's parts take group names or part ids."""
    body = read_skill("greenware-author-asset")
    assert "`measure`'s `gap` takes two parts" in body and "`picture`'s `parts` take group names" in body
    assert "`sheet`'s `parts` take\n  group names or part ids" in body
    Path("programs/stool.gw.py").write_text(STOOL, encoding="utf-8")
    built = sdk("build", program="programs/stool.gw.py")
    assert "error" not in built, built
    bundle = built["bundle"]
    assert sdk("measure", bundle=bundle, gap=["seat", "legs"])["error"]["message"] == "'legs' names several parts"
    assert sdk("measure", bundle=bundle, gap=["0", "1"])["gap"]["parts"] == [0, 1]
    drawn = sdk("picture", bundle=bundle, kind="parts", parts=["legs"], device="cpu")
    assert "error" not in drawn and all(Path(p).is_file() for p in drawn["pictures"]), drawn
    assert sdk("picture", bundle=bundle, kind="parts", parts=["1"], device="cpu")["error"]["code"] == "BAD_ARGUMENT"
    for parts in (["legs"], ["1"]):
        sheet = sdk("sheet", bundle=bundle, sides=["front"], parts=parts, device="cpu")
        assert "error" not in sheet, (parts, sheet)
