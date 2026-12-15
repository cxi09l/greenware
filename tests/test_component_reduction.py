"""Neutral numerical regressions for component loss and local retries."""
from types import SimpleNamespace

import numpy as np
import pytest

from greenware.draw.mesh import Mesh
from greenware.levels import meshopt
from greenware.levels.guided import guided_reduce, guided_reduce_many


def _beads():
    # Three disjoint closed shells in one indexed material. Two are small
    # relative to the bounding box and far from the central sphere.
    theta = np.arange(12) * np.pi / 6
    lat = np.linspace(-1.22, 1.22, 6)[:, None]
    rings = np.stack([np.cos(lat)*np.cos(theta), np.cos(lat)*np.sin(theta),
                      np.sin(lat)+np.zeros_like(theta)], axis=-1)
    n = np.vstack([rings.reshape(-1, 3), [0., 0., -1.], [0., 0., 1.]])
    j = np.arange(72).reshape(6, 12)
    a, b = j[:-1], np.roll(j, -1, 1)[:-1]
    strip = np.stack([a, b, b+12, a, b+12, a+12], axis=-1).reshape(-1, 3)
    f = np.vstack([strip, np.column_stack([np.roll(j[0], -1), j[0], np.full(12, 72)]),
                   np.column_stack([j[-1], np.roll(j[-1], -1), np.full(12, 73)])])
    xyz = np.vstack([n*.04, n*.0008+[.16, 0., 0.], n*.003+[.16, .12, 0.]])
    faces = np.vstack([f+i*len(n) for i in range(3)]).astype(np.uint32)
    return dict(positions=xyz, indices=faces, normals=np.tile(n, (3, 1)),
                uv0=np.zeros((len(xyz), 2)), joints=np.zeros((len(xyz), 1), int),
                weights=np.ones((len(xyz), 1)), poses=np.eye(4)[None, None], fraction=.15, error=.03)


def _mesh(args):
    return Mesh(**{k: args[k] for k in ('positions', 'normals', 'uv0', 'indices')})


def _has_three(xyz):
    assert np.any(xyz[:, 0] < .06)
    assert np.any((xyz[:, 0] > .14) & (xyz[:, 1] < .01))
    assert np.any(xyz[:, 1] > .1)


def test_removing_a_complete_closed_component_is_not_a_valid_reduction():
    args = _beads()
    mesh = _mesh(args)
    assert meshopt._safe(mesh, mesh.indices)
    assert not meshopt._safe(mesh, mesh.indices[:-144])
    assert not meshopt._safe(mesh, mesh.indices[:144])


def test_ordinary_and_guided_reducers_keep_each_separate_shell():
    args = _beads()
    rule = SimpleNamespace(simplify=args['fraction'], error=args['error'])
    (plain, _), = meshopt.reduce_parts([(_mesh(args), rule)], 1)
    _has_three(plain.positions[plain.indices.ravel()])
    result = guided_reduce(**args)
    _has_three(args['positions'][result.original_indices.ravel()])


def _sheet(split=False, ripple=0.):
    n = 24
    u, v = np.meshgrid(np.arange(n+1)/n, np.arange(n+1)/n)
    row = np.arange(u.size, dtype=np.uint32).reshape(u.shape)
    lo = row[:-1, :-1, None, None]
    faces = lo + np.array([[0, 1, n+2], [0, n+2, n+1]], dtype=np.uint32)
    positions = np.column_stack([u.ravel(), v.ravel(), np.zeros(u.size)])
    uv = np.column_stack([u.ravel(), (v+ripple*np.sin(36.*u)).ravel()])
    if ripple:
        x, y = positions[:, 0], positions[:, 1]
        positions[:, 2] = .018*np.sin(11*x+5*y) + .014*np.sin(13*y)
    if split:
        # Both sides use the same position and a different chart coordinate.
        seam = row[:, n//2]
        right = faces[:, n//2:]
        cut = right % (n+1) == n//2
        right[cut] = len(positions)+right[cut]//(n+1)
        positions = np.concatenate([positions, positions[seam]])
        uv = np.concatenate([uv, uv[seam]])
        uv[u.size:, 0] += 1.
        uv[:u.size, 0][u.ravel() > .5] += 1.
    return dict(positions=positions, indices=faces.reshape(-1, 3), normals=np.tile([0., 0., 1.], (len(uv), 1)),
                joints=np.zeros((len(uv), 1), int), weights=np.ones((len(uv), 1)), uv0=uv,
                poses=np.eye(4)[None, None], fraction=.2, error=.18)


def test_closed_component_cannot_disappear_beside_a_preserved_open_border():
    m = _mesh(_beads())
    m.indices = m.indices[1:]
    assert meshopt._safe(m, m.indices)
    assert not meshopt._safe(m, m.indices[:-144])
    assert not meshopt._safe(m, m.indices[1:])


def test_one_clean_shell_reduces_and_unused_source_rows_do_not_count():
    args = _beads()
    args.update(indices=args["indices"][:144], fraction=.5)
    result = guided_reduce(**args)
    assert result.fraction < .7
    assert result.attempts == ("accepted",)
    assert meshopt._safe(_mesh(args), result.original_indices)


def test_local_retry_keeps_the_lost_shells_and_reduces_the_rest():
    data = _beads()
    result = guided_reduce(**data, local_retries=5)
    assert result.attempts[0] == "topology"
    assert result.attempts[-1] == "accepted"
    assert result.fraction < 1
    _has_three(data["positions"][result.original_indices.ravel()])
    assert meshopt._safe(_mesh(data), result.original_indices)


def test_pin_on_one_uv_chart_holds_the_incident_faces_on_both_copies():
    args = _sheet(split=True)
    xyz = args["positions"]
    pin = int(np.flatnonzero(np.all(xyz == [.5, .5, 0.], axis=1))[0])
    copies = np.flatnonzero(np.all(xyz == xyz[pin], axis=1))
    assert len(copies) == 2
    f = args["indices"]
    keep = f[np.isin(f, copies).any(axis=1)]
    result = guided_reduce(**args, pinned=[pin], local_retries=6)
    assert result.fraction < .5
    new = set(map(tuple, result.original_indices))
    assert all(tuple(tri) in new for tri in keep)
    original = guided_reduce(**args, pinned=np.unique(f))
    assert original.fraction == 1.
    np.testing.assert_array_equal(original.original_indices, f)


def test_local_uv_retry_preserves_orientation_and_batch_order():
    chart = _sheet(ripple=.035)
    chart.update(fraction=.12, local_retries=8)
    shell = _beads()
    shell.update(indices=shell["indices"][:144], fraction=.5)
    first, second = guided_reduce_many([chart, shell])
    assert first.attempts[0] == "uv"
    assert first.attempts[-1] == "accepted"
    assert first.fraction < .5
    uv = chart["uv0"][first.original_indices]
    assert (np.linalg.det(uv[:, 1:]-uv[:, :1]) > 0).all()
    assert second.fraction < .7 and second.attempts == ("accepted",)


def test_retry_rechecks_the_full_skin_and_obeys_the_retry_limit():
    args = _sheet(ripple=.01)
    p = args["positions"]
    influence = .5 + .49 * np.sin(36 * p[:, 0])
    poses = np.broadcast_to(np.eye(4), (1, 2, 4, 4)).copy()
    poses[0, 1, 1, 3] = .03
    args.update(fraction=.12, uv0=p[:, :2], pose_weight=.001, poses=poses,
                joints=np.tile([0, 1], (len(p), 1)), weights=np.c_[1-influence, influence])
    first, second = guided_reduce_many([{**args, "local_retries": n} for n in (1, 8)])
    assert len(first.attempts) == 3 and first.attempts[-1] == "retained"
    np.testing.assert_array_equal(first.original_indices, args["indices"])
    assert "pose 0" in second.attempts and second.attempts[-1] == "accepted"
    assert second.fraction < .4
    for dtype in (np.float32, np.float64):
        moved = p.astype(dtype)
        moved[:, 1] += influence.astype(dtype) * dtype(.03)
        tri = moved[second.original_indices, :2]
        assert (np.linalg.det(tri[:, 1:] - tri[:, :1]) > 0).all()


def test_pins_must_reference_used_rows():
    data = _beads()
    data.update(indices=data["indices"][:144])
    with pytest.raises(ValueError, match="pinned"):
        guided_reduce(**data, pinned=[75])


def test_vertex_membership_and_genus_are_checked_per_component():
    # A triangulated torus and a tetrahedron both have one closed shell.
    # Their Euler characteristics differ. The surviving source rows are
    # the first four in either case.
    t = np.arange(16).reshape(4, 4)
    u = np.roll(t, -1, 1)
    v = np.roll(t, -1, 0)
    w = np.roll(u, -1, 0)
    torus = np.stack([t, u, w, t, w, v], axis=-1).reshape(-1, 3)
    tetra = np.array([[0, 1, 2], [1, 0, 3], [2, 1, 3], [0, 2, 3]])
    mesh = SimpleNamespace(positions=np.empty((16, 3)), indices=torus)
    lost = meshopt._changed_components(mesh, tetra, (mesh.positions, torus), (mesh.positions[:4], tetra))
    np.testing.assert_array_equal(lost, np.arange(16))

    # Two closed tetrahedra, before and after. Their index sets now
    # connect opposite members, despite unchanged counts and genus.
    source = np.vstack([tetra, tetra+4])
    target = np.where(source == 0, 4, np.where(source == 4, 0, source))
    mesh = SimpleNamespace(positions=np.empty((8, 3)), indices=source)
    lost = meshopt._changed_components(mesh, target, (mesh.positions, source), (mesh.positions, target))
    np.testing.assert_array_equal(lost, np.arange(8))


@pytest.mark.parametrize("pins", [[-1], [9000], [[1]], [True], [2, True], (np.bool_(False), 2),
                                  np.array([True, False]), [1.5], "3"])
def test_reject_invalid_pins(pins):
    with pytest.raises(ValueError, match="pinned"):
        guided_reduce(**_sheet(), pinned=pins)


@pytest.mark.parametrize("count", [-1, 9, 1.5, True])
def test_reject_invalid_local_retry_count(count):
    with pytest.raises(ValueError, match="local_retries"):
        guided_reduce(**_sheet(), local_retries=count)
