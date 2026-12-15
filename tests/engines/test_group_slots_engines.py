"""M1-37 group slots read back from each native engine at both far levels."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import pytest
from PIL import Image

from engines.common import keep
from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from helpers.three_ways import sdk
from test_group_slots import bridge

pytestmark = pytest.mark.engine

ENGINES = ["unreal", "unity", "godot", "blender", "three"]
NEAR = {"deck": 12, "rails": 24, "posts_TwoSided": 24, "trim-paint": 12}
FAR = {"deck": 12, "rails": 24, "trim-paint": 12}
SCRIPTS = Path(__file__).resolve().parent
COMPANION = """from greenware import Asset, box


def build(p):
    a = Asset("bridge_companion")
    a.part(box(.4, .3, .06), group="deck", material="bronze")
    return a
"""


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ENGINES])
def test_group_slots_reach_the_drawn_triangles_in_each_engine(bridge, engine):
    built = sdk("build", program=bridge.name, merge="group")
    result = sdk("matrix", bundle=built["bundle"], engines=[engine])
    native, = result["engines"]
    assert native["ok"], (native["error"], native["mismatches"])
    receipt = json.loads(Path(native["receipt"]).read_bytes())
    assert [row["draw_calls"] for row in built["levels"]] == [4, 3]
    assert [row["draw_calls_added"] for row in built["levels"]] == [2, 1]
    observations = []
    for level, expected in zip(receipt["levels"], (NEAR, FAR), strict=True):
        corners = level.get("corners") or receipt["corners"]
        assert corners["level"] == level["level"]
        counts = Counter(corners["material"])
        assert counts == expected
        assert sorted(level["materials"]) == sorted(expected)
        observations.append({"level": level["level"], "triangles_by_slot": dict(counts)})
    picture = Path(native["picture"])
    assert picture.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    keep("M1-37", {f"footbridge.{engine}.png": picture, f"footbridge.{engine}.slots.json": {
        "engine": engine, "bundle_generation": result["bundle_generation"], "levels": observations,
        "fingerprint": built["fingerprint"], "native_files": native["loaded"],
        "published_draw_batches": [row["draw_calls"] for row in built["levels"]],
        "added_draw_batches": [row["draw_calls_added"] for row in built["levels"]],
    }})


def run_saved_scene(engine, bundle, work, companion=None):
    """Make a disposable scene in one process and reopen it in another."""
    work.mkdir()
    script = SCRIPTS / f"{engine}_group_slots.py"
    project = work / "Bridge.uproject"
    if engine == "unreal":
        (work / "Content").mkdir()
        project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    results = []
    for phase in ("place", "reopen"):
        args = {"phase": phase, "bundle": str(bundle), "out": str(work)}
        if companion:
            args["companion"] = str(companion)
            if engine == "unreal" and results:
                args["companion_mesh"] = results[0]["companion_mesh"]
        exe = str(engine_path(engine))
        if engine == "blender":
            command = [exe, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script),
                       "--", phase, str(bundle), str(work)]
            if companion:
                command.append(str(companion))
        else:
            command = [exe, str(project), f"-ExecutePythonScript={script}", "-RenderOffScreen", "-unattended",
                       "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
        log = work / f"{phase}.log"
        with log.open("w", encoding="utf-8") as stream:
            process = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                                     env={**os.environ, "GREENWARE_GROUP_SLOTS": json.dumps(args)})
        output = work / f"{phase}.json"
        assert process.returncode == 0 and output.is_file(), (phase, log, process.returncode)
        receipt = json.loads(output.read_bytes())
        assert "error" not in receipt, (phase, receipt, log)
        results.append(receipt)
    return results


def assert_rebound(before, after, expected_rails):
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {"rails"}
    assert before["rails"]["asset"] == after["rails"]["asset"]
    assert before["rails"]["effective"] == before["deck"]["effective"]
    assert before["rails"]["role"] == before["deck"]["role"]
    assert after["rails"]["effective"] == expected_rails


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("blender", "unreal")])
def test_only_the_rails_keep_the_project_material_after_reopening(bridge, engine):
    built = sdk("build", program=bridge.name, merge="group")
    assert "error" not in built, built
    companion_program = bridge.with_name("bridge_companion.gw.py")
    companion_program.write_text(COMPANION, encoding="utf-8")
    companion = sdk("build", program=companion_program.name, merge="group")
    assert "error" not in companion, companion
    work = bridge.parent / "saved"
    place, reopen = run_saved_scene(
        engine, Path(built["bundle"]).resolve(), work, Path(companion["bundle"]).resolve())
    assert place["pid"] != reopen["pid"]
    assert place["placed"] == reopen["placed"]
    assert place["original"] == place["original_after_companion"]
    assert place["companion_deck"] == reopen["companion_deck"]
    assert reopen["companion_deck"]["role"] == "bronze"
    if engine == "blender":
        assert place["camera"] == reopen["camera"]
        assert place["operator_selections"] == [{"level": 1, "group": "rails"}, {"level": 0, "group": "rails"}]
        for previous, edited, expected in zip(place["original"], reopen["placed"], (NEAR, FAR), strict=True):
            assert edited["triangles_by_slot"] == expected
            assert {k: v for k, v in previous.items() if k != "bindings"} == {
                k: v for k, v in edited.items() if k != "bindings"}
            assert_rebound(previous["bindings"], edited["bindings"], "Project rail blue")
            assert edited["bindings"]["rails"]["link"] == "OBJECT"
            assert edited["bindings"]["deck"]["asset"] != reopen["companion_deck"]["asset"]
        project = work / "bridge.blend"
    else:
        previous, edited = place["original"], reopen["placed"]
        assert edited["mesh_components"] == 1
        assert [row["triangles_by_slot"] for row in edited["levels"]] == [NEAR, FAR]
        assert {k: v for k, v in previous.items() if k != "bindings"} == {
            k: v for k, v in edited.items() if k != "bindings"}
        assert_rebound(previous["bindings"], edited["bindings"], "/Game/GroupSlots/ProjectRailBlue.ProjectRailBlue")
        assert edited["bindings"]["deck"]["asset"] != reopen["companion_deck"]["asset"]
        project = work / "bridge.unreal.zip"
        with ZipFile(project, "w", compression=ZIP_DEFLATED) as archive:
            for file in [work / "Bridge.uproject", *sorted((work / "Content").rglob("*"))]:
                if file.is_file():
                    archive.write(file, file.relative_to(work))

    picture = work / "rebound.png"
    with Image.open(picture, formats=["PNG"]) as img:
        red, green, blue = np.moveaxis(np.asarray(img.convert("RGB"), dtype=int), 2, 0)
        assert np.count_nonzero((blue > red + 20) & (green > red + 15)) > 100
    keep("M1-37", {
        f"rebound.{engine}.png": picture,
        f"rebound.{engine}.json": {"engine": engine, "fingerprint": built["fingerprint"],
                                   "placement": place, "reopened": reopen},
        project.name: project,
    })
