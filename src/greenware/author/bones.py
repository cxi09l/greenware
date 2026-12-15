"""Bones (M0-20): the humanoid roles, the test clip's range for each, and a bone's frame.

Pure Python, so the record's schema and the drawing can share it. A bone's role is
optional; the roles are Unity's HumanBodyBones in snake_case (the VRM 0.x set); the test clip bends each bone
through a range set by its role; rings near joints come later.

A bone is a frame: its head is its origin and its own +Z runs along it, head to tail, as a tube grows along its
own +Z. `at` (its head) and `toward` (its direction) are in its parent bone's frame; without `at` it starts at
its parent's tail, without `toward` it carries straight on. Its own X is its parent's X made square to its
direction, so a chain that carries straight on keeps its parent's frame, and legs, spine and head keep X as the
asset's left-right axis; a bone within about 8 degrees of its parent's X takes its parent's Y instead, made
square, for its own Y. The arithmetic is written out element by element so every Python gives the same bits.
"""
from __future__ import annotations

import math

_BODY = ("hips", "spine", "chest", "upper_chest", "neck", "head", "jaw", "left_eye", "right_eye")
_SIDED = ("shoulder", "upper_arm", "lower_arm", "hand", "upper_leg", "lower_leg", "foot", "toes")
_FINGERS = tuple(f"{finger}_{joint}" for finger in ("thumb", "index", "middle", "ring", "little")
                 for joint in ("proximal", "intermediate", "distal"))
ROLES: tuple[str, ...] = (_BODY + tuple(f"{side}_{b}" for side in ("left", "right") for b in _SIDED)
                          + tuple(f"{side}_{f}" for side in ("left", "right") for f in _FINGERS))

# Use asymmetric ranges to reveal sign changes.
_RANGE_OF = {
    "hips": (-10.0, 15.0), "spine": (-15.0, 25.0), "chest": (-10.0, 20.0), "upper_chest": (-10.0, 20.0),
    "neck": (-20.0, 30.0), "head": (-25.0, 35.0), "jaw": (-2.0, 20.0), "eye": (-10.0, 15.0),
    "shoulder": (-10.0, 20.0), "upper_arm": (-40.0, 70.0), "lower_arm": (-5.0, 130.0), "hand": (-45.0, 35.0),
    "upper_leg": (-60.0, 25.0), "lower_leg": (-5.0, 110.0), "foot": (-30.0, 20.0), "toes": (-15.0, 40.0),
    "finger": (-5.0, 80.0),
}
NO_ROLE_RANGE = (-20.0, 35.0)
# After every bone in turn, one pose turns them all at once about a slanted axis in each bone's own frame, so a
# swapped or negated quaternion component shows in any engine.
COMBINED_AXIS = (1.0, 0.5, 0.25)
COMBINED_DEG = 20.0
INFLUENCES = 4  # bones a vertex, as the spec fixes
BLEND = 0.25  # a joint's blend reaches a quarter of the shorter bone's length either side of it
WEIGHT_RULE = "joint-planes-1"


def clip_range(role: str | None) -> tuple[float, float]:
    """The test clip's (low, high) in degrees for a bone with this role."""
    if role is None:
        return NO_ROLE_RANGE
    if role.endswith("_eye"):
        return _RANGE_OF["eye"]
    if role.endswith(_FINGERS):
        return _RANGE_OF["finger"]
    for side in ("left_", "right_"):
        if role.startswith(side):
            return _RANGE_OF[role[len(side):]]
    return _RANGE_OF[role]


def _unit(v: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / n, v[1] / n, v[2] / n)


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _square(v, z) -> tuple[float, float, float]:
    """v made square to the unit z, then unit."""
    d = _dot(v, z)
    return _unit((v[0] - d * z[0], v[1] - d * z[1], v[2] - d * z[2]))


def local_axes(toward: tuple[float, float, float] | None) -> tuple[tuple, tuple, tuple]:
    """A bone's own X, Y and Z in its parent's frame, from its direction there (None: straight on)."""
    if toward is None:
        return (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    z = _unit(toward)
    if abs(z[0]) > 0.99:  # within about 8 degrees of the parent's X: square the parent's Y instead
        y = _square((0.0, 1.0, 0.0), z)
        x = _cross(y, z)
    else:
        x = _square((1.0, 0.0, 0.0), z)
        y = _cross(z, x)
    return x, y, z


def local_frame(at, toward, parent_length: float) -> list[list[float]]:
    """The bone's 4x4 frame in its parent's frame (columns: its own X, Y, Z and its head)."""
    x, y, z = local_axes(None if toward is None else tuple(float(c) for c in toward))
    head = (0.0, 0.0, float(parent_length)) if at is None else tuple(float(c) for c in at)
    return [[x[0], y[0], z[0], head[0]], [x[1], y[1], z[1], head[1]], [x[2], y[2], z[2], head[2]],
            [0.0, 0.0, 0.0, 1.0]]
