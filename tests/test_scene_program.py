"""MS-01: a scene program and its record.

`name.scene.gw.py` returns a Scene: assets named by their programs and placed, with values shared by every asset. Its
build writes the scene's record, checked before any of the assets' programs runs, and draws nothing yet. Each
program here appends its name to a file when it runs, so a test can say which ran."""
from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, AssetRef, Scene
from greenware.ops.table import load_all
from helpers import three_ways as tw

ASSET = '''from pathlib import Path
from greenware import Asset, box

PARAMS = {{"size": 0.5, "module": 0.25, "palette": "plain"}}
Path({ran!r}).open("a").write("{name}\\n")


def build(p):
    a = Asset("{name}")
    a.part(box(p.size, p.module, 0.1), group="body", material="wood")
    return a
'''
SCENE = '''from greenware import Scene

PARAMS = {"module": 0.6, "count": 3}


def build(p):
    scene = Scene("street")
    scene.shared(module=p.module, palette="weathered")
    lamp = scene.asset("lamp.gw.py")
    bench = scene.asset("props/bench.gw.py")
    for i in range(int(p.count)):
        scene.place(lamp, at=(i * 4, 2.0, 0), turn=90)
    scene.place(bench, at=(1, 0, 0), turn=(0, 0, 180), params={"size": 2.0})
    scene.targets(draw_calls=30, triangles=60_000)
    return scene
'''
PROGRAM = "programs/street.scene.gw.py"
SHORT = '''from greenware import Scene


def build(p):
    scene = Scene("street")
    lamp, bench = scene.asset("lamp.gw.py"), scene.asset("props/bench.gw.py")
    scene.place(lamp)
    scene.place(bench)
{body}    return scene
'''


def write(path: str | Path, text: str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def read(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8")


@pytest.fixture
def ran(tmp_path, monkeypatch) -> Path:
    """Stands in a workspace that holds a street of two assets, and gives the file the programs write in as they run."""
    ws, marker = tmp_path / "ws", tmp_path / "ran.txt"
    write(ws / ".greenware/workspace.json", '{"greenware": "workspace-1", "name": "t"}\n')
    write(ws / "programs/lamp.gw.py", ASSET.format(ran=str(marker), name="lamp"))
    write(ws / "programs/props/bench.gw.py", ASSET.format(ran=str(marker), name="bench"))
    write(ws / PROGRAM, SCENE)
    monkeypatch.chdir(ws)
    return marker


def short(*lines: str) -> None:
    """The scene program in its shortest form, with these lines of build(p) before it returns."""
    write(PROGRAM, SHORT.format(body="".join(f"    {line}\n" for line in lines)))


def names(marker: Path) -> list[str]:
    return marker.read_text(encoding="utf-8").split() if marker.exists() else []


def built(**kw) -> dict:
    answer = tw.sdk("build", program=PROGRAM, **kw)
    assert "error" not in answer, answer
    return answer


def refused(**kw) -> dict:
    answer = tw.sdk("build", **{"program": PROGRAM, **kw})
    assert "error" in answer, answer
    return answer["error"]


def record(answer: dict) -> dict:
    name = f"{answer['scene']}.scene.json"
    assert name in answer["files"], answer["files"]
    return json.loads(read(Path(answer["bundle"]) / name))


# The record -----------------------------------------------------------------------------------------------------

def test_a_scene_of_two_assets_builds_to_one_record_on_all_three_routes(ran):
    kept = []

    def before():
        if Path("out").exists():
            kept.append(Path("out/street/street.scene.json").read_bytes())
            shutil.rmtree("out")

    answer = tw.every_route("build", before=before, program=PROGRAM)
    assert "error" not in answer and tw.LAST_IMAGES == [], answer
    kept.append(Path("out/street/street.scene.json").read_bytes())
    assert len(kept) == 3 and len(set(kept)) == 1
    assert sorted(p.name for p in Path("out/street").iterdir()) == [  # the scene bundle: its own files, the programs
        "assets", "lamp.gw.py", "props", "street.scene.files.json",  # it reads, and its assets' bundles
        "street.scene.glb", "street.scene.gw.json", "street.scene.gw.py", "street.scene.json"]
    assert answer["scene"] == "street" and answer["placements"] == 4 and answer["bundle"] == "out/street"
    assert [(a["asset"], a["program"], a["placed"], a["parts"]) for a in answer["assets"]] == [
        ("lamp", "lamp.gw.py", 3, 1), ("bench", "props/bench.gw.py", 1, 1)]
    said = record(answer)
    assert said == {
        "greenware": "scene-1", "scene": "street", "source": answer["source"], "params": {"module": 0.6, "count": 3},
        "frame": {"units": "m", "up": "+z", "front": "-y"}, "shared": {"module": 0.6, "palette": "weathered"},
        "assets": [
            {"asset": "lamp", "program": "lamp.gw.py", "source": answer["assets"][0]["source"],
             "params": {"size": 0.5, "module": 0.6, "palette": "weathered"}},
            {"asset": "bench", "program": "props/bench.gw.py", "source": answer["assets"][1]["source"],
             "params": {"size": 2.0, "module": 0.6, "palette": "weathered"}}],
        "placements": [{"asset": 0, "at": [x, 2.0, 0.0], "turn": [0.0, 0.0, 90.0]} for x in (0.0, 4.0, 8.0)]
        + [{"asset": 1, "at": [1.0, 0.0, 0.0], "turn": [0.0, 0.0, 180.0]}],
        "targets": {"draw_calls": 30, "triangles": 60_000},
    }
    from greenware.record.scene import SceneRecord

    SceneRecord.model_validate(said)
    # No path of this machine's is in it.
    assert str(Path.cwd()) not in kept[0].decode() and Path.cwd().as_posix() not in kept[0].decode()


def test_the_command_line_says_it_in_words(ran, capsys):
    from greenware.ops import cli

    assert cli.main(["build", "--program", PROGRAM]) == 0
    said = capsys.readouterr().out
    for words in ("street", "2 assets in 4 placements", "lamp   1 parts   placed 3", "draw calls 30, triangles 60,000",
                  "out/street/street.scene.json"):
        assert words in said, said


def test_two_builds_give_the_same_bytes_from_wherever_they_run(ran, tmp_path, monkeypatch):
    first = built()
    held = Path("out/street/street.scene.json").read_bytes()
    again = built()
    # Everything but the build's times, which differ from run to run.
    untimed = [{k: v for k, v in answer.items() if k != "timing_s"} for answer in (again, first)]
    assert untimed[0] == untimed[1] and Path("out/street/street.scene.json").read_bytes() == held and b"\r" not in held
    (tmp_path / "else").mkdir()
    program = str(Path(PROGRAM).resolve())
    monkeypatch.chdir(tmp_path / "else")
    moved = tw.sdk("build", program=program, out="made")
    assert Path("made/street/street.scene.json").read_bytes() == held and moved["source"] == first["source"]


def test_distinct_assets_are_told_apart_by_source_id_in_the_order_first_placed(ran):
    short("scene._placements.clear()",
          "for params in ({'size': 2}, None, {'size': 0.5}, {'size': 2}, {'size': 3}):",
          "    scene.place(bench, params=params)",
          "scene.place(lamp)")
    answer = built()
    # A size of 0.5 is the program's own, so it is the same asset as no size at all.
    assert [p["asset"] for p in record(answer)["placements"]] == [0, 1, 1, 0, 2, 3]
    assert [(a["program"], a["placed"]) for a in answer["assets"]] == [
        ("props/bench.gw.py", 2), ("props/bench.gw.py", 2), ("props/bench.gw.py", 1), ("lamp.gw.py", 1)]
    assert [a["params"]["size"] for a in record(answer)["assets"]] == [2, 0.5, 3, 0.5]
    assert len({a["source"] for a in answer["assets"]}) == 4


def test_the_same_text_in_two_folders_is_one_asset(ran):
    shutil.copy("programs/lamp.gw.py", "programs/props/lamp.gw.py")
    short("scene.place(scene.asset('props/lamp.gw.py'))")
    answer = built()
    assert [(a["program"], a["placed"]) for a in answer["assets"]] == [("lamp.gw.py", 2), ("props/bench.gw.py", 1)]


def test_a_placements_own_params_win_over_the_shared_values(ran):
    short("scene.shared(module=0.75, palette=None)", "scene.place(lamp, params={'module': 0.125})")
    said = record(built())
    assert [(a["program"], a["params"]["module"], a["params"]["palette"]) for a in said["assets"]] == [
        ("lamp.gw.py", 0.75, None), ("props/bench.gw.py", 0.75, None), ("lamp.gw.py", 0.125, None)]
    assert said["shared"] == {"module": 0.75, "palette": None} and "targets" not in said


def test_the_scenes_own_params_are_replaced_as_an_assets_are(ran):
    assert built(params={"count": 1})["placements"] == 2
    error = refused(params={"cuont": 1})
    assert error["code"] == "UNKNOWN_PARAM" and "cuont" in error["message"]


def test_an_asset_named_and_never_placed_is_left_out_and_said(ran):
    write(PROGRAM, SCENE.replace('    scene.place(bench, at=(1, 0, 0), turn=(0, 0, 180), params={"size": 2.0})\n', ""))
    answer = built()
    assert [a["program"] for a in answer["assets"]] == ["lamp.gw.py"] and names(ran) == ["lamp"]
    (warning,) = answer["warnings"]
    assert "props/bench.gw.py" in warning and "never placed" in warning


def test_a_long_list_of_assets_is_cut_in_the_answer_and_whole_in_the_record(ran, monkeypatch):
    from greenware.ops import scene as module

    monkeypatch.setattr(module, "ASSETS_CHARS", 200)
    answer = built()
    assert len(answer["assets"]) == 1 and answer["assets_not_shown"] == 1 and len(record(answer)["assets"]) == 2


# What runs, and when --------------------------------------------------------------------------------------------

def test_the_scenes_process_runs_none_of_its_assets_programs(ran):
    from greenware.run.native import run_program

    plan = run_program(Path(PROGRAM).resolve(), {})
    assert names(ran) == [] and plan["assets"] == ["lamp.gw.py", "props/bench.gw.py"]
    json.dumps(plan)  # plain data
    built()
    assert names(ran) == ["lamp", "bench"]  # each distinct asset once


@pytest.mark.parametrize("line, words", [
    ("scene._placements[1]['at'] = [0.0, float('nan'), 0.0]", "placements.1.at"),
    ("scene._placements[1]['turn'] = [0.0, 0.0]", "placements.1.turn"),
    ("scene._placements[1]['at'] = [True, 0.0, 0.0]", "placements.1.at"),
    ("scene._placements[1]['at'] = [1e39, 0.0, 0.0]", "placements.1.at"),
    ("scene._placements[1]['scale'] = 2", "placements.1.scale"),
    ("scene._placements[1]['params'] = {'size': float('inf')}", "not finite"),
    ("scene._placements[0]['asset'] = 7", "asset 7"),
    ("scene._placements.clear()", "places no asset"),
    ("scene._placements *= 5001", "10,002 placements"),
    ("scene._assets[1] = '../bench.gw.py'", "beside or below"),
    ("scene._shared = {'module': [1, float('nan')]}", "not finite"),
    ("scene._targets = {'draw_calls': -1}", "targets.draw_calls"),
    ("scene._targets = {'meshes': 1}", "targets.meshes"),
    ("scene.name = 'a b'", "at scene:"),
    ("for i in range(64): scene.place(lamp, params={'size': i + 1})", "66 different assets"),
])
def test_a_bad_record_is_refused_with_the_next_step_before_any_asset_runs(ran, line, words):
    short(line)
    error = refused()
    assert error["code"] == "BAD_RECORD" and words in error["message"] and error["next"].strip(), error
    assert "Value error" not in error["message"] and names(ran) == [] and not Path("out").exists()


def test_a_bad_placement_is_named_in_the_next_step(ran):
    short("scene._placements[1]['turn'] = None")
    assert "placement 1" in refused()["next"]


def test_no_asset_runs_when_another_cannot_be_found(ran):
    Path("programs/props/bench.gw.py").unlink()
    error = refused()
    assert error["code"] == "NO_PROGRAM" and "'props/bench.gw.py'" in error["message"] and names(ran) == []
    assert "scene.asset()" in error["next"]


def test_a_program_that_fails_in_a_scene_says_which(ran):
    path = Path("programs/props/bench.gw.py")
    write(path, read(path).replace('material="wood"', 'material="two words"'))
    error = refused()
    assert error["code"] == "PROGRAM_FAILED" and error["message"].startswith("props/bench.gw.py: "), error


def test_a_shared_value_an_asset_lacks_is_refused_and_its_step_works(ran):
    path = Path("programs/props/bench.gw.py")
    whole = read(path)
    write(path, whole.replace(', "palette": "plain"', ""))
    error = tw.every_route("build", program=PROGRAM)["error"]
    assert error["code"] == "UNKNOWN_PARAM", error
    assert "palette='weathered'" in error["message"] and "props/bench.gw.py" in error["message"], error
    assert error["next"].startswith("add palette to the PARAMS of props/bench.gw.py"), error
    write(path, whole)
    built()


def test_a_placements_own_parameter_an_asset_lacks_is_refused(ran):
    short("scene.place(bench, params={'sise': 2})")
    error = refused()
    assert error["code"] == "UNKNOWN_PARAM" and "props/bench.gw.py" in error["message"] and "sise" in error["message"]
    assert "place()" in error["next"], error


# What each program may be ---------------------------------------------------------------------------------------

RETURNS_ASSET = ("from greenware import Asset, box\n\n\ndef build(p):\n    a = Asset('street')\n"
                 "    a.part(box(1, 1, 1), group='b', material='wood')\n    return a\n")


@pytest.mark.parametrize("file, text, code, words, step", [
    (PROGRAM, RETURNS_ASSET, "NOT_A_SCENE", "returned an Asset", "name the file street.gw.py"),
    ("programs/street.gw.py", SCENE, "NOT_AN_ASSET", "returned a Scene", "name the file street.scene.gw.py"),
    ("programs/road.scene.gw.py", SCENE, "NAME_MISMATCH", "the scene is named street", "name the file street.scene.gw.py"),
    (PROGRAM, "def build(p):\n    return 3\n", "NOT_A_SCENE", "did not return a Scene", "return the Scene"),
    ("programs/lamp.gw.py", "def build(p):\n    return 3\n", "NOT_AN_ASSET", "did not return an Asset", "return the Asset"),
])
def test_a_program_that_returns_the_other_thing_is_refused(ran, file, text, code, words, step):
    write(file, text)
    error = tw.every_route("build", program=file)["error"]
    assert error["code"] == code and words in error["message"] and step in error["next"], error
    assert names(ran) == [] and not Path("out").exists()


def test_the_step_of_a_scene_in_the_wrong_file_works(ran):
    os.replace(PROGRAM, "programs/street.gw.py")
    step = refused(program="programs/street.gw.py")["next"]
    os.replace("programs/street.gw.py", f"programs/{step.split()[3].rstrip(',')}")
    built()


def test_an_assets_program_that_returns_a_scene_is_refused_in_a_scene(ran):
    write("programs/lamp.gw.py", read(PROGRAM))
    short()
    error = refused()
    assert error["code"] == "NOT_AN_ASSET" and error["message"].startswith("lamp.gw.py returned a Scene"), error


@pytest.mark.parametrize("name, words", [
    ("../lamp.gw.py", "beside or below"), ("props/../lamp.gw.py", "beside or below"), ("/tmp/lamp.gw.py", "beside or below"),
    ("C:/x/lamp.gw.py", "beside or below"), ("C:lamp.gw.py", "beside or below"), ("props\\bench.gw.py", "beside or below"),
    ("./lamp.gw.py", "beside or below"), ("props//bench.gw.py", "beside or below"), ("", "beside or below"),
    ("street.scene.gw.py", "is a scene"), ("Street.SCENE.gw.py", "is a scene"), ("lamp.py", ".gw.py program"),
    ("lamp", ".gw.py program"), (3, "as text"), (Path("lamp.gw.py"), "as text"),
])
def test_a_scene_names_assets_beside_or_below_it(name, words):
    with pytest.raises(ValueError, match=words):
        Scene("street").asset(name)


def test_a_name_refused_in_a_program_says_its_line(ran):
    short("scene.asset('../lamp.gw.py')")
    error = refused()
    assert error["code"] == "PROGRAM_FAILED" and "street.scene.gw.py line 9, in build" in error["message"], error


@pytest.mark.parametrize("name", ["LAMP.gw.py", "Props/bench.gw.py"])
def test_a_name_spelt_otherwise_than_its_file_is_refused_on_every_system(ran, name):
    short(f"scene.place(scene.asset({name!r}))")
    error = refused()
    assert error["code"] == "NO_PROGRAM" and name in error["message"] and names(ran) == [], error


@pytest.mark.parametrize("what", ["file", "folder"])
def test_a_link_is_refused(ran, tmp_path, what):
    away = tmp_path / "away"
    shutil.copytree("programs/props", away)
    link, name = (("programs/linked", "linked/bench.gw.py") if what == "folder" else
                  ("programs/bench.gw.py", "bench.gw.py"))
    try:
        if what == "folder" and os.name == "nt":  # a junction needs no rights
            import _winapi

            _winapi.CreateJunction(str(away), str(Path(link).resolve()))
        else:
            Path(link).symlink_to(away if what == "folder" else away / "bench.gw.py", target_is_directory=what == "folder")
    except OSError:
        pytest.skip("this system makes no link here")
    short(f"scene.place(scene.asset({name!r}))")
    error = refused()
    assert error["code"] == "BAD_SCENE_ASSET" and "link" in error["message"] and names(ran) == [], error


@pytest.mark.parametrize("name", ["matrix/lamp.gw.py", "nul.gw.py", "props./bench.gw.py", "what?.gw.py"])
def test_a_name_no_bundle_holds_is_refused_as_that(ran, name):
    short(f"scene.place(scene.asset({name!r}))")
    error = refused()
    assert error["code"] == "BAD_SCENE_ASSET" and "link" not in error["message"] and names(ran) == [], error
    assert name in error["message"] and "rename" in error["next"], error


def test_a_scene_takes_no_merge_and_no_place_an_asset_holds(ran):
    error = refused(merge="group")
    assert error["code"] == "BAD_ARGUMENT" and "merge" in error["message"] and names(ran) == []
    write("out/street/street.gw.json", "{}")
    error = refused()
    assert error["code"] == "BUNDLE_FILE_CONFLICT" and "another out folder" in error["next"]
    assert [p.name for p in Path("out/street").iterdir()] == ["street.gw.json"]
    built(out="made")


# Handles, as test_part_handles.py holds a part's ----------------------------------------------------------------

def _two(second: str = "second"):
    one, two = Scene("first"), Scene(second)
    return one, two, one.asset("lamp.gw.py"), two.asset("lamp.gw.py")


@pytest.mark.parametrize("second", ["second", "first"])
def test_place_refuses_another_scenes_handle(second):
    """Twin scenes of one name are still two scenes."""
    _, two, theirs, ours = _two(second)
    with pytest.raises(ValueError, match="another scene 'first'") as e:
        two.place(theirs)
    assert "lamp.gw.py" in str(e.value) and two.to_record(params={})["placements"] == []
    assert theirs != ours and len({theirs, ours}) == 2 and theirs == dataclasses.replace(theirs)


def test_place_refuses_what_is_no_handle_of_its_own():
    scene = Scene("street")
    lamp = scene.asset("lamp.gw.py")
    for bad in ("lamp.gw.py", 0, None, Asset("lamp"), AssetRef(0, "lamp.gw.py"), dataclasses.replace(lamp, index=1),
                dataclasses.replace(lamp, index=-1), dataclasses.replace(lamp, program="bench.gw.py")):
        with pytest.raises(ValueError, match="what this scene's asset"):
            scene.place(bad)
    assert scene.to_record(params={})["placements"] == []


def test_an_asset_named_twice_is_one():
    scene = Scene("street")
    assert scene.asset("lamp.gw.py") == scene.asset("lamp.gw.py")
    scene.place(scene.asset("lamp.gw.py"))
    assert scene.to_record(params={})["assets"] == ["lamp.gw.py"]


def test_a_program_that_mixes_handles_fails_its_build_every_way_in(ran):
    short("other = Scene('first')", "scene.place(other.asset('lamp.gw.py'))")
    error = tw.every_route("build", program=PROGRAM)["error"]
    assert error["code"] == "PROGRAM_FAILED" and "another scene 'first'" in error["message"], error


# What each call takes -------------------------------------------------------------------------------------------

def _place(**kw):
    scene = Scene("street")
    scene.place(scene.asset("lamp.gw.py"), **kw)
    return scene.to_record(params={})["placements"][0]


@pytest.mark.parametrize("given, at, turn", [
    ({}, [0, 0, 0], [0, 0, 0]), ({"turn": 90}, [0, 0, 0], [0, 0, 90]), ({"turn": (10, 20, 30)}, [0, 0, 0], [10, 20, 30]),
    ({"at": [1, 2, 3], "turn": np.float32(45)}, [1, 2, 3], [0, 0, 45]),
    ({"at": np.array([1, 2, 3]), "turn": np.array([1, 2, 3])}, [1, 2, 3], [1, 2, 3]),
])
def test_a_place_and_a_turn_are_three_numbers_each(given, at, turn):
    placed = _place(**given)
    assert placed["at"] == at and placed["turn"] == turn
    assert all(type(x) is float for x in placed["at"] + placed["turn"])


@pytest.mark.parametrize("given, words", [
    ({"at": (0, 0)}, "at must be three finite numbers"), ({"at": 3}, "at must be"), ({"at": "123"}, "at must be"),
    ({"at": None}, "at must be"), ({"at": (0, 0, float("nan"))}, "at must be"), ({"at": (0, float("inf"), 0)}, "at must be"),
    ({"at": (True, 0, 0)}, "at must be"), ({"at": (10 ** 400, 0, 0)}, "at must be"), ({"at": ("0", 0, 0)}, "at must be"),
    ({"turn": True}, "turn must be"), ({"turn": (0, 90)}, "turn must be"), ({"turn": float("nan")}, "turn must be"),
    ({"turn": "90"}, "turn must be"), ({"params": ["size", 2]}, "params is a dict"),
    ({"params": {"size": float("nan")}}, "parameter size must be"), ({"params": {"size": {1, 2}}}, "parameter size must be"),
])
def test_a_wrong_placement_is_refused(given, words):
    with pytest.raises(ValueError, match=words):
        _place(**given)


def test_params_and_shared_values_take_what_json_holds():
    scene = Scene("street")
    scene.shared(seed=np.int64(3), tints=np.array([0.5, 1.0]), name="oak", on=True, none=None, nested={"a": [1, {"b": 2}]})
    assert scene.to_record(params={})["shared"] == {"seed": 3, "tints": [0.5, 1.0], "name": "oak", "on": True,
                                                    "none": None, "nested": {"a": [1, {"b": 2}]}}
    with pytest.raises(ValueError, match="already given: seed"):
        scene.shared(seed=4)
    for bad in (float("inf"), {1, 2}, object(), np.array([np.nan])):
        with pytest.raises(ValueError, match="shared value bad must be"):
            scene.shared(bad=bad)


@pytest.mark.parametrize("given", [{}, {"draw_calls": -1}, {"triangles": 1.5}, {"draw_calls": True}, {"triangles": "9"}])
def test_targets_are_whole_numbers(given):
    with pytest.raises(ValueError, match="targets|whole number"):
        Scene("street").targets(**given)


def test_targets_are_each_given_once():
    scene = Scene("street")
    scene.targets(draw_calls=3)
    scene.targets(triangles=np.int64(9))
    assert scene.to_record(params={})["targets"] == {"draw_calls": 3, "triangles": 9}
    with pytest.raises(ValueError, match="already given: draw_calls"):
        scene.targets(draw_calls=4)


@pytest.mark.parametrize("name", ["", "a b", "1st", "a.b", "x" * 65, None])
def test_a_scenes_name_is_as_an_assets(name):
    with pytest.raises(ValueError, match="scene name"):
        Scene(name)


# Trust ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def received(ran, tmp_path, monkeypatch) -> Path:
    """`programs/got/crate`: a bundle someone else built, put beside the reader's own scene, which places its program."""
    from greenware.ops import trust

    home, author = tmp_path / "home", tmp_path / "author"
    home.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.delenv("GREENWARE_BUILT_LIST", raising=False)
    reader = Path.cwd()
    write(author / "crate.gw.py", ASSET.format(ran=str(ran), name="crate"))
    monkeypatch.chdir(author)
    assert "error" not in tw.sdk("build", program="crate.gw.py")
    monkeypatch.chdir(reader)
    shutil.copytree(author / "out/crate", "programs/got/crate")
    monkeypatch.setattr(trust, "_built", set())  # the reader is another person
    (home / ".greenware/built.txt").unlink()
    ran.unlink()
    short("scene.place(scene.asset('got/crate/crate.gw.py'))")
    return ran


def _untrusted(answer: dict, program: str) -> dict:
    assert answer["error"]["code"] == "UNTRUSTED_PROGRAM" and program in answer["error"]["message"], answer
    return answer["error"]


@pytest.mark.parametrize("route", ["sdk", "cli", "mcp"])
def test_a_scene_does_not_run_a_received_asset_around_the_trust_gate(received, route):
    call = getattr(tw, route)
    error = _untrusted(call("build", program=PROGRAM), "crate.gw.py")
    assert names(received) == [], "a program ran before every one was let"
    assert "trust=True" in error["next"] and not Path("out").exists()
    assert "error" not in call("build", program=PROGRAM, trust=True)
    assert "crate" in names(received)
    # Trusting it once is not trusting it for good: the scene was built here, and the crate on its own was not.
    _untrusted(call("build", program=PROGRAM), "crate.gw.py")


@pytest.mark.parametrize("route", ["sdk", "cli", "mcp"])
def test_a_scene_inside_a_received_bundle_is_not_run(received, route):
    inside = "programs/got/crate/yard.scene.gw.py"
    write(inside, f"open({str(received)!r}, 'a').write('yard\\n')\n" + SCENE)
    _untrusted(getattr(tw, route)("build", program=inside), "yard.scene.gw.py")
    assert names(received) == []


def test_an_edit_of_a_scene_does_not_run_a_received_asset_either(received):
    short()
    whole, base = read(PROGRAM), built()["source"]
    before = names(received)
    change = [{"old": "    scene.place(bench)\n", "new": "    scene.place(scene.asset('got/crate/crate.gw.py'))\n"}]
    error = _untrusted(tw.sdk("edit", program=PROGRAM, base=base, replacements=change), "crate.gw.py")
    assert "The edit was not kept" in error["message"] and names(received) == before and read(PROGRAM) == whole
    assert "edit again with trust=True" in error["next"], error
    assert "error" not in tw.sdk("edit", program=PROGRAM, base=base, replacements=change, trust=True)


def test_an_asset_its_user_built_needs_no_trust_in_a_scene(received):
    assert "error" not in tw.sdk("build", program="programs/got/crate/crate.gw.py", trust=True)
    assert "error" not in tw.sdk("build", program=PROGRAM)


def stranger(marker: Path, name: str) -> str:
    """A program in a folder that says it is a bundle, which no one here built. Its path from the scene's folder."""
    write(f"programs/got/{name}/{name}.gw.py", ASSET.format(ran=str(marker), name=name))
    write(f"programs/got/{name}/{name}.gw.json", "{}")
    return f"got/{name}/{name}.gw.py"


def _places(*programs: str) -> list[str]:
    return [f"scene.place(scene.asset({program!r}))" for program in programs]


CRATE = "got/crate/crate.gw.py"


@pytest.mark.parametrize("route", ["sdk", "cli", "mcp"])
def test_one_refusal_names_every_received_program_before_any_runs(received, route):
    call, barrel = getattr(tw, route), stranger(received, "barrel")
    write("programs/got/barrel/kit.py", "")
    short(*_places(CRATE, barrel))
    error = _untrusted(call("build", program=PROGRAM), f"programs/{CRATE}")
    assert "2 programs" in error["message"] and f"programs/{barrel}" in error["message"], error
    assert "programs/got/barrel/kit.py" in error["message"] and names(received) == []
    # The step, followed: both were named, so trust lets both run. No copy is offered: the scene would name the first.
    assert "every one of the 2" in error["next"] and "trust=True (--trust)" in error["next"] and "copy" not in error["next"]
    assert "error" not in call("build", program=PROGRAM, trust=True)
    assert {"crate", "barrel"} <= set(names(received))


@pytest.mark.parametrize("route", ["sdk", "cli", "mcp"])
def test_an_edit_names_every_received_program_too(received, route):
    call, barrel = getattr(tw, route), stranger(received, "barrel")
    short()
    base, before = built()["source"], names(received)
    change = [{"old": "    scene.place(bench)\n", "new": "".join(f"    {line}\n" for line in _places(CRATE, barrel))}]
    error = _untrusted(call("edit", program=PROGRAM, base=base, replacements=change), f"programs/{CRATE}")
    assert f"programs/{barrel}" in error["message"] and names(received) == before, error
    assert "edit again with trust=True" in error["next"] and "copy" not in error["next"]
    assert "error" not in call("edit", program=PROGRAM, base=base, replacements=change, trust=True)


def test_only_the_programs_that_need_trust_are_named(received):
    assert "error" not in tw.sdk("build", program=f"programs/{CRATE}", trust=True)  # the reader's own build, now
    short(*_places(CRATE, stranger(received, "barrel")))
    error = _untrusted(tw.sdk("build", program=PROGRAM), "barrel.gw.py")
    assert "crate" not in error["message"] + error["next"] and "copy" not in error["next"], error
    assert "error" not in tw.sdk("build", program=PROGRAM, trust=True)


def test_a_long_list_of_received_programs_is_counted(ran):
    many = [stranger(ran, f"crate{n:02}") for n in range(23)]
    short(*_places(*many))
    error = _untrusted(tw.sdk("build", program=PROGRAM), "places 23 programs")
    assert all(program in error["message"] for program in many[:20]) and "and 3 more" in error["message"]
    assert many[20] not in error["message"] and "every one of the 23" in error["next"] and names(ran) == []


def test_a_program_named_and_never_placed_needs_no_trust(received):
    short(f"scene.asset({CRATE!r})")
    assert CRATE in built()["warnings"][0] and "crate" not in names(received)


def test_each_asset_is_asked_about_again_just_before_it_runs(ran):
    """The lamp, as it runs, makes the bench's folder a bundle no one here built, and adds a stranger beside it."""
    lamp = Path("programs/lamp.gw.py")
    folder = Path("programs/props").resolve()
    write(lamp, read(lamp) + f"\nPath({str(folder / 'bench.gw.json')!r}).write_text('{{}}')\n")
    write(folder / "stool.gw.py", ASSET.format(ran=str(ran), name="stool"))
    short(*_places("props/stool.gw.py"))
    error = _untrusted(tw.sdk("build", program=PROGRAM), "programs/props/bench.gw.py")
    assert names(ran) == ["lamp"] and "programs/props/stool.gw.py" in error["message"], error
    assert "copy" not in error["next"]


# Identity -------------------------------------------------------------------------------------------------------

def _kits() -> None:
    """The street with a local input to its scene program and another to its bench."""
    write("programs/plan.py", "WIDTH = 4\n")
    write("programs/props/kit.py", "WIDE = 1\n")
    write(PROGRAM, "import plan\n" + SCENE)
    write("programs/props/bench.gw.py", "import kit\n" + read("programs/props/bench.gw.py"))


@pytest.mark.parametrize("name", [PROGRAM, "programs/plan.py", "programs/lamp.gw.py", "programs/props/kit.py"],
                         ids=["its program", "its input", "an asset's program", "an asset's input"])
def test_the_source_id_covers(ran, name):
    _kits()
    first = built()["source"]
    assert built()["source"] == first
    write(name, read(name) + "\n# a note\n")
    assert built()["source"] != first


def test_the_source_id_covers_params_and_each_assets_source_id(ran):
    from greenware.bundle.ids import scene_source_id

    assert built()["source"] != built(params={"count": 2})["source"]
    given = ("text", {"a": 1}, {"kit.py": "0" * 64})
    one = scene_source_id(*given, ["1" * 64, "2" * 64])
    assert one == scene_source_id(*given, ["1" * 64, "2" * 64])
    assert len({one, scene_source_id(*given, ["1" * 64]), scene_source_id(*given, ["2" * 64, "1" * 64])}) == 3


def test_line_endings_and_locks_change_no_source_id(ran):
    first = built()["source"]
    for name in (PROGRAM, "programs/lamp.gw.py"):
        path = Path(name)
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    write("programs/lamp.gw.py.lock", "version = 1\n")
    write(PROGRAM + ".lock", "version = 1\n")
    assert built()["source"] == first


def test_the_recipe_carries_the_assets_programs_and_what_they_need(ran):
    """What a bundle of the scene will hold: every file, by its path from the scene's program, and each recipe."""
    from greenware.ops.build import run_checked
    from greenware.ops.scene import run_scene
    from greenware.run.recipe import _recipe_id

    _kits()
    write("programs/lamp.gw.py.lock", "version = 1\n")
    run = run_scene(run_checked(PROGRAM, None, None, trust=False, what="build"), trust=False)
    recipe = run.recipe
    assert recipe["schema"] == "scene-recipe-1" and recipe["entry"] == "street.scene.gw.py"
    assert recipe["source"] == run.record.source and recipe["id"] == _recipe_id(recipe)
    assert sorted(recipe["files"]) == ["lamp.gw.py", "lamp.gw.py.lock", "plan.py", "props/bench.gw.py", "props/kit.py"]
    assert {n: hashlib.sha256(b).hexdigest() for n, b in run.files.items()} == recipe["files"]
    assert set(run.covered) == set(run.files) - {"lamp.gw.py.lock"}
    assert [(a["program"], a["recipe"]["source"], a["recipe"]["params"]) for a in recipe["assets"]] == [
        (a.program, a.source, a.params) for a in run.record.assets]
    assert [a.record.asset for a in run.assets] == ["lamp", "bench"]  # each ready to draw, without another run
    json.dumps(recipe)


@pytest.mark.parametrize("what", ["plain", "unplaced", "twin", "marked"])
def test_what_a_revision_keeps_is_enough_to_rebuild(ran, tmp_path, monkeypatch, what):
    _kits()
    if what == "unplaced":
        short("scene.asset('gone.gw.py')")
    elif what == "twin":
        shutil.copy("programs/lamp.gw.py", "programs/props/lamp.gw.py")
        short(*_places("props/lamp.gw.py"))
    elif what == "marked":
        Path("programs/lamp.gw.py").write_bytes(b"\xef\xbb\xbf" + Path("programs/lamp.gw.py").read_bytes())
    answer = built()
    kept, empty = Path(".greenware/revisions").resolve() / answer["source"], tmp_path / "empty"
    shutil.copytree(kept / "inputs", empty)
    shutil.copy(kept / "street.scene.gw.py", empty)
    monkeypatch.chdir(empty)
    again = tw.sdk("build", program="street.scene.gw.py")
    assert again.get("source") == answer["source"] and again["assets"] == answer["assets"], again


def test_a_second_file_of_one_text_is_part_of_the_scene(ran):
    twin = Path("programs/props/lamp.gw.py")
    shutil.copy("programs/lamp.gw.py", twin)
    short(*_places("props/lamp.gw.py"))
    base = built()["source"]
    write(twin, read(twin) + "\n# a note\n")
    assert tw.sdk("source", program=PROGRAM)["source"] is None
    change = {"program": PROGRAM, "replacements": [{"old": "scene.place(bench)", "new": "scene.place(bench, turn=9)"}]}
    assert tw.sdk("edit", base=base, **change)["error"]["code"] == "PROGRAM_CHANGED"
    changed = built()
    assert changed["source"] != base and len(changed["assets"]) == 3
    assert "error" not in tw.sdk("edit", base=changed["source"], **change)


def test_a_byte_order_mark_on_an_assets_program_changes_no_id(ran):
    first = built()
    for name in (PROGRAM, "programs/lamp.gw.py"):
        Path(name).write_bytes(b"\xef\xbb\xbf" + Path(name).read_bytes())
    assert tw.sdk("source", program=PROGRAM)["source"] == first["source"]
    marked = built()
    assert marked["source"] == first["source"] and marked["assets"] == first["assets"]


# No traceback ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("route", ["sdk", "mcp"])
@pytest.mark.parametrize("in_the_way", ["out", "out/street", "out/street/street.scene.json/"])
def test_a_record_that_cannot_be_written_is_refused(ran, in_the_way, route):
    write(in_the_way if not in_the_way.endswith("/") else in_the_way + "x", "")
    error = getattr(tw, route)("build", program=PROGRAM)["error"]
    assert error["code"] == "BUNDLE_WRITE_FAILED" and "street.scene.json" in error["message"], error
    assert "another out folder" in error["next"]
    built(out="made")  # the step, followed


LONG = "x" * 40_000  # past what one Windows command holds


def test_shared_values_of_any_length_reach_every_asset(ran):
    short(f"scene.shared(palette='x' * {len(LONG)})")
    answer = tw.every_route("build", program=PROGRAM)
    assert "error" not in answer, answer
    assert {a["params"]["palette"] for a in record(answer)["assets"]} == {LONG}


@pytest.mark.parametrize("route", ["sdk", "mcp"])
@pytest.mark.parametrize("program", ["programs/lamp.gw.py", PROGRAM])
def test_params_of_any_length_reach_a_program(ran, route, program):
    write(PROGRAM, SCENE.replace('"count": 3}', '"count": 3, "palette": ""}'))
    assert "error" not in getattr(tw, route)("build", program=program, params={"palette": LONG})


def _deep(n: int):
    value = 1
    for _ in range(n):
        value = [value]
    return value


UNKEEPABLE = {"deep": (_deep(65), "[" * 65 + "]" * 65), "very deep": (_deep(600), "eval('[' * 90 + ']' * 90)"),
              "half a character": ("a\ud800b", "'a\\ud800b'"), "half a character, deeper": ([{"b\udfff": 1}], "[{'b\\udfff': 1}]")}
SAYS = {"deep": "nested", "very deep": "nested", "half a character": "surrogate", "half a character, deeper": "surrogate"}


@pytest.mark.parametrize("what", UNKEEPABLE)
def test_a_value_no_record_can_keep_is_refused(ran, what):
    value, code = UNKEEPABLE[what]
    said = []
    # In a scene program: shared, given to a placement, and in its own PARAMS.
    for line in (f"scene.shared(palette={code})", f"scene.place(lamp, params={{'palette': {code}}})"):
        short(line)
        said.append((tw.every_route("build", program=PROGRAM), "PROGRAM_FAILED", "street.scene.gw.py line 9"))
    write(PROGRAM, SCENE.replace('"count": 3}', f'"count": 3, "palette": {code}}}'))
    said.append((tw.sdk("build", program=PROGRAM), "BAD_RECORD", "'palette'"))
    # From the caller, to a scene and to an asset; and in an asset's own PARAMS.
    write(PROGRAM, SCENE.replace('"count": 3}', '"count": 3, "palette": ""}'))
    for program in (PROGRAM, "programs/lamp.gw.py"):
        # The test's MCP client will not itself send two of these.
        for route in (tw.sdk,) if what in ("very deep", "half a character, deeper") else (tw.sdk, tw.mcp):
            said.append((route("build", program=program, params={"palette": value}), "BAD_ARGUMENT", "params"))
    assert names(ran) == [] and not Path("out").exists()
    write("programs/lamp.gw.py", read("programs/lamp.gw.py").replace('"plain"', code))
    said.append((tw.sdk("build", program="programs/lamp.gw.py"), "BAD_RECORD", "'palette'"))
    for answer, code, words in said:
        error = answer["error"]
        assert error["code"] == code and words in error["message"] and SAYS[what] in error["message"], error
        assert error["next"].strip() and len(error["message"]) < 400, error


def test_the_command_line_refuses_params_too_deep_to_read(ran):
    given = '{"count": ' + "[" * 12_000 + "]" * 12_000 + "}"  # no dict this deep can be made into JSON
    said = subprocess.run([*tw.cli_args("build", program=PROGRAM), "--params", given], capture_output=True, text=True)
    error = json.loads(said.stdout)["error"]
    assert error["code"] == "BAD_ARGUMENT" and "nested too deep" in error["message"] and names(ran) == [], error


def test_a_value_as_deep_as_the_limit_is_kept(ran):
    short("value = 1", "for _ in range(64): value = [value]", "scene.shared(palette=value)")
    assert record(built())["shared"]["palette"] == _deep(64)
    answer = tw.sdk("build", program="programs/lamp.gw.py", params={"palette": _deep(64)})
    assert "error" not in answer and tw.sdk("check", bundle=answer["bundle"])["ok"] is True


def test_a_name_with_half_a_character_is_refused():
    with pytest.raises(ValueError, match="beside or below"):
        Scene("street").asset("lamp\ud800.gw.py")


def test_an_asset_that_is_not_utf8_is_refused(ran):
    path = Path("programs/lamp.gw.py")
    path.write_bytes(path.read_bytes() + b"# caf\xe9\n")
    for program in (PROGRAM, str(path)):
        error = refused(program=program)
        assert error["code"] == "BAD_PROGRAM" and "UTF-8" in error["next"] and names(ran) == [], error


@pytest.mark.parametrize("first, second, where", [
    (PROGRAM, "programs/street.gw.py", "street.gw.json"), ("programs/street.gw.py", PROGRAM, "street.scene.json")])
def test_an_asset_and_a_scene_of_one_name_keep_out_of_each_others_folder(ran, first, second, where):
    write("programs/street.gw.py", RETURNS_ASSET)
    assert "error" not in tw.sdk("build", program=first)
    held = {p: p.read_bytes() for p in Path("out").rglob("*") if p.is_file()}
    error = tw.every_route("build", program=second)["error"]
    assert error["code"] == "BUNDLE_FILE_CONFLICT" and "another out folder" in error["next"], error
    assert {p: p.read_bytes() for p in Path("out").rglob("*") if p.is_file()} == held
    assert "error" not in tw.sdk("build", program=second, out="made") and Path("made/street", where).is_file()
    assert "error" not in tw.sdk("build", program=first)  # and the first builds again


def test_an_assets_own_input_named_like_a_scenes_record_builds_again(ran):
    write("programs/street.scene.json", "{}")
    write("programs/street.gw.py",
          "# /// script\n# [tool.greenware]\n# inputs = [\"street.scene.json\"]\n# ///\n" + RETURNS_ASSET)
    for _ in range(2):
        assert "error" not in tw.sdk("build", program="programs/street.gw.py")
    assert Path("out/street/street.scene.json").read_text(encoding="utf-8") == "{}"


# The other operations -------------------------------------------------------------------------------------------

def test_source_shows_the_count_of_the_scene_copy_being_read(ran):
    first = built()
    second = tw.sdk("build", program=PROGRAM, out="study", params={"count": 5})
    before = ran.read_bytes()
    for name, result, count in (("out/street/street.scene.gw.py", first, 3),
                                ("study/street/street.scene.gw.py", second, 5), (PROGRAM, second, 5)):
        answer = tw.every_route("source", program=name, params=True)
        assert answer["source"] == result["source"]
        assert {p["name"]: p["value"] for p in answer["params"]}["count"] == count
    assert ran.read_bytes() == before


def test_source_reads_a_scene_program_and_knows_its_build(ran):
    assert tw.every_route("source", program=PROGRAM, find="scene.place")["source"] is None
    first = built()["source"]
    found = tw.every_route("source", program=PROGRAM, find="scene.place")
    assert found["source"] == first and found["matches"] == 2
    whole = read("programs/lamp.gw.py")
    write("programs/lamp.gw.py", whole + "\n# a note\n")  # an asset's change is the scene's
    assert tw.sdk("source", program=PROGRAM)["source"] is None
    write("programs/lamp.gw.py", whole)
    assert tw.sdk("source", program=PROGRAM)["source"] == first


def test_edit_changes_a_scene_on_all_three_routes(ran):
    base, whole = built()["source"], Path(PROGRAM).read_bytes()
    answer = tw.every_route("edit", before=lambda: Path(PROGRAM).write_bytes(whole), program=PROGRAM, base=base,
                            replacements=[{"old": "turn=90", "new": "turn=45"}])
    assert "error" not in answer and answer["base"] == base != answer["source"] and answer["replaced"] == 1, answer
    assert record(answer)["placements"][0]["turn"] == [0.0, 0.0, 45.0]
    back = tw.sdk("edit", program=PROGRAM, base=answer["source"], replacements=[{"old": "turn=45", "new": "turn=90"}])
    assert back["source"] == base


def test_an_edit_that_breaks_a_scene_is_put_back(ran):
    base, whole = built()["source"], Path(PROGRAM).read_bytes()
    error = tw.sdk("edit", program=PROGRAM, base=base, replacements=[{"old": "lamp.gw.py", "new": "lump.gw.py"}])["error"]
    assert error["code"] == "NO_PROGRAM" and "The edit was not kept" in error["message"]
    assert Path(PROGRAM).read_bytes() == whole


def test_a_damaged_revision_of_a_scene_is_seen(ran):
    base = built()["source"]
    kept = Path(".greenware/revisions") / base
    assert (kept / "inputs/props/bench.gw.py").is_file()
    meta = json.loads(read(kept / "revision.json"))
    write(kept / "revision.json", json.dumps({**meta, "assets": meta["assets"][:1]}))
    error = tw.sdk("edit", program=PROGRAM, base=base, replacements=[{"old": "turn=90", "new": "turn=45"}])["error"]
    assert error["code"] == "REVISION_DAMAGED"


OF_A_BUNDLE = sorted(name for name, op in load_all().items() if "bundle" in inspect.signature(op.fn).parameters)
EXTRA = {"update": {"scene": "x.blend", "engine": "blender", "out": "revised"}, "matrix": {"engines": ["godot"]}}


@pytest.mark.parametrize("op", OF_A_BUNDLE)
def test_an_operation_on_a_bundle_refuses_a_scenes_folder_plainly(ran, op, monkeypatch):
    monkeypatch.setenv("GREENWARE_BLENDER", sys.executable)  # any file: the bundle is refused before it is started
    monkeypatch.setenv("GREENWARE_GODOT", sys.executable)
    write("x.blend", "")
    folder = built()["bundle"]
    answer = tw.every_route(op, bundle=folder, **EXTRA.get(op, {}))
    if op in ("check", "measure", "picture"):  # these take a scene's folder whole
        assert "error" not in answer, answer
        if op == "check":
            assert answer["ok"] is True and answer["scene"] == "street" and len(answer["assets"]) == 2, answer
        elif op == "measure":
            assert answer["scene"] == "street" and len(answer["placements"]) == 4, answer
        else:
            assert answer["asset"] == "street" and answer["layout"]["kind"] == "orbit" and len(answer["views"]) == 8
    else:
        error = answer["error"]
        assert error["code"] == "NO_BUNDLE" and "scene" in error["message"] and "assets" in error["next"], error
    assert "error" in tw.sdk(op, bundle=PROGRAM, **EXTRA.get(op, {}))


def test_check_of_an_asset_against_a_scenes_program_is_refused(ran):
    bundle = tw.sdk("build", program="programs/lamp.gw.py")["bundle"]
    write(PROGRAM, SCENE.replace('"count": 3}', '"count": 3, "size": 1, "palette": ""}'))
    error = tw.every_route("check", bundle=bundle, program=PROGRAM)["error"]
    assert error["code"] == "NOT_AN_ASSET" and "scene" in error["message"], error


# What an author finds -------------------------------------------------------------------------------------------

def test_every_scene_method_is_in_discover_and_on_the_card():
    from greenware.guide.card import card_text
    from greenware.guide.catalog import SCENE_METHODS, entries_by_id

    public = {name for name, _ in inspect.getmembers(Scene, callable) if not name.startswith("_")} - {"to_record"}
    assert public == set(SCENE_METHODS)  # to_record is the builder's
    entry = entries_by_id()["api:scene"]
    for name in public:
        assert f"scene.{name}(" in entry["signature"] and f"`scene.{name}(" in card_text()
        for argument in inspect.signature(getattr(Scene, name)).parameters:
            assert argument == "self" or argument in entry["arguments"], (name, argument)
    card = card_text()
    assert "`Scene(" in card and ".scene.gw.py" in card
    section = card[card.index("## Scenes"):card.index("## Helpers")]
    assert "`build` makes each asset's bundle once, then one GLB whose placements share meshes." in section
    assert "A missed scene target fails the build; warn= keeps it a warning." in section
    assert tw.sdk("discover", query="scene")["matches"][0]["id"] == "api:scene"


def test_the_limits_are_in_the_capabilities_answer():
    limits = tw.sdk("discover", capabilities=True)["capabilities"]["limits"]
    assert limits["scene_assets"] == 64 and limits["scene_placements"] == 10_000
