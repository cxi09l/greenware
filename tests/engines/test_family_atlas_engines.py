"""An atlas must retain the colour placement that a separate material gives each tile."""
from __future__ import annotations

import json
from pathlib import Path
import shutil

import numpy as np
import pytest
from PIL import Image

from engines.common import keep
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine
ENGINES = [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("unreal", "unity", "godot", "blender", "three")]


def _same(first, second, where):
    """Check each colour mask at its actual coordinates, including the asymmetric gold trim."""
    def masks(rgb):
        r, g, b = np.moveaxis(rgb, -1, 0)
        return {
            "red": (r > g + 33) & (g > b + 5) & (r > b + 50),
            "teal": (g > r + 28) & (b > r + 26),
            "gold": (r > b + 25) & (g > b + 20) & (r - g < 38),
        }

    results = {}
    for key, a in masks(first).items():
        b = masks(second)[key]
        iou = float((a & b).sum() / max(1, (a | b).sum()))
        assert a.sum() > 200 and iou > .95, (where, key, a.sum(), b.sum(), iou)
        results[key] = iou
    return results


@pytest.mark.parametrize("engine", ENGINES)
def test_family_packing_retains_each_image_in_the_sheet_and_the_engine(workspace, engine):
    kit = Path(__file__).parents[1] / "fixtures" / "atlas"
    shutil.copytree(kit, workspace / "kit")
    pairs = {"sheet": [], engine: []}
    for packed, tag in [(False, "separate"), (True, "atlas")]:
        got = sdk("build", program="kit/arcade.gw.py", params={"packed": packed, "strict": True})
        assert "bundle" in got, got
        matrix = sdk("matrix", bundle=got["bundle"], engines=[engine])
        assert matrix["ok"], matrix
        report, = matrix["engines"]
        path = Path(report["receipt"])
        desc = json.loads(path.read_bytes())
        assert set(desc["materials"]) == ({"street"} if packed else {"awning", "trim"})
        assert all(entry["base_map"] for entry in desc["materials"].values())
        assert report["checks"]["triangles"]["uv0_worst"] < 1.e-6
        keep(f"MS-19/{engine}", {tag + ".json": matrix, tag + ".receipt.json": path})
        for name, picture in [("sheet", Path(got["bundle"]) / "sheet.png"), (engine, Path(report["picture"]))]:
            keep(f"MS-19/{engine}", {f"{tag}.{name}.png": picture})
            with Image.open(picture) as im:
                pairs[name].append(np.asarray(im.convert("RGB"), dtype=np.int16))
    stats = {name: _same(*pair, name) for name, pair in pairs.items()}
    keep(f"MS-19/{engine}", {"overlap.json": stats})


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("three", "blender")])
def test_distinct_assets_can_share_an_atlas_in_a_scene(workspace, engine):
    kit = Path(__file__).parents[1] / "fixtures" / "atlas"
    shutil.copytree(kit, workspace / "kit")
    scene = Path("kit/span.scene.gw.py")
    scene.write_text('''from greenware import Scene

def build(p):
    s = Scene("span")
    s.place(s.asset("arcade.gw.py"), at=(-1.25,0,0))
    s.place(s.asset("kiosk.gw.py"), at=(1.25,0,0), turn=90)
    return s
''', encoding="utf8")
    built = sdk("build", program=scene.as_posix())
    assert "bundle" in built, built
    assert sdk("check", bundle=built["bundle"])["ok"]
    matrix = sdk("matrix", bundle=built["bundle"], engines=[engine])
    report, = matrix["engines"]
    folder = Path(built["bundle"]) / "matrix" / engine
    keep(f"MS-05/{engine}", {"result.json": matrix, **{p.name: p for p in folder.glob("*.png")}})
    assert matrix["ok"], report
    found = report["checks"]["placements"]
    assert found["count"] == 2 and found["triangles"] == 48
    assert set(report["checks"]["pictures"]["views"]) == {"front", "right", "top"}
