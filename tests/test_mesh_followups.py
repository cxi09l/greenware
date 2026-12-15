"""A free-form mesh that would build and
then fail only in an engine is refused at build, or drawn as an engine will report it."""
import shutil
from pathlib import Path

import numpy as np
import pytest

from greenware import Asset, mesh
from greenware.draw.merge import draw_level
from greenware.errors import GreenwareError
from greenware.record.binary import BinaryReader
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

T = [[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]  # counter-clockwise seen from +Z
TETRA = ([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]],
         [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])  # closed, every face counter-clockwise from outside


def drawn(asset):
    record = PartsRecord.model_validate(asset.to_record(source="s", params={}))
    return draw_level(record, binary=BinaryReader(asset.binary_bytes()))


@pytest.mark.parametrize("normals", [False, True])
def test_unused_vertices_are_dropped_with_every_channel(normals):
    """A vertex no triangle uses would widen the part's bounds in an engine (Godot failed the vane's bounds by
    5 m); it is dropped, and every channel of the vertices kept follows its own vertex."""
    pos = [T[0], [5., 5., 5.], T[1], T[2]]
    a = Asset("spare")
    a.part(mesh(pos, [[0, 2, 3]], uv0=[[0, 0], [9, 9], [1, 0], [0, 1]],
                colors=[[1, 0, 0, 1], [1, 1, 1, 1], [0, 1, 0, 1], [0, 0, 1, 1]],
                values={"wear": [.1, .9, .2, .3]},
                normals=[[0, 0, 1]] * 4 if normals else None), group="face", material="paint")
    (prim,) = drawn(a).primitives
    m = prim.mesh
    np.testing.assert_allclose(m.positions, T)
    assert m.indices.tolist() == [[0, 1, 2]]
    np.testing.assert_allclose(m.uv0, [[0, 0], [1, 0], [0, 1]])
    np.testing.assert_allclose(m.colors[:, :3], np.eye(3))
    np.testing.assert_allclose(m.values["wear"], [.1, .2, .3], rtol=1e-6)
    np.testing.assert_allclose(m.normals, [[0, 0, 1]] * 3, atol=1e-6)


def test_a_spare_vertex_does_not_reach_the_bundle_three_ways(workspace):
    (workspace / "programs" / "spare.gw.py").write_text(
        "from greenware import Asset, mesh\n\n\n"
        "def build(p):\n"
        "    a = Asset('spare')\n"
        "    a.part(mesh([[0, 0, 0], [1, 0, 0], [0, 1, 0], [5, 5, 5]], [[0, 1, 2]]), group='face', material='paint')\n"
        "    return a\n", encoding="utf-8")
    from greenware.bundle.read import read_bundle

    r = three_ways("build", program="programs/spare.gw.py")
    (prim,) = read_bundle(workspace / r["bundle"]).levels[0][1]  # what an engine reads: the GLB's vertices
    assert len(prim.positions) == 3 and prim.positions.max() <= 1.0 + 1e-6, prim.positions


OUT = np.array(TETRA[0]) - 0.25  # each corner seen from the tetrahedron's middle
INWARD = -OUT / np.linalg.norm(OUT, axis=1)[:, None]  # normals pointing into the solid


@pytest.mark.parametrize("case", ["normals_against_winding", "almost_in_the_plane", "inside_a_boolean"])
def test_triangles_facing_against_their_normals_are_refused(case):
    """The matrix fails a triangle whose corner normals sum against its winding (`facing`): Godot and Blender
    passed 92 % of such a vane's triangles. Greenware refuses it at build, saying which triangles and how to fix
    them, including where a join, cut or intersect carries a mesh's normals into its result, and where the sum lies
    so nearly in the face's plane that an engine's float32 could turn it."""
    from greenware import box, intersect

    a = Asset("against")
    # One triangle is named in the singular.
    facing = "faces against its normals"
    if case == "normals_against_winding":
        shape, fix = mesh(T, [[0, 2, 1]], normals=[[0, 0, 1]] * 3), "reverse that triangle's winding"
    elif case == "almost_in_the_plane":
        shape, fix = mesh(T, [[0, 1, 2]], normals=[[1, 0, 1e-8]] * 3), "reverse that triangle's winding"
    else:
        pos, faces = TETRA
        shape = intersect(mesh(pos, faces, normals=INWARD), box(4, 4, 4))
        fix, facing = "a mesh among its shapes", "face against their normals"
    a.part(shape, group="face", material="paint")
    with pytest.raises(GreenwareError) as e:
        drawn(a)
    assert e.value.code == "BAD_GEOMETRY" and facing in e.value.message, e.value.message
    assert fix in e.value.message, e.value.message


@pytest.mark.parametrize("faces", [[[0, 1, 2], [1, 2, 0]], [[0, 1, 2], [0, 2, 1]]], ids=["repeated", "reversed"])
def test_a_triangle_repeated_on_the_same_vertices_is_refused(faces):
    """Blender's import keeps one face for two triangles on the same three vertices, then no longer matches the GLB, whether the repeat winds the same way or back to back."""
    a = Asset("twice")
    a.part(mesh(T, faces), group="face", material="paint")
    with pytest.raises(GreenwareError) as e:
        drawn(a)
    assert e.value.code == "BAD_GEOMETRY" and "0 and 1 (rows of indices, from 0) use the same three vertices" \
        in e.value.message, e.value.message


@pytest.mark.parametrize("case", ["closed", "creased", "two_sided", "supplied"])
def test_well_facing_meshes_still_build(case):
    pos, faces = TETRA
    a = Asset("fine")
    shape = {"closed": lambda: mesh(pos, faces), "creased": lambda: mesh(pos, faces, crease_deg=30),
             "two_sided": lambda: mesh(T, [[0, 1, 2]], two_sided=True),
             "supplied": lambda: mesh(T, [[0, 1, 2]], normals=[[0, 0, 1]] * 3)}[case]()
    a.part(shape, group="face", material="paint")
    assert drawn(a).triangles == (4 if case in ("closed", "creased") else 1)


def test_the_refusal_reaches_every_route(workspace):
    (workspace / "programs" / "flip.gw.py").write_text(
        "from greenware import Asset, mesh\n\n\n"
        "def build(p):\n"
        "    a = Asset('flip')\n"
        "    a.part(mesh([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 2, 1]], normals=[[0, 0, 1]] * 3), group='face',\n"
        "           material='paint')\n"
        "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/flip.gw.py")
    # One triangle: singular.
    assert r["error"]["code"] == "BAD_GEOMETRY" and "faces against its normals" in r["error"]["message"], r


def test_a_part_value_may_not_replace_its_meshs_own():
    """values= on the part set one number on every vertex, silently replacing the mesh's per-vertex `wear`."""
    a = Asset("worn")
    a.part(mesh(T, [[0, 1, 2]], values={"wear": [.1, .5, .9]}), group="face", material="paint", values={"wear": .3})
    with pytest.raises(GreenwareError) as e:
        drawn(a)
    assert e.value.code == "BAD_RECORD" and "wear" in e.value.message, e.value.message
    b = Asset("worn")
    b.part(mesh(T, [[0, 1, 2]], values={"wear": [.1, .5, .9]}), group="face", material="paint", values={"gloss": .3})
    (prim,) = drawn(b).primitives
    np.testing.assert_allclose(prim.mesh.values["wear"], [.1, .5, .9], rtol=1e-6)
    np.testing.assert_allclose(prim.mesh.values["gloss"], [.3] * 3)


def test_the_value_clash_is_read_from_the_record_not_from_what_is_drawn():
    """A worn mesh wholly inside a joined box draws none of its faces, yet the part still names its value twice."""
    from greenware import box, join

    pos, faces = TETRA
    small = np.array(pos) * 0.1 + 0.2
    a = Asset("hidden")
    a.part(join(box(1, 1, 1, at=(0.25, 0.25, 0.25)), mesh(small, faces, values={"wear": [.1, .2, .3, .4]})),
           group="block", material="paint", values={"wear": .3})
    with pytest.raises(GreenwareError) as e:
        drawn(a)
    assert e.value.code == "BAD_RECORD" and "wear" in e.value.message, e.value.message


@pytest.mark.parametrize("flag", [True, False, np.True_])
def test_crease_deg_is_degrees_not_a_flag(flag):
    with pytest.raises(ValueError, match="crease_deg"):
        mesh(T, [[0, 1, 2]], crease_deg=flag)


def _receipt_from(bundle, engine_name: str = "blender") -> dict:
    from greenware.matrix.corners import bundle_corners

    c = bundle_corners(bundle)
    corners = {"position": c.position.tolist(), "normal": c.normal.tolist(),
               "uv": {str(k): a.tolist() for k, a in c.uv.items()}, "material": c.material.tolist()}
    if c.color is not None:
        corners["color"] = c.color.tolist()
    return corners


def test_a_receipt_naming_a_material_that_ignores_paint_fails_the_compare(workspace):
    """Godot drew the hinged vane's paint white while every corner matched: its receipt now names a material
    that draws without its surface's vertex colours, and the compare fails it."""
    from greenware.bundle.read import read_bundle
    from greenware.matrix.corners import compare_corners

    shutil.copy2(Path(__file__).parent / "fixtures/freeform/vane.gw.py", workspace / "programs")
    built = sdk("build", program="programs/vane.gw.py")
    bundle = read_bundle(workspace / built["bundle"])
    raw = _receipt_from(bundle)
    plain, _ = compare_corners("blender", {"corners": raw}, bundle)
    assert not any("draws without" in m for m in plain), plain
    ignored, _ = compare_corners("blender", {"corners": {**raw, "colours_ignored_by": ["metal"]}}, bundle)
    assert any("'metal' draws without its surface's vertex colours" in m for m in ignored), ignored
