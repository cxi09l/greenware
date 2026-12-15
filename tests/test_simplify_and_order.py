"""A static hard surface keeps authored attributes, including seams and vertex colours."""
from hashlib import sha256
from pathlib import Path
import shutil

import numpy as np
import pytest

from conftest import validate_glbs
from engines.common import keep, ROOT
from helpers.three_ways import sdk, three_ways
from greenware import read, simplify
from greenware.bundle.read import read_bundle


def _program(workspace):
    return shutil.copy(ROOT / "tests/fixtures/wharf_bollard.gw.py", workspace)


def _rows(part):
    corners = np.column_stack((part.positions, part.normals, part.uv0, part.colors, part.values["wear"]))
    return {tuple(row) for row in corners}


def _hashes(folder):
    return {file.name: sha256(file.read_bytes()).hexdigest() for file in folder.glob("*.glb")}


def test_an_explicit_mesh_keeps_materials_seams_and_paint_at_distance(workspace):
    program = _program(workspace)
    built = three_ways("build", program=program)
    assert "bundle" in built, built
    folder = workspace / built["bundle"]
    near, mid, far = read_bundle(folder).sidecar["levels"]
    assert near["triangles"] > mid["triangles"] > far["triangles"] > 0 and far["triangles"] <= 820
    assert 0 < near["detail_m"] < mid["detail_m"] < .04
    assert .56 * 1.5 / near["detail_m"] <= 1080  # Unity clamps larger transition heights
    original = read(str(folder))
    base = _rows(original.part("casting"))
    ids = [(p.id, p.group, p.material) for p in original.parts]
    assert ids == [(0, "casting", "ochre")] + [(i, "bolts", "iron") for i in range(1, 5)]
    measured = sdk("measure", bundle=str(folder), detail="full")
    for k in (1, 2):
        current = read(str(folder), level=k)
        assert [(p.id, p.group, p.material) for p in current.parts] == ids
        part = current.part("casting")
        assert _rows(part) < base
        assert len(part.positions) > len(np.unique(part.positions, axis=0))  # UV or normal seam
        np.testing.assert_allclose(part.values["wear"], part.positions[:, 2], atol=1.e-6)
        for left, right in zip(measured["levels"][0]["silhouette"]["views"],
                               measured["levels"][k]["silhouette"]["views"], strict=True):
            assert abs(sum(right["area_m2"]) / sum(left["area_m2"]) - 1) < .04
    good = _hashes(folder)
    assert sdk("check", bundle=str(folder))["ok"]
    assert len(good) == 3
    reports = validate_glbs(sorted(folder.glob("*.glb")))
    assert all(not r["warnings"] and not r["errors"] for r in reports), reports
    keep("M1-15", {"draw.png": folder / "sheet.png", "measure.json": measured, "hashes.json": good})
    bad = sdk("build", program=program, params={"budget": 1})
    assert "error" in bad and "triangles" in str(bad), bad
    assert good == _hashes(folder)


def test_keep_does_not_reorder_or_simplify_a_casting(workspace, monkeypatch):
    monkeypatch.setenv("GREENWARE_MESHOPT_ARCHIVE", "missing.tgz")
    program = _program(workspace)
    built = sdk("build", program=program, params={"reduce": False})
    assert "bundle" in built, built
    assert len(built["levels"]) == 1
    folder = Path(built["bundle"])
    good = _hashes(folder)
    refused = sdk("build", program=program)
    assert "error" in refused and "meshopt" in str(refused).lower(), refused
    assert good == _hashes(folder)
    original = read(str(folder)).part("casting")
    source = Path(program).read_text(encoding="utf8")
    Path(program).write_text("\n".join(line for line in source.splitlines() if "a.levels(" not in line),
                             encoding="utf8")
    plain = sdk("build", program=program, params={"reduce": False})
    other = read(plain["bundle"]).part("casting")
    for attr in ("positions", "normals", "indices", "uv0", "colors"):
        np.testing.assert_array_equal(getattr(other, attr), getattr(original, attr))


@pytest.mark.parametrize("fraction,error", [(1,.02), (0,.03), (True,.1), (float("nan"),.3),
                                            (.3,-1), (.4,False), (.5,float("inf"))])
def test_simplify_refuses_invalid_limits(fraction, error):
    with pytest.raises(ValueError, match="simplify"):
        simplify(fraction, error=error)


def test_a_reduced_child_left_out_with_its_parent_cannot_create_duplicate_levels(workspace):
    program = "badge.gw.py"
    Path(program).write_text('''from greenware import Asset, box, drop, simplify
def build(p):
    a = Asset("badge")
    a.part(box(.8, .6, .4), group="base", material="iron")
    top = a.part(box(.1, .1, .2), group="mount", at=(0,0,.4), material="iron")
    a.part(box(.1, .03, .1), group="plaque", material="gold", on=top, at=(0,-.06,.02))
    a.levels(5, mount=drop(1), plaque=simplify(.6))
    return a
''', encoding="utf8")
    result = sdk("build", program=program)
    assert len(result["levels"]) == 2, result


def test_calibrated_cover_cannot_describe_a_missing_level(workspace):
    program = "planter.gw.py"
    Path(program).write_text('''from greenware import Asset, box, simplify, stem
def build(p):
    a = Asset("planter")
    a.part(box(.3, .3, .2), group="pot", material="clay")
    for x in [-.04,.04]:
        a.part(stem(.3, .02), group="leaves", material="green", at=(x,0,.2))
    a.levels(3, pot=simplify(.999), leaves="thin")
    a.targets(cover_by_band=1.0)
    return a
''', encoding="utf8")
    result = sdk("build", program=program)
    assert result["error"]["code"] == "BAD_RECORD", result
    assert "level 2 saves no triangles" in result["error"]["message"]
    assert "levels(2)" in result["error"]["next"]


def test_an_advice_error_cannot_publish_changes(workspace, monkeypatch):
    from greenware import GreenwareError
    from greenware.levels import showing

    program = "badge.gw.py"
    Path(program).write_text('''from greenware import Asset, box
PARAMS = {"width": .2}
def build(p):
    a = Asset("badge")
    a.part(box(p.width, .1, .05), group="face", material="gold")
    return a
''', encoding="utf8")
    folder = Path(sdk("build", program=program)["bundle"])
    previous = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}

    def fail(*args):
        raise GreenwareError("BAD_RECORD", "injected note failure", "restore the note function")

    monkeypatch.setattr(showing, "far_level_notes", fail)
    assert "injected note failure" in str(sdk("build", program=program, params={"width": .5}))
    assert previous == {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}


@pytest.mark.parametrize("group", ["shell-top", "in", "casting"])
def test_simplify_example_is_usable_python(group):
    from greenware.author.levels import rule_argument

    code = f"a.levels(2, {rule_argument(group, 'simplify(.5)')})"
    compile(code, "<example>", "exec")


def test_the_perimeter_of_an_open_panel_stays_at_its_neighbours_edges():
    from greenware.draw.mesh import Mesh
    from greenware.record.schema import SimplifyRecord
    from greenware.levels.meshopt import _safe, reduce_parts

    xy = np.indices((9, 9)).reshape(2, -1).T / 8.
    points = np.column_stack([xy, np.zeros(len(xy))])
    quads = [9*i+j for i in range(8) for j in range(8)]
    triangles = np.array([f for a in quads for f in [(a, a+9, a+10), (a, a+10, a+1)]])
    panel = Mesh(points, np.tile([0., 0., 1.], (81, 1)), xy, triangles)
    (coarse, _), = reduce_parts([(panel, SimplifyRecord(simplify=.45, error=.01))], 1)
    assert coarse.triangles < panel.triangles
    assert set(map(tuple, xy[(xy == 0).any(axis=1) | (xy == 1).any(axis=1)])) <= set(map(tuple, coarse.uv0))
    changed = triangles.copy()
    changed[changed == 0] = 10  # leave the corner open
    assert not _safe(panel, changed)
    # The edge count alone would miss a shifted border.
    simple = Mesh(points, panel.normals, xy, triangles[:2])
    assert not _safe(simple, triangles[2:4])
