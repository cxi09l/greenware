"""Bake limited secondary rotation for a hinge such as a hanging strap or flap."""
from __future__ import annotations

import math

import numpy as np

from .ik import _array, _vector, _unit


def _scalar(value, field):
    x = np.asarray(value)
    if x.ndim or x.dtype.kind not in "fiu" or not np.isfinite(x):
        raise ValueError(f"{field} must be a finite number")
    return float(x)


def swing(times, parent, *, pivot, tip, axis, frequency=3., damping=.58,
          limits=(-25., 25.), gravity=(0., 0., -9.81), gain=1.) -> np.ndarray:
    """Return one angle in degrees per frame about a rest-space hinge.

    Give increasing sample times (seconds), the parent's bind-to-posed
    4x4 matrices, rest pivot and end point (metres), rest hinge direction
    and bounds in degrees. Frequency in hertz, damping as a fraction
    of critical. The small-angle response is driven by gravity and the
    acceleration of the point if rigid. The first frame starts at rest.
    Use a short lead-in for a looping clip. This is a constrained spring,
    with no self-collision, air drag, stretch or contact detection.
    """
    from .bind import _matrices, _rotations

    t = np.asarray(times)
    if t.ndim != 1 or t.dtype.kind not in "iuf" or len(t) < 3 or not np.isfinite(t).all():
        raise ValueError("Give at least three finite sample times")
    t = t.astype(np.float64)
    dt = np.diff(t)
    if not np.isfinite(dt).all() or dt.min() < 1.e-8:
        raise ValueError("Time must increase by at least 1.e-8 seconds")
    m = _matrices(parent)
    if len(m) != len(t):
        raise ValueError("Supply one parent transform per time")
    r = _rotations(m[:, :3, :3], "parent")
    axis = _vector(axis, "axis")
    if np.linalg.norm(axis) < 1.e-12:
        raise ValueError("Give a non-zero hinge axis")
    axis = _unit(axis)
    tip = _vector(tip, "tip")
    arm = np.cross(axis, tip - _vector(pivot, "pivot"))
    radius_squared = arm @ arm
    if radius_squared <= 1.e-20:
        raise ValueError("The tip must lie away from the hinge axis")
    frequency = _scalar(frequency, "frequency")
    damping = _scalar(damping, "damping")
    gain = _scalar(gain, "gain")
    bounds = _array(limits, "limits", (2,))
    if bounds.ndim != 1 or bounds[0] > 0. or bounds[1] < 0.:
        raise ValueError("The two hinge limits must include zero")
    if frequency <= 0. or damping < 0. or gain < 0.:
        raise ValueError("Use positive frequency and non-negative damping and gain")
    # Constant acceleration from the neighbouring segment velocities, also
    # on uneven samples. Rotation of the mount contributes to this drive.
    at = r @ tip + m[:, :3, 3]
    acceleration = np.diff(np.diff(at, axis=0) / dt[:, None], axis=0) * (2. / (t[2:] - t[:-2]))[:, None]
    acceleration = np.pad(acceleration, ((1, 1), (0, 0)), mode="edge")
    force = _vector(gravity, "gravity") - acceleration
    drive = gain * np.einsum("ij,ij->i", r @ arm, force) / radius_squared
    # Implicit midpoint integration, linearly interpolated drive and an
    # inelastic stop. Playback is an ordinary rotation, even at a hard stop.
    low, high = np.deg2rad(bounds)
    rate = 2. * math.pi * frequency
    drag, spring = 2. * damping * rate, rate * rate
    if not np.isfinite([spring, drag]).all() or not np.isfinite(drive).all():
        raise ValueError("Hinge drive is out of range")
    result = np.zeros(len(t))
    angle = speed = 0.
    for i, h in enumerate(dt, start=1):
        avg = (drive[i - 1] + drive[i]) * .5
        mid = (speed + .5 * h * (avg - angle * spring)) / (1. + .5 * h * drag + .25 * h * h * spring)
        angle += h * mid
        speed = 2. * mid - speed
        if angle >= high:
            angle, speed = high, min(0., speed)
        if angle <= low:
            angle, speed = low, max(0., speed)
        result[i] = angle
    if not np.isfinite(result).all():
        raise ValueError("Hinge result is out of range")
    return np.rad2deg(result)
