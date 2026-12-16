"""Single-sided layers in the same Studio MeshPart. No hosted assets."""
import json
import sys
from pathlib import Path

import pytest

from helpers.three_ways import sdk

pytestmark = [pytest.mark.engine, pytest.mark.roblox,
              pytest.mark.skipif(sys.platform != "win32", reason="Studio runs locally on the Windows PC")]


@pytest.mark.parametrize("layers,reverse,two", [(1, True, False), (1, False, False),
                                                (3, True, False), (1, True, True)])
def test_studio_nearest_visible_face_in_one_mesh(workspace, layers, reverse, two):
    points = [(-1, 0, 0), (1, .12, 0), (0, .2, 2)]
    triangles = [(0, 1, 2)]
    for i in range(layers):
        n = len(points)
        y = -.5 - i * .2
        points.extend([(-.5, y, .25), (.5, y+.06, .25), (0, y+.1, 1.25)])
        triangles.append((n, n+2, n+1) if reverse else (n, n+1, n+2))
    program = Path("programs/probe.gw.py")
    program.write_text(f"""from greenware import Asset, mesh

def build(p):
    a = Asset("probe")
    a.material("blue", base_color="#82A5CE", double_sided={two!r})
    a.part(mesh({points!r}, {triangles!r}), group="pair", material="blue")
    return a
""", encoding="utf-8")
    built = sdk("build", program=str(program))
    assert "bundle" in built, built
    result = sdk("matrix", bundle=built["bundle"], engines=["roblox"])
    assert result.get("ok"), result
    report, = result["engines"]
    assert report["ok"] and not report["mismatches"]
    front, = [v for v in json.loads(Path(report["receipt"]).read_bytes())["rays"] if v["name"] == "front"]
    assert front["parts"] == 1 and sum(front["triangles"].values()) == 1+layers
    assert front["hits"] >= 25000
    timing = report["checks"]["studio_shutdown"]
    assert timing["attempts"] == len(timing["exit_wait_seconds"]) == 1+len(timing["retry_reasons"])
    assert all(s >= 0 for s in timing["exit_wait_seconds"])


@pytest.mark.parametrize("two", [False, True])
def test_studio_backface_paint_changes_only_for_double_sided_material(workspace, two):
    from PIL import Image

    program = Path("programs/paint.gw.py")
    program.write_text(f"""from greenware import Asset, mesh

def build(p):
    a = Asset("paint")
    a.material("paint", base_color="#FFFFFF", double_sided={two!r})
    points = [(-1, 0, 0), (1, .12, 0), (0, .2, 2),
              (-.5, -.5, .25), (.5, -.44, .25), (0, -.4, 1.25)]
    colors = [[0,0,1,1]] * 3 + [[1,0,0,1]] * 3
    a.part(mesh(points, [(0,1,2), (3,5,4)], colors=colors), group="pair", material="paint")
    return a
""", encoding="utf8")
    built = sdk("build", program=str(program))
    assert "bundle" in built, built
    result = sdk("matrix", bundle=built["bundle"], engines=["roblox"])
    assert result["engines"][0]["error"] is None, result
    with Image.open(Path(built["bundle"])/"matrix/roblox/sheet-front.png") as picture:
        red, _, blue, alpha = picture.convert("RGBA").getpixel((picture.width//2, 2*picture.height//3))
        assert alpha == 255
        assert red > blue if two else blue > red
