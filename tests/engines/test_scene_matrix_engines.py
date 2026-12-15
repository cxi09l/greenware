"""A building kit, two independent characters and moving machinery, measured inside each scene importer."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from engines.common import keep
from helpers import three_ways as tw

pytestmark = [pytest.mark.engine, pytest.mark.cold_editors]
TESTS = Path(__file__).resolve().parents[1]
ENGINES = [pytest.param("three", marks=pytest.mark.three), pytest.param("blender", marks=pytest.mark.blender)]

SHOP = """from greenware import Scene

def build(p):
    s = Scene("workshop")
    person = s.asset("character.gw.py")
    bench = s.asset("cabinet.gw.py")
    s.place(person, at=(-1.3, -0.2, 0.0), turn=37)
    s.place(bench, at=(0.0, 0.75, 0.1), turn=(10, -5, 15))
    s.place(bench, at=(-1.5, 0.75, 0.1), turn=-10)
    s.place(bench, at=(1.2, 0.75, 0.1), turn=13, params={"width": 1.1})
    s.place(person, at=(1.1, -0.5, 0.0), turn=-21)
    return s
"""


def shop(tmp_path):
    for name in ("character", "cabinet"):
        shutil.copyfile(TESTS / "programs" / f"{name}.gw.py", tmp_path / f"{name}.gw.py")
    (tmp_path / "workshop.scene.gw.py").write_text(SHOP, encoding="utf-8")


def check(result, engine, count, triangles, rigs, name):
    assert "error" not in result, result
    report, = result["engines"]
    folder = Path(result["bundle"]) / "matrix" / engine
    assert report["error"] is None, (report["error"], (folder / "log.txt").read_text()[-2500:])
    native = json.loads((folder / "receipt.json").read_bytes())
    keep(f"MS-04/{name}/{engine}", {"result.json": result, "receipt.json": native,
                                     **{p.name: p for p in folder.glob("*.png")}})
    assert result["ok"], report["mismatches"]
    found = report["checks"]["placements"]
    assert found["count"] == count and found["triangles"] == triangles and found["rigs"] == rigs
    assert len(report["loaded"]) == 1 and report["loaded"][0]["same_as_bundle"]
    assert set(report["checks"]["pictures"]["views"]) == {"front", "right", "top"}
    return native["placements"]


@pytest.mark.parametrize("engine", ENGINES)
def test_full_street_and_shared_geometry(tmp_path, monkeypatch, engine):
    shutil.copytree(TESTS / "fixtures" / "market_street", tmp_path / "programs")
    monkeypatch.chdir(tmp_path)
    build = tw.sdk("build", program="programs/market_street.scene.gw.py")
    answer = tw.sdk("matrix", bundle=build["bundle"], engines=[engine])
    placed = check(answer, engine, 21, 3740, 0, "street")
    assert len({tuple(r["geometry"]) for r in placed}) == 3
    assert placed[1]["geometry"] == placed[8]["geometry"]


@pytest.mark.parametrize("engine", ENGINES)
def test_two_rigs_compound_turns_and_a_variant(tmp_path, monkeypatch, engine):
    shop(tmp_path)
    monkeypatch.chdir(tmp_path)
    build = tw.sdk("build", program="workshop.scene.gw.py")
    assert "error" not in build, build
    if engine == "three":
        answer = tw.cli("matrix", bundle=build["bundle"], engines=[engine])
    else:
        answer, images = tw.mcp_with_images("matrix", bundle=build["bundle"], engines=[engine])
        assert len(images) == 1, answer
    side = json.loads(Path(build["bundle"], "workshop.scene.gw.json").read_bytes())
    placed = check(answer, engine, 5, side["totals"]["triangles"], 2, "workshop")
    assert placed[0]["geometry"] == placed[4]["geometry"] and placed[0]["rigs"] != placed[4]["rigs"]
    assert placed[1]["meshes"] == placed[2]["meshes"] != placed[3]["meshes"]
    assert len(placed[1]["meshes"]) > 1


@pytest.mark.blender
def test_blender_refuses_crossed_sidecars_and_a_scene_as_an_asset_update(tmp_path, monkeypatch):
    import subprocess

    from greenware.matrix.engines import engine_path

    shop(tmp_path)
    monkeypatch.chdir(tmp_path)
    built = tw.sdk("build", program="workshop.scene.gw.py")
    assert "error" not in built, built
    cmd = [str(engine_path("blender")), "-b", "--factory-startup", "--python-exit-code", "1",
           "--python", str(Path(__file__).with_name("blender_scene_recovery.py")), "--",
           str(TESTS.parent / "importers" / "greenware-blender"), str(Path(built["bundle"]).resolve())]
    p = subprocess.run(cmd, capture_output=True, timeout=180)
    assert p.returncode == 0, (p.stdout[-2000:], p.stderr[-2000:])


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("slots_only", [False, True])
def test_every_garment_has_its_placements_own_rig(workspace, engine, slots_only):
    from test_swap_slots_scene import ALONE, TWICE, built

    name, text, count = ("stand", ALONE, 2) if slots_only else ("slope", TWICE, 3)
    folder, side, _, _ = built(workspace, name, text)
    measured = tw.sdk("measure", bundle=folder.as_posix(), detail="full")
    for i in range(2):
        assert measured["placements"][i]["slots"] == side["placements"][i]["slots"]
    result = tw.sdk("matrix", bundle=folder.as_posix(), engines=[engine])
    rows = check(result, engine, count, side["totals"]["triangles"], 2, name)
    assert rows[0]["geometry"] == rows[1]["geometry"]
    assert rows[0]["rigs"] != rows[1]["rigs"]
    for slot in (("upper", "lower") if slots_only else ("jacket_a", "jacket_b")):
        for i in range(2):
            actual = rows[i]["slots"][slot]
            assert actual["node"] == side["placements"][i]["slots"][slot]
            assert actual["rig"] == rows[i]["rigs"][0]
            assert actual["mesh"] == rows[1 - i]["slots"][slot]["mesh"]
