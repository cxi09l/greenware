"""No build publishes an invalid GLB.

Each case below once built "successfully" into a bundle the Khronos validator rejects, and `check` passed it:
a level with nothing left to draw, a value beyond float32, and a loft whose outlines start at different
corners. Now each is refused before anything is written, with the reason, or built valid; and a refused
build leaves the bundle already there untouched."""
from __future__ import annotations

import numpy as np
import pytest

from conftest import validate_glbs
from greenware import Asset, box
from greenware.draw.merge import Level, Primitive
from greenware.draw.mesh import Mesh
from greenware.errors import GreenwareError
from greenware.ops.build import check_drawn
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

HEAD = "from greenware import Asset, box, cylinder, drop, loft, stem\n\n\ndef build(p):\n    a = Asset('{name}')\n"


def program(workspace, name: str, body: str) -> str:
    path = workspace / "programs" / f"{name}.gw.py"
    lines = "".join(f"    {line}\n" for line in body.strip().splitlines())
    path.write_text(HEAD.format(name=name) + lines + "    return a\n", encoding="utf-8")
    return f"programs/{name}.gw.py"


REFUSED = {
    # A box whose only group drops from level 1: level 1 would be an empty GLB with five validator errors.
    "a level that would draw nothing": (
        "dropall", "a.part(box(1, 1, 1), group='detail', material='wood')\na.levels(count=2, detail=drop(from_level=1))",
        "BAD_RECORD", "level 1 would draw nothing"),
    # Nothing thins or drops at level 1, so the far levels stop at one and the drop at 2 is never reached.
    "a drop that is never reached": (
        "deferdrop", "a.part(cylinder(0.09, 0.3), group='pot', material='clay')\n"
        "a.part(box(0.1, 0.1, 0.1), group='mark', material='wood')\na.levels(count=4, mark=drop(from_level=2))",
        "BAD_RECORD", "never reached"),
    # 1e39 became 24 infinities in a packed UV accessor.
    "a value beyond float32": (
        "badvalue", "a.part(box(1, 1, 1), group='block', material='wood', values={'sample': 1e39})",
        "PROGRAM_FAILED", "32-bit float"),
}


@pytest.mark.parametrize("case", REFUSED)
def test_what_would_publish_an_invalid_glb_is_refused_three_ways(workspace, case):
    name, body, code, words = REFUSED[case]
    r = three_ways("build", program=program(workspace, name, body))
    assert r["error"]["code"] == code and words in r["error"]["message"], r["error"]
    assert not (workspace / "out" / name).exists()


def test_a_refused_build_leaves_the_bundle_already_there(workspace):
    good = sdk("build", program=program(workspace, "dropall", "a.part(box(1, 1, 1), group='detail', material='wood')"))
    folder = workspace / good["bundle"]
    before = {f.name: f.read_bytes() for f in folder.iterdir() if f.is_file()}
    bad = program(workspace, "dropall", "a.part(box(1, 1, 1), group='detail', material='wood')\n"
                  "a.levels(count=2, detail=drop(from_level=1))")
    assert sdk("build", program=bad)["error"]["code"] == "BAD_RECORD"
    assert {f.name: f.read_bytes() for f in folder.iterdir() if f.is_file()} == before
    assert sdk("check", bundle=good["bundle"])["ok"]


def test_a_record_value_beyond_float32_is_refused():
    a = Asset("edited")
    a.part(box(1, 1, 1), group="block", material="wood", values={"sample": 1.0})
    raw = a.to_record(source="0" * 64, params={})
    raw["parts"][0]["values"]["sample"] = 1e39  # an edited parts record, which runs no program
    with pytest.raises(ValueError, match="32-bit float"):
        PartsRecord.model_validate(raw)


def test_loft_outlines_starting_at_different_corners_join_straight_three_ways(workspace):
    """Two counterclockwise squares, the second started two corners on: each strip once twisted through the axis,
    with eight NaN normals and 24 validator errors. The outlines now join corner to corner by least twist: the
    same straight pillar as the unshifted loft."""
    ring = "[(-0.10, -0.10), (0.10, -0.10), (0.10, 0.10), (-0.10, 0.10)]"
    shifted = three_ways("build", program=program(workspace, "shiftloft", f"ring = {ring}\n"
                         "a.part(loft([ring, ring[2:] + ring[:2]], 0.3), group='pillar', material='stone')"))
    assert "error" not in shifted, shifted
    (report,) = validate_glbs([workspace / shifted["bundle"] / "shiftloft.glb"])
    assert report["errors"] == 0 and report["warnings"] == 0, report
    assert shifted["bounds"] == {"min": [-0.1, -0.1, 0.0], "max": [0.1, 0.1, 0.3]}
    straight = sdk("build", program=program(workspace, "straightloft", f"ring = {ring}\n"
                   "a.part(loft([ring, ring], 0.3), group='pillar', material='stone')"))
    assert straight["levels"][0]["triangles"] == shifted["levels"][0]["triangles"]


def _level(normals, positions=None, values=None) -> Level:
    n = len(normals)
    pos = np.zeros((n, 3)) if positions is None else np.asarray(positions, dtype=np.float64)
    mesh = Mesh(pos, np.asarray(normals, dtype=np.float64), np.zeros((n, 2)), np.array([[0, 1, 2]], dtype=np.uint32),
                dict(values or {}))
    return Level(0, [Primitive("wood", mesh)])


def test_the_last_guard_passes_nothing_a_glb_cannot_hold():
    """Whatever slips past the drawers stops here: a NaN normal (it fails no `< 0.5` test), a position or a value
    a float32 turns to infinity, and a level with no triangles."""
    up = [[0, 0, 1]] * 3
    check_drawn([_level(up)])  # a good level passes
    for bad, words in ((_level([[np.nan, 0, 0]] * 3), "unit length"),
                       (_level(up, positions=[[1e39, 0, 0]] * 3), "position"),
                       (_level(up, values={"sample": np.full(3, 1e39)}), "value sample")):
        with pytest.raises(GreenwareError, match=words):
            check_drawn([bad])
    empty = Level(1, [Primitive("wood", Mesh(np.zeros((0, 3)), np.zeros((0, 3)), np.zeros((0, 2)),
                                             np.zeros((0, 3), dtype=np.uint32), {}))])
    with pytest.raises(GreenwareError, match="level 1 draws no triangles"):
        check_drawn([_level(up), empty])


def test_levels_that_thin_and_drop_nothing_warn_three_ways(workspace):
    """A keep-only asset asks for far levels it cannot have yet: one level, and a warning that says why."""
    r = three_ways("build", program=program(workspace, "keepcurve", "a.part(cylinder(0.09, 0.3), group='pot', "
                                            "material='clay')\na.levels(count=4, pot='keep')"))
    assert (len(r["levels"]) == 1 and len(r["warnings"]) == 2
            and "simplify" in r["warnings"][0] and "clay" in r["warnings"][1]), r
