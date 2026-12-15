"""Rig controls are usable on plain points before an author builds a bundle."""
import numpy as np
import pytest

from greenware.motion import Skeleton, deform, rotate, swing, two_bone


def test_bend_direction_length_and_skinning_in_world_axes():
    rig = Skeleton(("root", "first", "second", "tip"), (None, "root", "first", "second"),
                   [[0., 0., 0.], [1., 2., 3.], [1., 2., 2.], [1., 2., 1.]])
    goal = (1., 2., 1.5)
    for s in (-1, 1):
        bend = two_bone(*rig.pivots[1:], target=goal, pole=(1., 2. + s, 2.))
        assert not bend.fallback and bend.error_m < 1.e-10
        np.testing.assert_allclose(bend.joint, [1., 2. + s * np.sqrt(1. - .75**2), 2.25])
        q = dict(first=bend.upper, second=bend.lower)
        matrices = rig.pose(q)
        np.testing.assert_allclose(rig.joints(matrices)[2:], [bend.joint, goal])
        np.testing.assert_allclose(deform(rig.pivots[2:], [[1, 2], [2, 3]], [[.35, .65], [.9, .1]],
                                          matrices), [bend.joint, goal])
        root = rotate([1., 2., -4.], 79)
        moved = rig.pose(dict(q, root=root), {"root": (.5, 1., 0.)})
        np.testing.assert_allclose(rig.joints(moved)[3], root @ goal + [.5, 1., 0.])


def test_unreachable_collinear_fold_and_opposite():
    origin = [0., 0., 0.]
    for length, target, expected in [(1., origin, origin), (2., origin, [1., 0., 0.]),
                                     (1., [-4., 0., 0.], [-2., 0., 0.])]:
        a = np.array([length, 0., 0.])
        b = np.array([1., 0., 0.])
        bend = two_bone(origin, a, a + b, pole=origin, target=target)
        assert bend.fallback
        np.testing.assert_allclose(bend.tip, expected)
        np.testing.assert_allclose(bend.upper @ (a + bend.lower @ b), expected, atol=1.e-10)
        assert bend.error_m == pytest.approx(np.linalg.norm(np.subtract(target, expected)))


def test_random_bind_and_target_lengths():
    rng = np.random.default_rng(190)
    for root, joint, tip, target, pole in rng.normal(size=(80, 5, 3)):
        f = two_bone(root, joint, tip, target=target, pole=pole)
        np.testing.assert_allclose(root + f.upper @ (joint - root), f.joint, atol=1.e-9)
        np.testing.assert_allclose(f.joint + f.upper @ f.lower @ (tip - joint), f.tip, atol=1.e-9)
        a, b = np.linalg.norm(root - joint), np.linalg.norm(tip - joint)
        length = np.linalg.norm(root - target)
        assert f.error_m == pytest.approx(max(length - a - b, abs(a - b) - length, 0.), abs=1.e-9)


def test_bend_and_skin_refuse_bad_inputs():
    with pytest.raises(ValueError, match="length"):
        two_bone([0.]*3, [0.]*3, [1.]*3, target=[1.]*3, pole=[2.]*3)
    with pytest.raises(ValueError):
        Skeleton(["a", "b"], ["b", "a"], np.zeros((2, 3)))
    rig = Skeleton(["a"], [None], [[1., 2., -1.]])
    with pytest.raises(ValueError, match="Unknown"):
        rig.pose({"b": np.eye(3)})
    with pytest.raises(ValueError, match="orthogonal"):
        rig.pose({"a": -np.eye(3)})
    with pytest.raises(ValueError):
        deform(rig.pivots, [[-1]], [[1.]], rig.pose())
    with pytest.raises(ValueError):
        deform(rig.pivots, [[0]], [[.98]], rig.pose())
    with pytest.raises(ValueError):
        rotate([0., 0., 0.], 40.)
    with pytest.raises(ValueError):
        rotate([0., 0., 1.], float("nan"))


def test_hanging_hinge_tracks_acceleration_and_settles():
    times = np.linspace(0., 3., 181)
    m = np.tile(np.eye(4), (len(times), 1, 1))
    opts = dict(pivot=[0., 0., 0.], tip=[0., 0., -.12], axis=[1., 0., 0.],
                frequency=3., damping=.48, limits=(-4., 10.))
    rest = swing(times, m, **opts)
    assert np.all(rest == 0.)
    m[:, 1, 3] = times * .31
    np.testing.assert_allclose(swing(times, m, **opts), 0., atol=1.e-8)
    m[:, 1, 3] = .125 * (1. - np.cos(np.pi * np.clip(times / .26, 0., 1.)))
    angles = swing(times, m, **opts)
    assert angles.min() == pytest.approx(-4.)
    assert 5. < angles.max() <= 10.
    assert angles[1] < 0. and abs(angles[-1]) < .001
    assert np.max(abs(swing(times, m, **dict(opts, gain=.05)))) < 3.
    under = swing(times[::2], m[::2], **opts)
    np.testing.assert_allclose(under[20:], angles[40::2], atol=.5)


def test_hanging_hinge_reports_invalid_drive():
    t = np.arange(5, dtype=float)
    m = np.tile(np.eye(4), (len(t), 1, 1))
    opts = dict(pivot=[0., 0., 0.], tip=[0., 0., -1.], axis=[1., 0., 0.])
    for extra in (dict(axis=[0., 0., 1.]), dict(frequency=0.), dict(limits=(1., 2.)), dict(gain=np.inf)):
        with pytest.raises(ValueError):
            swing(t, m, **{**opts, **extra})
    with pytest.raises(ValueError):
        swing(-t, m, **opts)
    with pytest.raises(ValueError):
        swing(t, m[:-1], **opts)


def test_packed_or_rounded_shares_cannot_fake_a_normalised_row():
    for row in [np.float16([[.1, .9]]), np.uint64([[2**64 - 1, 2]])]:
        with pytest.raises(ValueError, match="Weights"):
            deform([[10., 0., 0.]], [[0, 0]], row, np.eye(4)[None])
