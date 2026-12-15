"""Inspection accepts the bundle folder that build, save and history already name."""
from pathlib import Path

import greenware
import pytest

from helpers.three_ways import sdk, three_ways
from test_save import tree
from test_scene_collection import courtyard


def test_folder_uses_the_exact_study_without_executing_or_touching_it(workspace):
    Path(".greenware").mkdir(exist_ok=True)
    Path(".greenware/workspace.json").write_text('{"greenware":"workspace-1","name":"desk"}')
    entry = "programs/box.gw.py"
    first = greenware.build(entry, params={"width": .7}, merge="group")
    greenware.build(entry, params={"width": .83}, out="other")
    root = Path(first.bundle).rename("inbox")
    (root / "decoy.gw.py").write_text("raise RuntimeError('not the entry point')")
    before = tree(root)
    answer = three_ways("source", program="inbox", params=True, find="def build")
    assert answer == sdk("source", program="inbox/box.gw.py", params=True, find="def build")
    assert answer["program"] == "inbox/box.gw.py"
    assert answer["source"] == first.source and answer["merge"] == "group"
    assert {p["name"]: p["value"] for p in answer["params"]}["width"] == .7
    assert answer["matches"] == 1 and tree(root) == before
    assert sdk("build", program="inbox")["error"]["code"] == "NO_PROGRAM"


def test_scene_folder_returns_the_layout_program_and_game_copy_names_the_missing_source(courtyard):
    result = three_ways("source", program=courtyard["bundle"], params=True)
    assert result == sdk("source", program="out/square/square.scene.gw.py", params=True)
    assert result["source"] == courtyard["source"]
    assert result["program"] == "out/square/square.scene.gw.py"
    game = sdk("export", bundle=courtyard["bundle"], out="game", runtime=True)
    assert sdk("source", program=game["bundle"], params=True)["error"]["code"] == "RUNTIME_ONLY"


@pytest.mark.parametrize("problem", ["ambiguous", "stale", "runtime", "no bundle"])
def test_no_fallback_to_the_first_program_or_a_newer_build(workspace, problem):
    entry = "programs/box.gw.py"
    built = greenware.build(entry, params={"width": .7})
    root = Path(built.bundle)
    if problem == "ambiguous":
        (root / "decoy.gw.json").write_text("{}")
    elif problem == "stale":
        (root / "box.gw.py").write_text("raise RuntimeError('never execute this')")
    elif problem == "runtime":
        root = Path(sdk("export", bundle=built.bundle, out="game", runtime=True)["bundle"])
        (root / "box.gw.py").write_text("raise RuntimeError('stray file')")
    else:
        root = Path("programs")
    before = tree(root)
    refusal = sdk("source", program=str(root), params=True)["error"]
    assert refusal["code"] == {"ambiguous": "NO_BUNDLE", "stale": "BAD_BUNDLE",
                               "runtime": "RUNTIME_ONLY", "no bundle": "NO_PROGRAM"}[problem]
    assert tree(root) == before


@pytest.mark.parametrize("scene", [False, True])
def test_source_does_not_recover_or_change_an_interrupted_publication(courtyard, scene):
    root = Path(courtyard["bundle"] if scene else greenware.build("programs/racks/seat.gw.py").bundle)
    journal = root.parent / f".{root.name}.greenware-publish"
    journal.mkdir()
    (journal / "previous.json").write_text('{"schema":"publish-2","backup":[]}')
    before = tree(root), tree(journal)
    for option in ("params", "history"):
        result = three_ways("source", program=root.as_posix(), **{option: True})
        assert result["error"]["code"] == "BUNDLE_RECOVERY_REQUIRED"
        assert (tree(root), tree(journal)) == before
    greenware.measure(bundle=root.as_posix())
    assert not journal.exists()


def test_scene_history_never_recovers_a_placed_assets_journal(courtyard):
    from greenware.bundle.storage import _journal

    scene = Path(courtyard["bundle"])
    asset = next((scene / "assets").glob("*/seat.gw.json")).parent
    journal = _journal(asset)
    journal.mkdir()
    (journal / "previous.json").write_text('{"schema":"publish-2","backup":[]}')
    before = tree(scene)
    answer = three_ways("source", program=scene.as_posix(), history=True)
    assert answer["error"]["code"] == "BUNDLE_RECOVERY_REQUIRED"
    assert tree(scene) == before
    greenware.measure(bundle=scene.as_posix())
    assert not journal.exists()
    assert sdk("source", program=scene.as_posix(), history=True)["history"]
