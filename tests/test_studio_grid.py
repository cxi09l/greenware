"""Studio XYZ projections are separate from the stored measurement in metres."""
from pathlib import Path

import pytest

from greenware.errors import GreenwareError
from greenware.ops.studio_grid import check_grid
from helpers.three_ways import cli, mcp, sdk

GRID = {"footprint": {"x": [-2, 2], "z": [-2, 2], "step": 1},
        "planes": {"top": {"at": .25, "step": .25}},
        "sockets": {"grip": {"at": [0, .25, 0], "step": .25}}}


def test_grid_ignores_trim_and_reports_the_actual_offset():
    report = check_grid(GRID, [-2.3, -.25, -2], [2, .25, 2], {"grip": [.01, .25, 0]})
    assert not report["ok"]
    assert report["footprint_overhang"] == {"x": pytest.approx([.3, 0]), "z": [0, 0]}
    assert [row["name"] for row in report["checks"] if not row["ok"]] == ["socket grip x"]
    assert check_grid(dict(GRID, tolerance=.011), [-2, -.25, -2], [2, .25, 2],
                      {"grip": [.01, .25, 0]})["ok"]


@pytest.mark.parametrize("bad", [{}, {"planes": {"typo": {"step": 1}}},
                                 {"sockets": {"missing": {"step": 1}}},
                                 {"planes": {"top": {"step": True}}},
                                 {"planes": {"top": {"step": 1, "at": float("nan")}}},
                                 {"sockets": {"grip": {"at": [1, 2]}}},
                                 {"footprint": {"step": 0, "x": [0, 1], "z": [0, 1]}},
                                 dict(GRID, tolerance=-.1), dict(GRID, socket={})])
def test_bad_studio_grid_fails_loudly(bad):
    with pytest.raises(GreenwareError, match="grid"):
        check_grid(bad, [-2, -.25, -2], [2, .25, 2], {"grip": [0, .25, 0]})


def test_tile_dimensions_frames_grid_and_unchanged_metres(workspace):
    program = Path("programs/tile.gw.py")
    program.write_text("""from greenware import Asset, box

def build(p):
    a = Asset("tile")
    a.material("body", base_color="#415B6B")
    body = a.part(box(1.12, 1.12, .14), group="pad", material="body")
    a.attach("grip", on=body, at=(0, 0, .07))
    return a
""", encoding="utf8")
    built = sdk("build", program=str(program))
    assert "bundle" in built, built
    bundle = built["bundle"]
    before = sdk("measure", bundle=bundle)
    result = sdk("measure", bundle=bundle, studs=True, grid=GRID)
    assert result.get("size_studs") == pytest.approx([4, .5, 4]), result
    assert result["max_studs"] == pytest.approx([2, .25, 2])
    assert result["sockets"]["grip"]["position"] == pytest.approx([0, .25, 0])
    assert result["grid"]["ok"]
    for route in (cli, mcp):
        assert route("measure", bundle=bundle, studs=True, grid=GRID) == result
    assert sdk("measure", bundle=bundle) == before
    assert sdk("measure", bundle=bundle, studs=True, gap=["a","b"]).get("error")
    assert not sdk("measure", bundle=bundle, studs=True, grid={"planes": {"top": {"step": 1}}})["grid"]["ok"]
