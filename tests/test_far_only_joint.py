"""MS-10 (a proposal): a part that moves on a joint must be drawn at full detail. A hinged stand-in shown only from
far level 2 (the first dogfood check's pump) built, then failed `matrix` in the engines, because the part has no
geometry at level 0 for its joint to move. build now refuses it, before anything is drawn, on all three routes."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from helpers import three_ways as tw

FIXTURE = Path(__file__).parent / "fixtures" / "far_only_joint" / "pump.gw.py"
JOINT = '\n           moves=hinge("y", (-30, 30)), key="handle")'
NO_JOINT = ' key="handle")'
FAR_ONLY = "standin=show_from(2)"

CODE = "JOINT_NOT_AT_FULL_DETAIL"
MESSAGE = ("part 3 (group standin, key handle) moves on a joint but has no geometry at full detail: it appears only "
           "at far level 2")
STEP = ("hang the far stand-in under a part that is there at every level: give part() on= that part, and leave "
        "moves= off the stand-in so it rides with the part it hangs under")


def program(folder: Path, text: str) -> str:
    path = folder / "pump.gw.py"
    path.write_text(text, encoding="utf-8")
    return str(path)


def text(*, joint: bool = True, far_only: bool = True) -> str:
    """The fixture's program: as it is, or with its stand-in's joint left off, or drawn at every level."""
    source = FIXTURE.read_text(encoding="utf-8")
    assert JOINT in source and FAR_ONLY in source
    if not joint:
        source = source.replace(JOINT, NO_JOINT)
    if not far_only:
        source = source.replace(", " + FAR_ONLY, "")
    return source


def files(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_the_pumps_hinged_stand_in_is_refused_with_the_step_on_every_route(here):
    path = program(here, text())
    result = tw.every_route("build", program=path, out="out")
    assert result["error"] == {"code": CODE, "message": MESSAGE, "next": STEP}, result


def test_the_refusal_draws_and_writes_nothing(here):
    # A good bundle of the same asset is there first; the refused build leaves it as it was and makes no failed folder.
    good = tw.sdk("build", program=program(here, text(joint=False)), out="out")
    assert "error" not in good, good
    before = files(here / "out")
    assert before
    for route in (tw.sdk, tw.cli, tw.mcp):
        refused = route("build", program=program(here, text()), out="out")
        assert refused["error"]["code"] == CODE, refused
        assert files(here / "out") == before
        assert not (here / "out" / "pump.failed").exists()


def test_a_refusal_with_nothing_built_before_it_writes_no_folder(here):
    tw.sdk("build", program=program(here, text()), out="out")
    assert not (here / "out").exists()


def test_the_step_followed_builds(here):
    built = tw.every_route("build", program=program(here, text(joint=False)), out="out")
    assert "error" not in built, built
    assert (here / "out" / "pump" / "pump.glb").is_file()


def test_a_part_that_moves_and_is_there_at_every_level_still_builds(here):
    built = tw.sdk("build", program=program(here, text(far_only=False)), out="out")
    assert "error" not in built, built


def test_a_part_that_moves_at_full_detail_and_goes_at_a_far_level_still_builds(here):
    source = text().replace(FAR_ONLY, "standin=drop(2)")
    built = tw.sdk("build", program=program(here, source), out="out")
    assert "error" not in built, built


def test_a_far_only_part_with_no_joint_still_builds(here):
    built = tw.sdk("build", program=program(here, text(joint=False)), out="out")
    assert "error" not in built, built


def test_a_joint_on_a_child_of_the_far_only_stand_in_is_refused_naming_the_child(here):
    source = text(joint=False).replace("    a.part(box(0.6, 0.06, 0.06)", "    stand = a.part(box(0.6, 0.06, 0.06)").replace(
        "    a.levels(", '    a.part(box(0.1, 0.1, 0.1), group="knob", material="iron", on=stand,\n'
                         '           moves=hinge("z", (-10, 10)))\n    a.levels(')
    refused = tw.sdk("build", program=program(here, source), out="out")
    assert refused["error"]["code"] == CODE, refused
    assert refused["error"]["message"].startswith("part 4 (group knob) moves on a joint"), refused
