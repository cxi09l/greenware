"""Numeric checks on a strip, a split sleeve and a folded panel. No drawing or engine."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from greenware.draw.mesh import Mesh
from greenware.levels import meshopt
from greenware.levels.guided import guided_reduce, guided_reduce_many
from greenware.record.weights import quantised


_PIVOTS = {"strip": (0.,), "sleeve": (-.056, .056), "panel": (-.045, .06)}
_TURNS = {"strip": (65.,), "sleeve": (55., -72.), "panel": (50., 35.)}


def _pose(kind, turns):
    # A child's own turn around the bind joint follows its parent's motion.
    matrices = [np.eye(4)]
    for z, angle in zip(_PIVOTS[kind], turns, strict=True):
        c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
        matrices.append(matrices[-1] @ [[1, 0, 0, 0], [0, c, -s, z*s], [0, s, c, z*(1-c)], [0, 0, 0, 1]])
    return np.array(matrices)


def _fixture(kind):
    width, height = {"strip": (16, 36), "sleeve": (24, 40), "panel": (24, 36)}[kind]
    u, v = np.meshgrid(np.linspace(0, 1, width+1), np.linspace(0, 1, height+1))
    z = (v - .5) * .32
    if kind == "sleeve":
        angle = u * 2*np.pi
        angle[:, -1] = 0.  # identical points at U=0 and U=1
        x, y = .019*np.cos(angle), .015*np.sin(angle)
        normal = np.stack([np.cos(angle)/.019, np.sin(angle)/.015, np.zeros_like(z)], axis=2)
    else:
        x, y = .10*(u-.5), np.zeros_like(z)
        if kind == "panel":
            y = .0055*np.sin(3.8*np.pi*u + .19*np.sin(4.2*v+.3)) + .002*np.sin(13.*v + 10.*u)
            y += .0035*np.exp(-((v-.68-.06*np.cos(u*5))/.073)**2)
        points = np.stack([x, y, z], axis=2)
        normal = np.cross(np.gradient(points, axis=1), np.gradient(points, axis=0))
    normal /= np.linalg.norm(normal, axis=2, keepdims=True)
    first = np.arange(u.size, dtype=np.uint32).reshape(u.shape)[:-1, :-1].reshape(-1, 1, 1)
    faces = first + np.array([[0, 1, width+2], [0, width+2, width+1]], dtype=np.uint32)
    t = np.clip((z.ravel()[:, None] - _PIVOTS[kind])/.08 + .5, 0., 1.)
    w = -np.diff(np.column_stack([np.ones(u.size), t*t*(3-2*t), np.zeros(u.size)]), axis=1)
    joints, weights = quantised(w, np.arange(w.shape[1]))
    turns = np.asarray(_TURNS[kind])
    return dict(positions=np.stack([x, y, z], axis=2).reshape(-1, 3), indices=faces.reshape(-1, 3),
                normals=normal.reshape(-1, 3), uv0=np.column_stack([u.ravel(), v.ravel()]),
                joints=joints, weights=weights, poses=np.array([_pose(kind, turns), _pose(kind, -turns)]),
                fraction=.28, error=.03)


def _source(data):
    return Mesh(**{k: data[k] for k in ("positions", "indices", "normals", "uv0", "joints", "weights")})


def _ordinary(mesh):
    rule = SimpleNamespace(simplify=.28, error=.03)
    (plain, _), = meshopt.reduce_parts([(mesh, rule)], 1)
    return plain


def _bent(mesh, pose):
    turns = (pose[mesh.joints]*mesh.weights[:, :, None, None]).sum(axis=1)
    p = np.einsum("vij,vj->vi", turns[:, :3, :3], mesh.positions) + turns[:, :3, 3]
    n = np.einsum("vij,vj->vi", turns[:, :3, :3], mesh.normals)
    a, b, c = p[mesh.indices].transpose(1, 0, 2)
    cosine = np.sum(np.cross(b-a, c-a)*n[mesh.indices].sum(axis=1), axis=1)
    return p, int(np.count_nonzero(cosine <= 0))


def test_a_flat_strip_keeps_its_bend_at_an_unseen_angle_and_the_source_stays_intact():
    data = _fixture("strip")
    original = _source(data)
    saved = {k: v.copy() for k, v in data.items() if isinstance(v, np.ndarray)}
    ordinary = _ordinary(original)
    # UV and normals can be omitted when only positions and weights are available.
    result = guided_reduce(data["positions"], data["indices"], joints=data["joints"],
                           weights=data["weights"], poses=data["poses"][:, :, :3], fraction=.28)
    for k, v in saved.items():
        np.testing.assert_array_equal(data[k], v)
    np.testing.assert_array_equal(result.original_indices, result.vertex_ids[result.indices])
    assert len(result.indices) == ordinary.triangles < original.triangles * .281
    assert result.fraction == len(result.indices) / original.triangles
    assert result.attempts[-1] == "accepted"
    assert 0 <= result.error_m <= .32 * .03
    angle = _pose("strip", (82.,))
    profile = _bent(original, angle)[0].reshape(37, 17, 3)[:, 0, 1:]

    def drift(mesh):
        # The original strip's section at every V is known exactly.
        v = mesh.uv0[mesh.indices, 1].mean(axis=1)
        target = np.column_stack([np.interp(v, np.linspace(0, 1, 37), axis) for axis in profile.T])
        centres = _bent(mesh, angle)[0][mesh.indices].mean(axis=1)
        return np.linalg.norm(target - centres[:, 1:], axis=1).max()

    assert drift(ordinary) > .001
    assert drift(replace(original, indices=result.original_indices)) < .00001


def test_batched_sleeve_and_fold_keep_split_rows_open_borders_and_facing(monkeypatch):
    calls = []
    invoke = meshopt.invoke

    def recording(jobs):
        calls.append(len(jobs))
        return invoke(jobs)

    monkeypatch.setattr(meshopt, "invoke", recording)
    assert guided_reduce_many([]) == [] and not calls
    sleeve, panel = _fixture("sleeve"), _fixture("panel")
    a, b = guided_reduce_many([sleeve, panel])
    assert calls[0] == 2
    for kind, data, result, unseen in (("sleeve", sleeve, a, (60., 55.)), ("panel", panel, b, (-60., 44.))):
        source = _source(data)
        ordinary = _ordinary(source)
        low = replace(source, indices=result.original_indices)
        assert low.triangles == ordinary.triangles < source.triangles * .281
        assert _bent(ordinary, _pose(kind, unseen))[1] > 0
        for pose in [*data["poses"], _pose(kind, unseen)]:
            assert _bent(low, pose)[1] == 0
        u, v = data["uv0"].T
        original_border = (v == 0.) | (v == 1.)
        if kind == "panel":
            original_border |= (u == 0.) | (u == 1.)
        assert np.isin(np.flatnonzero(original_border), result.vertex_ids).all()
        uv = data["uv0"][result.original_indices]
        sides = uv[:, 1:] - uv[:, :1]
        assert np.all(np.linalg.det(sides) > 1e-12)
    rows = a.vertex_ids
    seam = [rows[sleeve["uv0"][rows, 0] == side] for side in (0, 1)]
    left, right = [ix[np.argsort(sleeve["uv0"][ix, 1])] for ix in seam]
    assert len(left) > 2 and len(left) == len(right)
    for key in ("positions", "normals", "joints", "weights"):
        np.testing.assert_array_equal(sleeve[key][left], sleeve[key][right])


def test_slot_order_mirrored_chart_and_mismatched_motion_budget():
    data = _fixture("sleeve")
    data["uv0"][:, 0] *= -1
    data["fraction"] = .18
    other = dict(data, joints=data["joints"][:, ::-1], weights=data["weights"][:, ::-1])
    a, b = guided_reduce_many([data, other])
    np.testing.assert_array_equal(a.vertex_ids, b.vertex_ids)
    np.testing.assert_array_equal(a.indices, b.indices)
    assert a.attempts == b.attempts
    assert a.attempts[-1] == "accepted" and a.fraction < .5
    uv = data["uv0"][a.original_indices]
    assert np.all(np.linalg.det(uv[:, 1:] - uv[:, :1]) < 0)


def test_unreducible_border_returns_the_original_index_space_and_reports_the_limit():
    data = _fixture("strip")
    data["indices"] = np.array([[0, 1, 18], [0, 18, 17]])
    r = guided_reduce(**data)
    assert r.attempts[-1] == "retained" and r.fraction == 1 and r.error_m == 0
    np.testing.assert_array_equal(r.vertex_ids, np.arange(len(data["positions"])))
    np.testing.assert_array_equal(r.indices, data["indices"])


@pytest.mark.parametrize("frequency,travel", [(221, .0034925526101694912), (122, .012252252129729736)])
def test_pose_guard_checks_both_rounding_and_blending_in_float32(frequency, travel):
    # A thin candidate triangle can face forward in double precision and
    # turn over when the same pose reaches a float32 vertex buffer.
    data = _fixture("strip")
    p = data["positions"]
    v = np.round(127.5 + 120 * np.sin(frequency*p[:, 0])) / 255.
    pose = np.broadcast_to(np.eye(4), (1, 2, 4, 4)).copy()
    pose[0, 1, 2, 3] = travel
    weights = np.column_stack([1.-v, v])
    data.update(joints=np.tile([0, 1], (len(p), 1)), weights=weights, poses=pose, pose_weight=.001)
    result = guided_reduce(**data)

    def bend(dtype):
        bind, shares, delta = p.astype(dtype), weights.astype(dtype), pose[0, 1, :3, 3].astype(dtype)
        return bind * shares[:, :1] + (bind + delta) * shares[:, 1:]

    for points in (bend("f8"), bend("f8").astype("f4"), bend("f4")):
        for faces in (data["indices"], result.original_indices):
            a, b, c = points[faces].transpose(1, 0, 2)
            assert np.all(-np.cross(b-a, c-a)[:, 1] > 0)


def test_attributes_share_the_32_channel_limit_without_displacing_values():
    data = _fixture("strip")
    count = len(data["positions"])
    data["colors"] = np.ones((count, 4))
    data["values"] = {str(i): np.zeros(count) for i in range(17)}
    assert guided_reduce(**data).fraction < 1.
    data["values"]["extra"] = np.zeros(count)
    with pytest.raises(ValueError, match="32 attribute channels"):
        guided_reduce(**data)


@pytest.mark.parametrize("field,value", [
    ("positions", np.inf), ("indices", -1), ("uv0", np.nan), ("weights", .25), ("joints", 999),
    ("poses", 1.2), ("fraction", 0.), ("error", 1.), ("pose_weight", False),
])
def test_invalid_inputs_are_rejected_before_reduction(field, value):
    data = _fixture("strip")
    if field in ("fraction", "error", "pose_weight"):
        data[field] = value
    else:
        data[field] = data[field].astype(int if field in ("joints", "indices") else float)
        data[field].flat[0] = value
    with pytest.raises(ValueError, match=field):
        guided_reduce(**data)
