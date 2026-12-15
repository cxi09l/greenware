"""Unwrapped UVs for made things, so they carry textures (a proposal, 12 December 2026).

unwrap(groups, texels_per_metre=) lays a group's parts flat into one square image: a chart ends where the surface
creases, a flat face is laid flat exactly, and xatlas cuts and lays the curved ones and packs them all. The tests
that build need xatlas, the unwrap extra; without it they skip and say so. The first two need nothing: importing
Greenware never imports xatlas, and without it a program that asks for unwrapping is refused with a step."""
from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "greenware"
SHELTER = ROOT / "tests" / "programs" / "uv_shelter.gw.py"

needs_xatlas = pytest.mark.skipif(importlib.util.find_spec("xatlas") is None,
                                  reason="xatlas is not installed: these run with the unwrap extra")


def _imports_at_load(tree: ast.AST) -> list[int]:
    """Lines that import xatlas outside any function, so run when the module loads."""
    found = []

    def visit(node, in_function):
        for child in ast.iter_child_nodes(node):
            inner = in_function or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
            names = ([a.name for a in child.names] if isinstance(child, ast.Import)
                     else [child.module or ""] if isinstance(child, ast.ImportFrom) else [])
            if any(n.split(".")[0] == "xatlas" for n in names) and not in_function:
                found.append(child.lineno)
            visit(child, inner)

    visit(tree, False)
    return found


def test_no_module_imports_xatlas_when_it_loads():
    loading = {str(p.relative_to(SRC)): lines for p in SRC.rglob("*.py")
               if (lines := _imports_at_load(ast.parse(p.read_text(encoding="utf-8"))))}
    assert not loading, f"these import xatlas when they load, not when unwrap() is asked for: {loading}"
    probe = ("import sys, greenware, greenware.ops.build, greenware.draw.unwrap, greenware.measure.uvs, "
             "greenware.ops.measure; greenware.Asset; assert 'xatlas' not in sys.modules, 'xatlas was imported'")
    subprocess.run([sys.executable, "-c", probe], check=True, cwd=ROOT)


BLOCKED = """
import json, sys
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == "xatlas":
            raise ImportError("blocked: " + name)
sys.meta_path.insert(0, Block())
import greenware
from greenware.errors import GreenwareError
plain = greenware.build("programs/box.gw.py", out="out_plain")
try:
    greenware.build("programs/uv_shelter.gw.py", out="out_uv")
    print(json.dumps({"built": True}))
except GreenwareError as e:
    print(json.dumps({**e.to_json(), "plain": plain.bundle}))
"""


def test_without_xatlas_unwrapping_is_refused_with_a_command_that_works(workspace):
    done = subprocess.run([sys.executable, "-c", BLOCKED], capture_output=True, text=True, cwd=workspace)
    assert done.returncode == 0, done.stderr[-2000:]
    body = json.loads(done.stdout.strip().splitlines()[-1])
    error = body["error"]
    assert error["code"] == "MISSING_PACKAGE", body
    assert f'uv pip install --python "{sys.executable}" "xatlas>=0.0.11"' in error["next"], error
    assert "unwrap()" in error["message"] and body["plain"], body
    assert not (workspace / "out_uv").exists()


# Everything below builds, and needs xatlas.


def _program(tmp_path: Path, name: str, body: str) -> Path:
    path = tmp_path / f"{name}.gw.py"
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


def _built(program):
    from greenware.ops.build import build_bundle

    return build_bundle(str(program))


def _part(levels, record, part: int, level: int = 0):
    """A part's triangles at a level: (faces (t, 3, 3), uv (t, 3, 2)), from the primitives' `part` value."""
    faces, uvs = [], []
    for p in levels[level].primitives:
        owner = p.mesh.values["part"][p.mesh.indices[:, 0]]
        tri = p.mesh.indices[owner == part]
        faces.append(p.mesh.positions[tri])
        uvs.append(p.mesh.uv0[tri])
    return np.concatenate(faces), np.concatenate(uvs)


def _box_program(tmp_path, extra=""):
    return _program(tmp_path, "uv_box", f"""
        from greenware import Asset, box
        PARAMS = {{}}
        def build(p):
            a = Asset("uv_box")
            a.part(box(1, .5, .25), group="body", material="paint")
            a.unwrap(["body"], texels_per_metre=256{extra})
            return a
    """)


@needs_xatlas
def test_a_box_is_six_charts_at_the_density_asked_with_square_texels(tmp_path):
    from greenware.measure.uvs import charts, triangle_measures

    record, levels, bundle = _built(_box_program(tmp_path))
    faces, uv = _part(levels, record, 0)
    size = bundle["sidecar"]["uvs"]["images"][0]["size"]
    area, density, stretch = triangle_measures(faces, uv, size)
    assert int(charts(faces, uv).max()) + 1 == 6
    assert np.allclose(density, 256, rtol=1e-3), (density.min(), density.max())
    assert stretch.max() < 1.001
    assert size & (size - 1) == 0 and uv.min() > 0 and uv.max() < 1
    # 1 m + 0.5 m + 0.25 m sides at 256 a metre: the smallest power of two holding them, with its padding.
    assert size == 512


@needs_xatlas
def test_the_wall_is_laid_flat_upright_with_its_checker_square_and_at_the_density():
    """The building's front wall, an entry and a window cut through it: its front is one chart, V runs up it and U
    along it, and every texel on it is square within a thousandth, at 96 texels a metre within a thousandth."""
    from greenware.measure.uvs import charts, triangle_measures

    record, levels, bundle = _built(SHELTER)
    wall = next(p.id for p in record.parts if p.group == "front_wall")
    faces, uv = _part(levels, record, wall)
    area, density, stretch = triangle_measures(faces, uv, 1024)
    assert bundle["sidecar"]["uvs"]["images"][0]["size"] == 1024
    chart = charts(faces, uv)
    assert int(chart.max()) + 1 == 14  # front, back, five outer edges, three sides of the entry, four of the window
    assert np.allclose(density, 96, rtol=1e-3) and stretch.max() < 1.001, (density.min(), density.max())
    normal = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    front = normal[:, 1] < 0
    assert len(np.unique(chart[front & (np.abs(normal[:, 1]) > np.abs(normal).max(axis=1) * 0.99)])) == 1
    p, t = faces[front].reshape(-1, 3), uv[front].reshape(-1, 2)
    # Up the wall is up the image (rows count down), and along it, seen from the front, is to the right.
    assert np.allclose(np.diff(t[:, 1]) * 1024, -np.diff(p[:, 2]) * 96, atol=1e-2)
    assert np.allclose(np.diff(t[:, 0]) * 1024, np.diff(p[:, 0]) * 96, atol=1e-2)


@needs_xatlas
def test_the_same_uvs_in_fresh_processes():
    code = ("import hashlib, numpy as np; from greenware.ops.build import build_bundle; "
            f"_, lv, b = build_bundle({str(SHELTER)!r}); h = hashlib.sha256(); "
            "[h.update(np.ascontiguousarray(p.mesh.uv0, '<f4').tobytes()) for l in lv for p in l.primitives]; "
            "print(h.hexdigest(), b['sidecar']['fingerprint'])")
    runs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                           cwd=ROOT).stdout.strip().splitlines()[-1] for _ in range(2)}
    assert len(runs) == 1, runs


FAR = """
    from greenware import Asset, box, cut, drop, tube
    PARAMS = {}
    def build(p):
        a = Asset("uv_far")
        front = box(6, .025, 2.70, at=(0, -1.9875, 1.51))
        entry = box(1.20, .5, 2.42, at=(-1.0, -2, 1.06))
        window = box(1.80, .5, 1.05, at=(1.40, -2, 1.575))
        a.part(cut(front, entry, window), group="front_wall", material="plaster")
        a.part(box(.025, 3.64, 2.70, at=(2.9875, 0, 1.51)), group="east_wall", material="plaster")
        a.part(tube(1.2, 0.05, bend=40), group="rail", material="plaster", at=(-2.2, -2.3, .16))
        a.part(box(1, .4, .45, at=(0, 1, .22)), group="bench", material="wood")
        a.unwrap(["front_wall", "east_wall", "rail"], texels_per_metre=96, size=1024)
        a.levels(count=2, bench=drop(from_level=1))
        return a
"""


@needs_xatlas
def test_a_far_level_keeps_the_image(tmp_path):
    """Level 1 draws the walls as level 0 does, so their UVs are level 0's; the rail is drawn with fewer sides, and
    its corners take level 0's charts."""
    from greenware.measure.uvs import triangle_measures

    record, levels, _ = _built(_program(tmp_path, "uv_far", FAR))
    assert len(levels) == 2
    for group in ("front_wall", "east_wall"):
        part = next(p.id for p in record.parts if p.group == group)
        near, far = _part(levels, record, part, 0), _part(levels, record, part, 1)
        key = lambda f, u: sorted(map(tuple, np.round(np.concatenate([f, u * 1024], axis=2).reshape(-1, 5), 3)))
        assert key(*near) == key(*far), group
    rail = next(p.id for p in record.parts if p.group == "rail")
    assert len(_part(levels, record, rail, 1)[0]) < len(_part(levels, record, rail, 0)[0])  # fewer sides there
    faces, uv = _part(levels, record, rail, 1)
    _, density, _ = triangle_measures(faces, uv, 1024)
    assert np.nanmin(density) > 96 * 0.85 and np.nanmax(density) < 96 * 1.15, (np.nanmin(density), np.nanmax(density))
    assert uv.min() > 0 and uv.max() < 1


@needs_xatlas
def test_a_block_far_level_cannot_keep_the_image(tmp_path):
    from greenware.errors import GreenwareError

    program = _program(tmp_path, "uv_blocked", """
        from greenware import Asset, block, box
        PARAMS = {}
        def build(p):
            a = Asset("uv_blocked")
            for x in range(3):
                a.part(box(.2, .2, .2, at=(x * .3, 0, 0)), group="crates", material="wood")
            a.unwrap(["crates"], texels_per_metre=64)
            a.levels(count=2, crates=block(from_level=1))
            return a
    """)
    with pytest.raises(GreenwareError) as caught:
        _built(program)
    assert caught.value.code == "BAD_RECORD" and "block()" in caught.value.message and "levels()" in caught.value.next


@needs_xatlas
def test_a_mesh_keeps_its_own_uvs_unless_asked(tmp_path):
    body = """
        import numpy as np
        from greenware import Asset, box, mesh
        PARAMS = {}
        P = [(0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)]
        def build(p):
            a = Asset("uv_meshed")
            a.part(mesh(P, [(0, 1, 2), (0, 2, 3)], uv0=[(.1, .2), (.3, .2), (.3, .4), (.1, .4)]), group="sheet",
                   material="paint")
            a.part(box(.5, .5, .5, at=(2, 0, 0)), group="sheet", material="paint")
            a.unwrap(["sheet"], texels_per_metre=64EXTRA)
            return a
    """
    record, levels, _ = _built(_program(tmp_path, "uv_meshed", body.replace("EXTRA", "")))
    _, uv = _part(levels, record, 0)
    assert sorted(map(tuple, np.round(uv.reshape(-1, 2), 6))) == sorted(
        map(tuple, np.round(np.array([[.1, .2], [.3, .2], [.3, .4], [.1, .2], [.3, .4], [.1, .4]]), 6)))
    record, levels, _ = _built(_program(tmp_path, "uv_meshed", body.replace("EXTRA", ', mesh_uvs="unwrap"')))
    faces, uv = _part(levels, record, 0)
    assert not np.allclose(uv.reshape(-1, 2).min(axis=0), [.1, .2])


@needs_xatlas
def test_an_asset_that_does_not_ask_never_unwraps(tmp_path, monkeypatch):
    """Nothing new in its record, sidecar or recipe, and the unwrapping code is never called. That every asset
    builds byte for byte as before is shown on the box, the building, the figure and the Mallotus in the report."""
    import importlib

    unwrap = importlib.import_module("greenware.draw.unwrap")

    monkeypatch.setattr(unwrap, "pack", lambda *a, **k: pytest.fail("pack() was called"))
    record, levels, bundle = _built(ROOT / "tests" / "programs" / "box.gw.py")
    assert record.unwrap is None and "uvs" not in bundle["sidecar"] and levels[0].images == []
    assert '"unwrap"' not in bundle["files"]["box.parts.json"].decode()
    assert "xatlas" not in bundle["recipe"]["toolchain"]["packages"]


@needs_xatlas
def test_the_bundle_says_how_its_uvs_were_made():
    from importlib import metadata

    record, _, bundle = _built(SHELTER)
    uvs = bundle["sidecar"]["uvs"]
    assert uvs["made_by"] == "xatlas" and uvs["xatlas"] == metadata.version("xatlas") and uvs["sets"] == 1
    assert uvs["images"][0]["groups"] == ["front_wall", "east_wall", "rail"] and uvs["images"][0]["size"] == 1024
    assert bundle["recipe"]["toolchain"]["packages"]["xatlas"] == metadata.version("xatlas")
    assert json.loads(bundle["files"]["uv_shelter.parts.json"])["unwrap"] == [
        {"groups": ["front_wall", "east_wall", "rail"], "texels_per_metre": 96.0, "size": 1024, "within": 0.1,
         "mesh_uvs": "keep"}]


@needs_xatlas
def test_every_route_gives_the_same_bundle_and_measure_reports_the_density(workspace):
    from helpers.three_ways import every_route

    built = every_route("build", program="programs/uv_shelter.gw.py")
    assert "error" not in built, built
    measured = every_route("measure", bundle=built["bundle"])
    (image,) = measured["uvs"]
    assert image["size"] == 1024 and image["texels_per_metre"] == 96 and image["within"] == 0.1
    (near,) = image["levels"]  # the fixture has one level; far levels are tested on uv_far
    assert 96 * 0.9 <= near["lowest"] <= near["highest"] <= 96 * 1.1, near
    assert near["overlapping_texels"] == 0 and near["outside"] == 0, near
    for wall in ("front_wall", "east_wall"):  # flat: the density asked, within a thousandth
        assert near["groups"][wall] == {"lowest": pytest.approx(96, rel=1e-3), "highest": pytest.approx(96, rel=1e-3)}
    assert 0 < near["fill"] < 1 and near["charts"] > 14 + 10
    assert not any("texels" in w for w in built.get("warnings", [])), built.get("warnings")


@needs_xatlas
def test_a_density_outside_what_it_is_within_is_a_warning_with_a_step(workspace):
    from helpers.three_ways import sdk

    _program(workspace / "programs", "uv_tight", """
        from greenware import Asset, tube
        PARAMS = {}
        def build(p):
            a = Asset("uv_tight")
            a.part(tube(1.2, .05, bend=40), group="rail", material="paint")
            a.unwrap(["rail"], texels_per_metre=128, within=0.0001)
            return a
    """)
    built = sdk("build", program="programs/uv_tight.gw.py")
    warned = [w for w in built["warnings"] if "texels a metre" in w]
    assert warned and "group rail" in warned[0] and "widen within=" in warned[0], built["warnings"]


@needs_xatlas
def test_charts_that_do_not_fit_the_size_given_are_refused(tmp_path):
    from greenware.errors import GreenwareError

    with pytest.raises(GreenwareError) as caught:
        _built(_box_program(tmp_path, ", size=64"))
    assert caught.value.code == "BAD_GEOMETRY" and "size=" in caught.value.next


@pytest.mark.parametrize("call, said", [
    ("a.unwrap('body', texels_per_metre=64)", "list of group names"),
    ("a.unwrap(['body'], texels_per_metre=0)", "above 0"),
    ("a.unwrap(['body'], texels_per_metre=64, size=1000)", "power of two"),
    ("a.unwrap(['body', 'body'], texels_per_metre=64)", "named twice"),
    ("a.unwrap(['body'], texels_per_metre=64, within=1.5)", "share above 0"),
])
def test_unwrap_says_what_it_takes(call, said):
    from greenware import Asset, box

    a = Asset("uv_said")
    a.part(box(1, 1, 1), group="body", material="paint")
    with pytest.raises(ValueError, match=said):
        eval(call)


def test_a_texture_on_parts_inside_and_outside_an_image_is_a_warning():
    from greenware import Asset, box
    from greenware.ops.build import record_warnings
    from greenware.record.schema import PartsRecord

    a = Asset("uv_said")
    a.material("paint", base_map=np.zeros((4, 4, 3), np.uint8))
    a.part(box(1, 1, 1), group="body", material="paint")
    a.part(box(1, 1, 1, at=(2, 0, 0)), group="lid", material="paint")
    a.unwrap(["body"], texels_per_metre=64)
    (warned,) = record_warnings(PartsRecord.model_validate(a.to_record(source="x", params={})))
    assert "material paint" in warned and "(lid)" in warned and "unwrap them together" in warned


def test_a_group_no_part_has_is_refused():
    from pydantic import ValidationError

    from greenware import Asset, box
    from greenware.record.schema import PartsRecord

    a = Asset("uv_said")
    a.part(box(1, 1, 1), group="body", material="paint")
    a.unwrap(["roof"], texels_per_metre=64)
    with pytest.raises(ValidationError, match="no part has"):
        PartsRecord.model_validate(a.to_record(source="x", params={}))



# The stored UVs' digests from scripts/uv_digest.py, numpy 2.5.5 and xatlas 0.0.11, 12 December 2026: the same on
# Windows (Python 3.13.15) and Linux x86_64 (Python 3.13.14), where this test also passed. A
# change to how UVs are made changes them: say so, and measure both machines again.
STORED = {"uv_shelter": "01816056c5a4c374", "uv_far": "90d597fa26daeed5", "building_packed": "97b482d050284245"}


@needs_xatlas
def test_the_stored_uvs_are_the_ones_both_machines_gave():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import uv_digest
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    got = uv_digest.once()
    assert {k: got[k]["stored"] for k in STORED} == STORED, got


def _drawn(asset, level=0):
    """An asset made here, drawn at a level as a build draws it (no program run, no picture)."""
    from greenware.draw.merge import draw_level
    from greenware.record.schema import PartsRecord

    return draw_level(PartsRecord.model_validate(asset.to_record(source="x", params={})), level)


def _kinds():
    from greenware import box, bevel, capsule, cylinder, join, loft, revolve, ribbon, sphere, stem, sweep

    return {
        "sweep": sweep([(-.05, -.02), (.05, -.02), (.05, .02), (-.05, .02)], [(0, 0, 0), (.5, 0, .2), (1, .3, .2)]),
        "loft": loft([[(-.2, -.1), (.2, -.1), (.2, .1), (-.2, .1)]], .6),
        "revolve": revolve([(0, 0), (.2, 0), (.15, .3), (.05, .5), (0, .5)]),
        "cylinder": cylinder(.2, .8),
        "sphere": sphere(.3),
        "capsule": capsule(.1, .5),
        "bevel": bevel(box(.5, .4, .3), .03),
        "join": join(box(.5, .5, .5), cylinder(.1, 1, at=(0, 0, .25))),
        "ribbon": ribbon(.6, .1, bend=30),
        "stem": stem(.8, .03, sides=6, bend=20),
    }


# The worst stretch each kind may have: 1 is a square texel. Flat faces are laid flat exactly; a sphere or a capsule
# cannot be laid flat without stretching, and measure warns when the density leaves the share asked.
STRETCH = {"loft": 1.001, "cylinder": 1.01, "ribbon": 1.05, "sweep": 1.12, "stem": 1.2, "bevel": 1.2, "join": 1.25,
           "revolve": 1.3, "sphere": 1.1, "capsule": 1.15}


@needs_xatlas
@pytest.mark.parametrize("kind", list(STRETCH))
def test_every_kind_unwraps_without_overlap_inside_the_image(kind):
    from greenware import Asset
    from greenware.measure.uvs import charts, overlapping_texels, triangle_measures

    a = Asset("uv_kind")
    a.part(_kinds()[kind], group="g", material="m")
    a.unwrap(["g"], texels_per_metre=256)
    level = _drawn(a)
    mesh, size = level.primitives[0].mesh, level.images[0]["size"]
    faces, uv = mesh.positions[mesh.indices], mesh.uv0[mesh.indices]
    assert np.isfinite(uv).all() and uv.min() > 0 and uv.max() < 1
    chart = charts(faces, uv)
    assert overlapping_texels(uv, chart, size) == 0
    _, density, stretch = triangle_measures(faces, uv, size)
    assert np.nanmax(stretch) <= STRETCH[kind], (kind, np.nanmax(stretch))
    assert 256 * 0.85 < np.nanmin(density) <= np.nanmax(density) < 256 * 1.18, (kind, np.nanmin(density),
                                                                                  np.nanmax(density))


SKINNED = """
    import numpy as np
    from greenware import Asset, tube
    PARAMS = {}
    def build(p):
        a = Asset("uv_skin")
        root = a.bone("root", at=(0, 0, 0), toward=(0, 0, 1), length=.5)
        a.bone("tip", on=root, length=.5)
        a.part(tube(1.0, .05), group="arm", material="m", on=root,
               colors=lambda q, n: np.column_stack([q[:, 2], np.zeros(len(q)), 1 - q[:, 2]]))
        UNWRAP
        return a
"""


@needs_xatlas
def test_a_skinned_part_and_its_colours_follow_the_split_vertices(tmp_path):
    """A part on a bone, with colours from a function: where unwrapping splits a vertex, each copy keeps the
    vertex's joints, weights and colour."""
    (tmp_path / "plain").mkdir()
    (tmp_path / "laid").mkdir()
    _, plain, _ = _built(_program(tmp_path / "plain", "uv_skin", SKINNED.replace("UNWRAP", "")))
    _, laid, _ = _built(_program(tmp_path / "laid", "uv_skin", SKINNED.replace(
        "UNWRAP", 'a.unwrap(["arm"], texels_per_metre=256)')))
    plain, laid = plain[0].primitives[0].mesh, laid[0].primitives[0].mesh
    assert len(laid.positions) > len(plain.positions)  # the side's seam split vertices
    assert len(laid.joints) == len(laid.weights) == len(laid.colors) == len(laid.positions)
    key = lambda m: {tuple(np.round(p, 6)): (tuple(j), tuple(np.round(w, 4)), tuple(np.round(c, 4)))
                     for p, j, w, c in zip(m.positions, m.joints, m.weights, m.colors)}
    assert key(laid) == key(plain)


@needs_xatlas
def test_a_group_shown_only_from_a_far_level_cannot_be_unwrapped(tmp_path):
    from greenware.errors import GreenwareError

    program = _program(tmp_path, "uv_later", """
        from greenware import Asset, box, show_from
        PARAMS = {}
        def build(p):
            a = Asset("uv_later")
            a.part(box(1, 1, 1), group="body", material="wood")
            a.part(box(.2, .2, .2, at=(0, 0, .6)), group="cap", material="wood")
            a.unwrap(["cap"], texels_per_metre=64)
            a.levels(count=2, cap=show_from(from_level=1))
            return a
    """)
    with pytest.raises(GreenwareError) as caught:
        _built(program)
    assert caught.value.code == "BAD_RECORD" and "show_from()" in caught.value.message


@needs_xatlas
def test_charts_too_large_for_any_texture_are_refused_with_a_step():
    from greenware import Asset, box
    from greenware.errors import GreenwareError

    a = Asset("uv_big")
    a.part(box(17, .1, .1), group="beam", material="m")  # 17 m at 256 a metre: more than 4,096 texels
    a.unwrap(["beam"], texels_per_metre=256)
    with pytest.raises(GreenwareError) as caught:
        _drawn(a)
    assert caught.value.code == "BAD_GEOMETRY" and "texels_per_metre=" in caught.value.next
    b = Asset("uv_big")
    b.part(box(15, .1, .1), group="beam", material="m")  # 3,840 texels and its padding: the largest image
    b.unwrap(["beam"], texels_per_metre=256)
    assert _drawn(b).images[0]["size"] == 4096


@needs_xatlas
def test_many_groups_stay_within_the_report_and_the_text_says_what_was_unwrapped(workspace):
    from greenware.measure.report import REPORT_CHARS
    from helpers.three_ways import cli, sdk

    _program(workspace / "programs", "uv_many", """
        from greenware import Asset, box
        PARAMS = {}
        def build(p):
            a = Asset("uv_many")
            names = [f"tile_{i}" for i in range(300)]
            for i, name in enumerate(names):
                a.part(box(.1, .1, .02, at=((i % 20) * .12, (i // 20) * .12, .01)), group=name, material="m")
            a.unwrap(names, texels_per_metre=128)
            return a
    """)
    built = sdk("build", program="programs/uv_many.gw.py")
    assert "error" not in built, built
    measured = sdk("measure", bundle=built["bundle"])
    (image,) = measured["uvs"]
    assert len(image["groups"]) == 12 and image["groups_not_shown"] == 288
    assert len(image["levels"][0]["groups"]) == 12
    import json as _json

    assert len(_json.dumps(measured, separators=(",", ":"), ensure_ascii=False)) <= REPORT_CHARS
    text = subprocess.run([sys.executable, "-m", "greenware", "measure", "--bundle", built["bundle"]],
                          capture_output=True, text=True, cwd=workspace).stdout
    assert "unwrapped tile_0" in text and "and 288 more" in text and "texels a metre" in text, text[-2000:]


@needs_xatlas
def test_the_checker_shows_square_on_the_sheet(workspace):
    """The review sheet's front view: the checker's dark squares are many, separate and square, about as wide as
    tall, all of one size."""
    from PIL import Image

    from helpers.three_ways import sdk

    built = sdk("build", program="programs/uv_shelter.gw.py")
    sheet = np.asarray(Image.open(Path(built["bundle"]) / "sheet.png").convert("RGB"), dtype=np.int16)
    front = sheet[34:290, 6:262]  # the first panel, as the sheet lays them out
    r, g, b = front[..., 0], front[..., 1], front[..., 2]
    dark = (b - r > 18) & (b - g > 8) & (b < 200)
    from engines.picture_checks import _components

    squares = [c for c in _components(dark) if len(c) >= 12]
    assert len(squares) >= 40, len(squares)
    sides = np.array([(np.ptp(c[:, 1]) + 1, np.ptp(c[:, 0]) + 1) for c in squares], dtype=float)
    ratio = sides[:, 0] / sides[:, 1]
    assert np.median(np.abs(ratio - 1)) < 0.2, np.median(ratio)
    assert np.ptp(np.median(sides, axis=0)) <= 1.5, np.median(sides, axis=0)
