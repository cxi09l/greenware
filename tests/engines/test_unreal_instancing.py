"""MS-06. The second editor reads saved instances, even for same-name asset variants."""
import json
from pathlib import Path
import shutil

import pytest

from engines.common import keep
from helpers import three_ways as tw

pytestmark = [pytest.mark.engine, pytest.mark.unreal, pytest.mark.cold_editors]


def _verify(program, case, route=tw.sdk):
    built = tw.sdk("build", program=program)
    assert "bundle" in built, built
    folder = Path(built["bundle"])
    scene = json.loads(next(folder.glob("*.scene.gw.json")).read_bytes())
    answer = route("matrix", bundle=str(folder), engines=["unreal"])
    assert "engines" in answer, answer
    report, = answer["engines"]
    target = folder / "matrix" / "unreal"
    keep("MS-06/" + case, {"report.json": answer, **{p.name: p for p in target.glob("*.png")}})
    if report["error"]:
        pytest.fail(str(report["error"]) + "\n" + (target / "log.txt").read_text(encoding="utf8")[-2600:])
    native = json.loads((target / "receipt.json").read_bytes())
    keep("MS-06/" + case, {"native.json": native, "map.json": target / "unreal-scene-map.json"})
    assert report["ok"], report["mismatches"]
    assert native["saved_pid"] != native["reopened_pid"]
    assert [c["instances"] for c in native["instances"]] == [a["placed"] for a in scene["assets"]]
    assert len(native["placements"]) == len(scene["placements"])
    assert report["checks"]["placements"]["triangles"] == scene["totals"]["triangles"]
    assert set(report["checks"]["pictures"]["views"]) == {"front", "right", "top"}
    assert len(report["loaded"]) > len(scene["assets"]) and all(f["same_as_bundle"] for f in report["loaded"])
    return native


def test_market_street_opens_in_a_second_editor(workspace):
    shutil.copytree(Path(__file__).parents[1] / "fixtures" / "market_street", workspace / "shop")
    result = _verify("shop/market_street.scene.gw.py", "street")
    assert [c["instances"] for c in result["instances"]] == [1, 8, 12]
    assert sum(p["triangles"] for p in result["placements"]) == 3740


@pytest.mark.parametrize("route", [tw.cli, tw.mcp])
def test_two_finishes_and_tilted_placements_remain_distinct(workspace, route):
    Path("gable.gw.py").write_text('''from greenware import Asset, box, drop
PARAMS = {"red": False}

def build(p):
    a = Asset("gable")
    a.material("face", base_color="#ac512a" if p.red else "#327491")
    a.part(box(2., .2, 1.2), group="panel", material="face", at=(0, 0, .6))
    a.part(box(.12, .10, .2), group="mark", material="wood", at=(.6, -.15, .95))
    a.levels(count=2, mark=drop(from_level=1))
    return a
''', encoding="utf8")
    Path("row.scene.gw.py").write_text('''from greenware import Scene

def build(p):
    s = Scene("row")
    part = s.asset("gable.gw.py")
    s.place(part, at=(-2.5, .2, -.5), turn=(8., -3., 29.))
    s.place(part, at=(0., 1.5, 2.), turn=-13., params={"red": True})
    s.place(part, at=(2.5, -1.5, 0.), turn=37.)
    return s
''', encoding="utf8")
    result = _verify("row.scene.gw.py", "variants-" + route.__name__, route)
    first, second = result["instances"]
    assert first["instances"] == 2 and second["instances"] == 1
    assert first["triangles"] == second["triangles"] == [24, 12]
    assert first["mesh"] != second["mesh"] and first["materials"] != second["materials"]
    assert result["placements"][0]["geometry"] == result["placements"][2]["geometry"]
