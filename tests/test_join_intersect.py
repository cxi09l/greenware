"""M1-03: join and intersect closed parts, made and free-form, through manifold3d.

Each volume is checked against a sum worked out by hand from the operands. Every face of a result comes from
one operand's surface, so it keeps that operand's named values and vertex colours: an operand without a value
gives 0, and one without colours gives white, as when parts of one material are merged. The same holds for
cut, whose opening is lined with the cutting shape's faces."""
from __future__ import annotations

import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from greenware import box, cut, cylinder, intersect, join, mesh
from greenware.bundle.read import read_bundle
from greenware.draw.kinds import draw_shape
from greenware.record.schema import ShapeRecord
from helpers.three_ways import three_ways

A = 0.10  # the octahedron's half-diagonal: |x| + |y| + |z| <= A about its centre
OCTA_FACES = np.array([[0, 2, 4], [2, 1, 4], [1, 3, 4], [3, 0, 4],
                       [2, 0, 5], [1, 2, 5], [3, 1, 5], [0, 3, 5]], dtype=np.uint32)


def wear_at(p: np.ndarray, centre) -> np.ndarray:
    """A value that changes along the surface: linear, so any point inside a face can be checked."""
    return 0.5 + 2.0 * (p[:, 2] - centre[2])


def colour_at(p: np.ndarray, centre) -> np.ndarray:
    d = p - np.asarray(centre, float)
    return np.column_stack([0.5 + 2.0 * d, np.ones(len(p))])


def octahedron(centre=(0.0, 0.0, 0.0), *, painted: bool = False, at=None):
    c = np.asarray(centre, float)
    p = np.array([[A, 0, 0], [-A, 0, 0], [0, A, 0], [0, -A, 0], [0, 0, A], [0, 0, -A]]) + c
    extra = {"values": {"wear": wear_at(p, c)}, "colors": colour_at(p, c)} if painted else {}
    return mesh(p, OCTA_FACES, crease_deg=30, at=at, **extra)


def drawn(shape):
    """Draw a shape the way a build does, with its free-form buffers stored first."""
    from greenware.record.binary import BinaryReader, BinaryStore

    store = BinaryStore()
    record = store.record_shape(shape)
    _, blob = store.finish("shape")
    return draw_shape(record, binary=BinaryReader(blob))


def edges(mesh_) -> tuple[np.ndarray, np.ndarray]:
    _, ids = np.unique(np.asarray(mesh_.positions, np.float32), axis=0, return_inverse=True)
    t = ids.ravel()[np.asarray(mesh_.indices, int)]
    return t, np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])


def closed(mesh_) -> bool:
    """Every edge, with corners joined by position, is used once each way."""
    _, e = edges(mesh_)
    forward = {tuple(x) for x in e}
    return len(forward) == len(e) and all((b, a) in forward for a, b in forward)


def shells(mesh_) -> int:
    """Connected pieces, with corners joined by position."""
    t, e = edges(mesh_)
    parent = list(range(int(t.max()) + 1))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in e:
        parent[root(a)] = root(b)
    return len({root(i) for i in np.unique(t)})


def volume(mesh_) -> float:
    p, t = mesh_.positions, mesh_.indices.astype(int)
    return float(np.einsum("ij,ij->i", p[t[:, 0]], np.cross(p[t[:, 1]], p[t[:, 2]])).sum() / 6)


def face_normals(mesh_) -> np.ndarray:
    p, t = mesh_.positions, mesh_.indices.astype(int)
    f = np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]])
    return f / np.linalg.norm(f, axis=1, keepdims=True)


def solid(mesh_, *, flat: bool = True) -> float:
    """Closed, facing out, no slivers; on a flat-sided solid, every corner's normal is its face's. Returns
    the volume."""
    assert closed(mesh_), "the result is not closed"
    p, t = mesh_.positions, mesh_.indices.astype(int)
    area = np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1) / 2
    assert area.min() > 1e-10, "a triangle has no area after float32"
    f = face_normals(mesh_)
    corners = mesh_.normals[t]
    assert np.allclose(np.linalg.norm(mesh_.normals, axis=1), 1.0)
    if flat:
        assert np.einsum("ij,ikj->ik", f, corners).min() > 0.999, "a corner's normal leaves its face"
    else:
        assert np.einsum("ij,ij->i", f, corners.sum(axis=1)).min() > 0, "a triangle faces inward"
    return volume(mesh_)


def bounds(mesh_):
    return mesh_.positions.min(axis=0), mesh_.positions.max(axis=0)


def polygon(sides: int, r: float) -> float:
    return sides / 2 * r * r * math.sin(2 * math.pi / sides)


# Two boxes that overlap in a 0.20 x 0.19 x 0.05 block, with no faces in a common plane.
BOX_A = dict(size=(0.30, 0.20, 0.10), at=(0.0, 0.0, 0.0))  # x -0.15..0.15, y -0.10..0.10, z -0.05..0.05
BOX_B = dict(size=(0.20, 0.30, 0.10), at=(0.04, 0.06, 0.05))  # x -0.06..0.14, y -0.09..0.21, z 0..0.10
OVERLAP = 0.20 * 0.19 * 0.05


def two_boxes():
    return box(*BOX_A["size"], at=BOX_A["at"]), box(*BOX_B["size"], at=BOX_B["at"])


def test_overlapping_boxes_join_to_their_union():
    m = draw_shape(join(*two_boxes()).to_record())
    assert solid(m) == pytest.approx(0.006 + 0.006 - OVERLAP, rel=1e-5)
    assert shells(m) == 1
    lo, hi = bounds(m)
    assert np.allclose(lo, [-0.15, -0.10, -0.05], atol=1e-6) and np.allclose(hi, [0.15, 0.21, 0.10], atol=1e-6)


def test_intersect_keeps_only_the_overlap():
    m = draw_shape(intersect(*two_boxes()).to_record())
    assert solid(m) == pytest.approx(OVERLAP, rel=1e-5)
    lo, hi = bounds(m)
    assert np.allclose(lo, [-0.06, -0.09, 0.0], atol=1e-6) and np.allclose(hi, [0.14, 0.10, 0.05], atol=1e-6)
    assert len(m.indices) == 12, "the overlap of two boxes is a box"


def test_disjoint_shapes_join_as_separate_closed_shells():
    m = draw_shape(join(box(0.1, 0.1, 0.1), box(0.1, 0.2, 0.1, at=(0.5, 0, 0))).to_record())
    assert solid(m) == pytest.approx(0.001 + 0.002, rel=1e-5)
    assert shells(m) == 2


def test_several_shapes_join_in_one_call():
    a, b = two_boxes()
    c = box(0.1, 0.1, 0.1, at=(0.0, 0.0, 0.5))
    m = draw_shape(join(a, b, c).to_record())
    assert solid(m) == pytest.approx(0.006 + 0.006 - OVERLAP + 0.001, rel=1e-5)
    assert shells(m) == 2


@pytest.mark.parametrize("sides", [6, 24])
def test_a_round_part_through_a_block(sides):
    block = box(0.30, 0.20, 0.15)
    rod = cylinder(0.04, 0.40, axis="+y", sides=sides, at=(0.05, -0.20, 0.01))
    whole = draw_shape(join(block, rod).to_record())
    assert solid(whole, flat=False) == pytest.approx(0.3 * 0.2 * 0.15 + polygon(sides, 0.04) * 0.20, rel=1e-5)
    core = draw_shape(intersect(block, rod).to_record())
    assert solid(core, flat=False) == pytest.approx(polygon(sides, 0.04) * 0.20, rel=1e-5)
    lo, hi = bounds(core)
    assert lo[1] == pytest.approx(-0.10, abs=1e-6) and hi[1] == pytest.approx(0.10, abs=1e-6)


def test_free_form_parts_join_and_intersect():
    # The octahedron's lower tip sinks 0.08 into the block's top: that much of it is shared.
    cap = drawn(join(octahedron((0, 0, 0.095)), box(0.3, 0.3, 0.15)))
    d = 0.075 - (0.095 - A)
    assert solid(cap) == pytest.approx(0.3 * 0.3 * 0.15 + 4 * A ** 3 / 3 - 2 * d ** 3 / 3, rel=1e-5)
    assert shells(cap) == 1
    # Above z = 0.03, the octahedron is a square pyramid 0.07 high.
    top = drawn(intersect(octahedron(), box(0.3, 0.3, 0.2, at=(0, 0, 0.13))))
    h = A - 0.03
    assert solid(top) == pytest.approx(2 * h ** 3 / 3, rel=1e-5)
    lo, hi = bounds(top)
    assert np.allclose(lo, [-h, -h, 0.03], atol=1e-6) and np.allclose(hi, [h, h, A], atol=1e-6)


def from_octahedron(m) -> np.ndarray:
    """The triangles on the octahedron's slanted faces; the rest lie on the box's planes."""
    f = face_normals(m)
    slanted = np.all(np.abs(np.abs(f) - 1 / math.sqrt(3)) < 1e-4, axis=1)
    level = np.isclose(np.abs(f).max(axis=1), 1.0, atol=1e-6)
    assert np.all(slanted ^ level), "every face is either the octahedron's or the box's"
    return slanted


@pytest.mark.parametrize("op", ["join", "intersect", "cut"])
def test_each_face_keeps_the_values_and_colours_of_the_shape_it_came_from(op):
    centre = (0.0, 0.0, 0.0)
    block = box(0.3, 0.3, 0.2, at=(0, 0, 0.13))  # covers the octahedron above z = 0.03
    build = {"join": join, "intersect": intersect, "cut": cut}[op]
    m = drawn(build(octahedron(centre, painted=True), block))
    t = m.indices.astype(int)
    mine = from_octahedron(m)
    assert mine.any() and (~mine).any()
    ours, theirs = np.unique(t[mine]), np.unique(t[~mine])
    assert set(m.values) == {"wear"} and m.colors is not None
    p = m.positions
    assert np.abs(m.values["wear"][ours] - wear_at(p[ours], centre)).max() < 1e-5
    assert np.abs(m.colors[ours] - colour_at(p[ours], centre)).max() < 1e-5
    assert np.all(m.values["wear"][theirs] == 0.0)
    assert np.all(m.colors[theirs] == 1.0)


def test_an_operand_with_its_own_values_gives_them_to_its_faces():
    block = mesh(*box_corners(0.3, 0.3, 0.2, (0, 0, 0.13)), crease_deg=30, values={"wear": np.full(8, 0.25)})
    m = drawn(cut(octahedron(painted=True), block))
    theirs = np.unique(m.indices.astype(int)[~from_octahedron(m)])
    assert np.allclose(m.values["wear"][theirs], 0.25, atol=1e-6)
    assert np.all(m.colors[theirs] == 1.0)


def box_corners(w, d, h, at):
    x, y, z = w / 2, d / 2, h / 2
    p = np.array([[sx * x, sy * y, sz * z] for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]) + at
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return p, np.array([[a, b, c] for a, b, c, d in quads] + [[a, c, d] for a, b, c, d in quads], np.uint32)


def test_booleans_without_values_or_colours_add_none():
    m = draw_shape(join(*two_boxes()).to_record())
    assert m.values == {} and m.colors is None


def test_booleans_nest():
    a, b = two_boxes()
    # A square hole through box A only, clear of box B.
    m = draw_shape(cut(join(a, b), box(0.05, 0.05, 0.2, at=(-0.10, -0.05, 0.0))).to_record())
    assert solid(m) == pytest.approx(0.006 + 0.006 - OVERLAP - 0.05 * 0.05 * 0.10, rel=1e-5)
    assert shells(m) == 1


def test_a_boolean_is_placed_as_a_whole():
    a, b = two_boxes()
    m = draw_shape(join(a, b, at=(1, 0, 0), turn=(0, 0, 90)).to_record())
    lo, hi = bounds(m)
    # (x, y) turns to (-y, x), then moves 1 along x.
    assert np.allclose(lo, [1 - 0.21, -0.15, -0.05], atol=1e-6) and np.allclose(hi, [1 + 0.10, 0.15, 0.10], atol=1e-6)


def test_a_boolean_is_the_same_each_time():
    shape = intersect(octahedron(painted=True), box(0.3, 0.3, 0.2, at=(0, 0, 0.13)))
    x, y = drawn(shape), drawn(shape)
    assert np.array_equal(x.positions, y.positions) and np.array_equal(x.indices, y.indices)
    assert np.array_equal(x.values["wear"], y.values["wear"]) and np.array_equal(x.colors, y.colors)


DIGEST = """\
import hashlib, sys
sys.path.insert(0, sys.argv[1])
from test_join_intersect import box, cut, drawn, join, octahedron
m = drawn(cut(join(octahedron(painted=True), box(0.3, 0.3, 0.2, at=(0, 0, 0.13))), box(0.05, 0.05, 0.5)))
h = hashlib.sha256()
for a in (m.positions, m.normals, m.uv0, m.indices, m.values["wear"], m.colors):
    h.update(a.tobytes())
print(h.hexdigest())
"""


def test_a_boolean_is_the_same_in_another_process():
    import subprocess
    import sys

    here = str(Path(__file__).resolve().parent)
    runs = {subprocess.run([sys.executable, "-c", DIGEST, here], capture_output=True, text=True, check=True,
                           cwd=here).stdout.strip() for _ in range(2)}
    assert len(runs) == 1 and len(runs.pop()) == 64


def inside_out_cube(half: float, centre, **extra):
    p, t = box_corners(2 * half, 2 * half, 2 * half, centre)
    return mesh(p, t[:, ::-1].copy(), crease_deg=30, **extra)


@pytest.mark.parametrize("op", [join, intersect, cut])
def test_a_shape_wound_inside_out_is_refused(op):
    with pytest.raises(ValueError, match="inside out"):
        drawn(op(box(1, 1, 1), inside_out_cube(0.25, (0.5, 0, 0))))


def test_a_cut_that_only_touches_the_base_leaves_it_as_it_was():
    p, t = box_corners(1, 1, 1, (1, 0, 0))  # its -x face lies on the base's +x face
    tool = mesh(p, t, crease_deg=30, values={"wear": np.full(8, 0.7)}, colors=np.tile([0, 0, 1, 1.0], (8, 1)))
    base = drawn(box(1, 1, 1))
    m = drawn(cut(box(1, 1, 1), tool))
    assert m.values == {} and m.colors is None, "the tool gave values or colours to a face it did not cut"
    assert np.array_equal(m.positions, base.positions) and np.array_equal(m.uv0, base.uv0)
    assert np.array_equal(m.normals, base.normals) and np.array_equal(m.indices, base.indices)


@pytest.mark.parametrize("make", [
    lambda: join(box(1, 1, 1), box(1, 1, 1, at=(1, 1, 0))),
    lambda: join(join(box(1, 1, 1), box(1, 1, 1, at=(1, 1, 0))), box(0.2, 0.2, 0.2, at=(0, 0, 1))),
    lambda: cut(box(2, 2, 1), box(1, 1, 2, at=(0.5, -0.5, 0)), box(1, 1, 2, at=(-0.5, 0.5, 0))),
])
def test_pieces_that_would_meet_only_along_an_edge_are_refused(make):
    with pytest.raises(ValueError, match="along an edge"):
        draw_shape(make().to_record())


def test_colours_given_only_to_the_second_shape_stay_on_its_faces():
    m = drawn(join(box(0.3, 0.3, 0.2, at=(0, 0, 0.13)), octahedron(painted=True)))
    t = m.indices.astype(int)
    mine = from_octahedron(m)
    ours, theirs = np.unique(t[mine]), np.unique(t[~mine])
    assert np.abs(m.colors[ours] - colour_at(m.positions[ours], (0, 0, 0))).max() < 1e-5
    assert np.all(m.colors[theirs] == 1.0) and np.all(m.values["wear"][theirs] == 0.0)


def test_values_and_colours_survive_nested_booleans():
    inner = join(octahedron(painted=True), box(0.3, 0.3, 0.2, at=(0, 0, 0.13)))
    m = drawn(cut(inner, box(0.05, 0.05, 0.5, at=(0.2, 0.2, 0))))  # a hole clear of the octahedron
    t = m.indices.astype(int)
    f = face_normals(m)
    slanted = np.all(np.abs(np.abs(f) - 1 / math.sqrt(3)) < 1e-4, axis=1)
    ours = np.unique(t[slanted])
    assert len(ours) and np.abs(m.values["wear"][ours] - wear_at(m.positions[ours], (0, 0, 0))).max() < 1e-5
    assert np.abs(m.colors[ours] - colour_at(m.positions[ours], (0, 0, 0))).max() < 1e-5


def test_a_value_named_only_by_a_shape_that_left_no_face_is_dropped():
    p = np.array([[A, 0, 0], [-A, 0, 0], [0, A, 0], [0, -A, 0], [0, 0, A], [0, 0, -A]])
    hidden = mesh(p, OCTA_FACES, crease_deg=30, values={"hidden": np.full(6, 0.4)},
                  colors=np.tile([1, 0, 0, 1.0], (6, 1)))
    m = drawn(join(box(1, 1, 1), hidden))  # wholly inside the box
    assert m.values == {} and m.colors is None


def test_a_normal_that_cancels_where_surfaces_meet_takes_its_faces():
    # The cube's given normals point -x and +x at its two ends, so they cancel halfway, on the box's face x = 0.
    p, t = box_corners(0.5, 0.5, 0.5, (0, 0, 0))
    m = drawn(intersect(mesh(p, t, normals=np.column_stack([np.sign(p[:, 0]), np.zeros(8), np.zeros(8)])),
                        box(1, 1, 1, at=(0.5, 0, 0))))
    assert np.allclose(np.linalg.norm(m.normals, axis=1), 1.0)
    tri = m.indices.astype(int)
    f = face_normals(m)
    cube_faces = np.abs(f[:, 0]) < 0.5  # the cube's sides, cut at x = 0; not the box's face there
    lean = np.einsum("ij,ikj->ik", f, m.normals[tri])
    halfway = np.isclose(m.positions[tri][:, :, 0], 0.0, atol=1e-6)
    assert (cube_faces[:, None] & halfway).sum() >= 8
    assert lean[cube_faces[:, None] & halfway].min() > 0, "a corner where the normals cancelled leaves its face"


def test_a_boolean_of_too_many_shapes_or_nested_too_deep_is_refused():
    from greenware.record.limits import LIMITS

    many = [box(0.1, 0.1, 0.1, at=(0.2 * i, 0, 0)) for i in range(LIMITS["boolean_shapes"] + 1)]
    with pytest.raises(ValueError, match=f"{LIMITS['boolean_shapes']}"):
        join(*many)
    with pytest.raises(ValueError, match=f"{LIMITS['boolean_shapes']}"):
        ShapeRecord.model_validate({"kind": "join", "params": {},
                                    "operands": [{"kind": "box", "params": {"size": [1, 1, 1]}}] * len(many)})
    deep = box(1, 1, 1)
    for _ in range(LIMITS["boolean_depth"]):
        deep = join(deep, box(1, 1, 1))
    with pytest.raises(ValueError, match="nested"):
        join(deep, box(1, 1, 1))
    record = {"kind": "box", "params": {"size": [1, 1, 1]}}
    for _ in range(LIMITS["boolean_depth"] + 1):
        record = {"kind": "join", "params": {}, "operands": [record, {"kind": "box", "params": {"size": [1, 1, 1]}}]}
    with pytest.raises(ValueError, match="nested"):
        ShapeRecord.model_validate(record)


def test_join_and_intersect_need_two_shapes():
    for op in (join, intersect):
        with pytest.raises(ValueError, match="at least two"):
            op(box(1, 1, 1))
        with pytest.raises(TypeError, match="shapes such as box"):
            op(box(1, 1, 1), "box")


@pytest.mark.parametrize("record, message", [
    ({"kind": "join", "params": {"smooth": 1}, "operands": [{"kind": "box", "params": {"size": [1, 1, 1]}}] * 2},
     "takes no settings"),
    ({"kind": "intersect", "params": {}, "operands": [{"kind": "box", "params": {"size": [1, 1, 1]}}]},
     "at least two"),
    ({"kind": "join", "params": {}}, "at least two"),
    ({"kind": "box", "params": {"size": [1, 1, 1]}, "operands": [{"kind": "box", "params": {"size": [1, 1, 1]}}]},
     "takes no shapes inside it"),
])
def test_the_record_holds_shapes_only_inside_booleans(record, message):
    with pytest.raises(ValueError, match=message):
        ShapeRecord.model_validate(record)


BLOCKS = Path(__file__).resolve().parent / "fixtures/booleans/blocks.gw.py"


def test_booleans_build_alike_three_ways(workspace):
    shutil.copy2(BLOCKS, workspace / "programs")
    r = three_ways("build", program="programs/blocks.gw.py")
    record = (workspace / r["bundle"] / "blocks.parts.json").read_text(encoding="utf-8")
    assert '"kind": "join"' in record and '"kind": "intersect"' in record and '"kind": "cut"' in record
    b = read_bundle(workspace / r["bundle"])
    by_material = {prim.material: prim for prim in b.levels[0][1]}
    assert set(by_material) == {"wood", "metal", "stone", "plaster"}
    expected = {"wood": 0.006 + 0.006 - OVERLAP, "metal": polygon(24, 0.04) * 0.20,
                "stone": 2 * (A - 0.03) ** 3 / 3, "plaster": 4 * A ** 3 / 3 - 2 * 0.045 ** 3 / 3}
    for name, v in expected.items():
        prim = by_material[name]
        assert closed(prim) and volume(prim) == pytest.approx(v, rel=1e-5), name
    wear = b.sidecar["values"]["wear"]
    assert wear["range"] == pytest.approx([0.0, 0.7], abs=1e-6)
    worn = by_material["plaster"]
    stored = worn.uv_sets[wear["set"]][:, "xy".index(wear["channel"])]
    assert closed(worn) and set(np.round(stored, 6)) == {0.0, 0.625}
    gem = by_material["stone"]
    assert gem.colors is not None and set(np.round(gem.colors[:, 3], 6)) == {1.0}


def test_an_open_operand_is_refused_naming_the_part(workspace):
    (workspace / "programs" / "open.gw.py").write_text(
        "import numpy as np\n\nfrom greenware import Asset, box, join, mesh\n\n\n"
        "def build(p):\n"
        "    a = Asset('open')\n"
        "    a.part(box(1, 1, 1), group='base', material='stone')\n"
        "    sheet = mesh(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]]), np.array([[0, 1, 2]], np.uint32))\n"
        "    a.part(join(box(.5, .5, .5), sheet), group='lid', material='stone')\n"
        "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/open.gw.py")
    assert r["error"]["code"] == "BAD_GEOMETRY"
    assert "part 1 (lid)" in r["error"]["message"] and "not closed" in r["error"]["message"]


def test_an_intersection_that_leaves_nothing_names_the_part(workspace):
    (workspace / "programs" / "apart.gw.py").write_text(
        "from greenware import Asset, box, intersect\n\n\n"
        "def build(p):\n"
        "    a = Asset('apart')\n"
        "    a.part(box(1, 1, 1), group='base', material='stone')\n"
        "    a.part(intersect(box(.1, .1, .1), box(.1, .1, .1, at=(1, 0, 0))), group='lid', material='stone')\n"
        "    return a\n", encoding="utf-8")
    r = three_ways("build", program="programs/apart.gw.py")
    assert r["error"]["code"] == "BAD_GEOMETRY"
    assert "part 1 (lid)" in r["error"]["message"] and "intersect left nothing" in r["error"]["message"]
