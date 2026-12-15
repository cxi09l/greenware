"""A camera of the author's own: one resolved view, and where a point lands in its picture.

A resolved view is a dict in the asset's frame (metres, Z up, front -Y): `eye`, `target`, `up`, then `fov_deg`
(the vertical field of view, perspective) or `ortho_height` (metres, orthographic), `size` as [width, height] in
pixels, and a `label`. A view draws what lies in front of its eye, perspective or orthographic.

Pure NumPy. Nothing here opens a graphics device, so the calling process can resolve, project and fit.
`project` works with dot products on the view's own axes; `clip_matrix` is the matrix the renderer draws with.
The two are written apart on purpose, so a picture drawn through one can be checked against the other.
"""
from __future__ import annotations

import math

import numpy as np

# The direction from a thing toward the camera, by name, in the asset's frame. The asset's front is -Y and its
# right side is +X, as on the review sheet.
SIDES = {
    "front": (0.0, -1.0, 0.0),
    "back": (0.0, 1.0, 0.0),
    "left": (-1.0, 0.0, 0.0),
    "right": (1.0, 0.0, 0.0),
    "top": (0.0, 0.0, 1.0),
    "bottom": (0.0, 0.0, -1.0),
}
CORNERS = ("front_left", "front_right", "back_left", "back_right")
CORNER_RISE_DEG = 25.0  # a named corner looks down on the thing from this far above level
DIRECTIONS = (*SIDES, *CORNERS)

DEFAULT_FOV_DEG = 40.0
FIT_FILL = 0.9  # a fitted thing reaches this share of the frame's tighter side
STRAIGHT = 0.999  # |cos| of the angle to the Z axis past which a view counts as straight up or down
PLANE_RATIO = 1e-4  # near plane as a share of the far plane: the eye may sit inside the asset
HOLD_SHARE = 0.5  # near is at most this share of the depth of the nearest point of the thing a view aims at
MIN_NEAR_M = 1e-4  # the nearest a perspective view draws: a surface nearer the eye than 0.1 mm is cut away


def unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    return v / np.linalg.norm(v)


def direction(name: str) -> np.ndarray:
    """A named direction from the thing toward the camera. A corner is raised 25 degrees."""
    if name in SIDES:
        return np.array(SIDES[name])
    first, second = name.split("_")
    level = unit(np.array(SIDES[first]) + np.array(SIDES[second]))
    rise = math.radians(CORNER_RISE_DEG)
    return level * math.cos(rise) + np.array([0.0, 0.0, math.sin(rise)])


def looks_straight(eye, target) -> str | None:
    """'down' or 'up' when the view runs along the Z axis, else None."""
    forward = unit(np.asarray(target, dtype=float) - np.asarray(eye, dtype=float))
    if abs(forward[2]) < STRAIGHT:
        return None
    return "down" if forward[2] < 0 else "up"


def axes(eye, target, up) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The view's right, up and back (from the target toward the eye), each of unit length."""
    back = unit(np.asarray(eye, dtype=float) - np.asarray(target, dtype=float))
    right = unit(np.cross(np.asarray(up, dtype=float), back))
    return right, np.cross(back, right), back


def aspect(view: dict) -> float:
    width, height = view["size"]
    return width / height


def project(view: dict, point) -> tuple[float, float, float] | None:
    """Where a point lands in the view's picture: (x, y, depth). x runs right and y runs down from the picture's
    top left corner, in pixels, with a pixel's centre at its half (the first pixel's centre is 0.5, 0.5). depth is
    metres in front of the eye. None for a point the view cannot draw: at or behind a perspective eye, or behind an
    orthographic one. The point and the view are in the same frame."""
    right, up, back = axes(view["eye"], view["target"], view["up"])
    offset = np.asarray(point, dtype=float) - np.asarray(view["eye"], dtype=float)
    across, above, depth = float(offset @ right), float(offset @ up), float(-(offset @ back))
    width, height = view["size"]
    if view.get("ortho_height") is not None:
        if depth < 0.0:
            return None
        half = view["ortho_height"] / 2.0
    else:
        if depth <= 0.0:
            return None
        half = depth * math.tan(math.radians(view["fov_deg"]) / 2.0)
    x = (across / (half * width / height) + 1.0) * 0.5 * width
    y = (1.0 - above / half) * 0.5 * height
    return x, y, depth


def clip_matrix(view: dict, near: float, far: float) -> np.ndarray:
    """World to clip space for WebGPU: x right, y up, depth zero at `near` and one at `far`."""
    right, up, back = axes(view["eye"], view["target"], view["up"])
    look = np.eye(4)
    look[:3, :3] = [right, up, back]
    look[:3, 3] = -look[:3, :3] @ np.asarray(view["eye"], dtype=float)
    shape = aspect(view)
    if view.get("ortho_height") is not None:
        half = view["ortho_height"] / 2.0
        lens = np.array([
            [1.0 / (half * shape), 0.0, 0.0, 0.0],
            [0.0, 1.0 / half, 0.0, 0.0],
            [0.0, 0.0, -1.0 / (far - near), -near / (far - near)],
            [0.0, 0.0, 0.0, 1.0],
        ])
    else:
        focal = 1.0 / math.tan(math.radians(view["fov_deg"]) / 2.0)
        lens = np.array([
            [focal / shape, 0.0, 0.0, 0.0],
            [0.0, focal, 0.0, 0.0],
            [0.0, 0.0, far / (near - far), near * far / (near - far)],
            [0.0, 0.0, -1.0, 0.0],
        ])
    return lens @ look


def planes(view: dict, corners, hold=None, nearest: float | None = None) -> tuple[float, float]:
    """Near and far for a view, from the corners of everything it draws. Far is the farthest corner in front of the
    eye. Near stays positive for a perspective view, whose eye may be inside the bounds; an orthographic view
    starts at its eye.

    `hold` is the thing the view aims at: its target, and the corners of the part's box when it aims at a part. It
    always lies between near and far. Near is far * PLANE_RATIO, or HOLD_SHARE of the depth of the nearest point
    of `hold` in front of the eye when that is closer. So a close view of a small part on a large asset still
    draws the part, and every other view keeps the near plane it had.

    `nearest` is the depth of the nearest surface inside the frame (`nearest_depth`). When it is nearer than that
    near plane, near comes in to HOLD_SHARE of it, and no nearer than MIN_NEAR_M: so what is in front of the eye and
    in the frame is drawn, and a view with nothing that close keeps its near plane, and its pixels."""
    _, _, back = axes(view["eye"], view["target"], view["up"])
    eye = np.asarray(view["eye"], dtype=float)
    points = np.asarray(corners, dtype=float)
    held = None
    if hold is not None and len(hold):
        held = -(np.asarray(hold, dtype=float).reshape(-1, 3) - eye) @ back
        points = np.concatenate([points, np.asarray(hold, dtype=float).reshape(-1, 3)])
    depths = -(points - eye) @ back
    far = max(float(depths.max()) * 1.02, 1e-3)
    if view.get("ortho_height") is not None:
        return 0.0, far
    near = far * PLANE_RATIO
    if held is not None and (held > 0).any():
        near = min(near, HOLD_SHARE * float(held[held > 0].min()))
    if nearest is not None and nearest < near:
        near = min(near, max(HOLD_SHARE * nearest, MIN_NEAR_M))
    return near, far


def frame_slopes(view: dict) -> tuple[float, float]:
    """How far a perspective frame reaches to the side and up, per metre of depth."""
    tall = math.tan(math.radians(view["fov_deg"]) / 2.0)
    return tall * aspect(view), tall


def nearest_depth(view: dict, vertices, triangles, limit: float) -> float | None:
    """The depth in front of the eye of the nearest point of these triangles that lies inside a perspective view's
    frame, when it is less than `limit`; None when no point that near is inside the frame. Each triangle that may
    reach that near is clipped to the frame's four sides, so a large wall a centimetre ahead counts, though its
    corners are far off, and a surface beside or behind the eye does not."""
    if view.get("ortho_height") is not None or not len(triangles):
        return None
    right, up, back = axes(view["eye"], view["target"], view["up"])
    local = (np.asarray(vertices, dtype=float) - np.asarray(view["eye"], dtype=float)) @ np.stack([right, up, -back]).T
    wide, tall = frame_slopes(view)
    x, y, z = local[:, 0], local[:, 1], local[:, 2]
    # Inside the frame where each of these is >= 0. Together they hold z >= 0.
    sides = np.stack([z * wide - x, z * wide + x, z * tall - y, z * tall + y], axis=1)
    triangles = np.asarray(triangles).reshape(-1, 3)
    near_enough = z[triangles].min(axis=1) < limit
    outside = (sides[triangles] < 0).all(axis=1).any(axis=1)
    found = None
    for corners in local[triangles[near_enough & ~outside]]:
        polygon = list(corners)
        for normal in ((-1.0, 0.0, wide), (1.0, 0.0, wide), (0.0, -1.0, tall), (0.0, 1.0, tall)):
            polygon = _clipped(polygon, np.array(normal))
            if not polygon:
                break
        if polygon:
            least = min(float(p[2]) for p in polygon)
            found = least if found is None else min(found, least)
    return None if found is None or found >= limit else max(found, 0.0)


def _clipped(polygon, normal) -> list:
    """The part of a convex polygon where normal . p >= 0 (Sutherland and Hodgman, for one plane through the eye)."""
    kept = []
    for i, current in enumerate(polygon):
        previous = polygon[i - 1]
        a, b = float(previous @ normal), float(current @ normal)
        if b >= 0:
            if a < 0:
                kept.append(previous + (current - previous) * (a / (a - b)))
            kept.append(current)
        elif a >= 0:
            kept.append(previous + (current - previous) * (a / (a - b)))
    return kept


def depth_step(near: float, far: float, depth: float, bits: int = 24) -> float:
    """How far apart in depth two surfaces at `depth` must be for a perspective view's depth buffer to tell them
    apart: one step of a `bits`-bit buffer."""
    return depth * depth * (far - near) / (far * near * 2.0 ** bits)


def box_corners(low, high) -> np.ndarray:
    low, high = np.asarray(low, dtype=float), np.asarray(high, dtype=float)
    return np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])


def fit_distance(corners, centre, toward, up, fov_deg: float, shape: float) -> float:
    """How far from `centre`, along `toward`, a perspective eye stands for every corner to reach at most FIT_FILL of
    the frame, the nearest such place."""
    right, above, back = axes(np.asarray(centre, dtype=float) + unit(toward), centre, up)
    offsets = np.asarray(corners, dtype=float) - np.asarray(centre, dtype=float)
    tall = math.tan(math.radians(fov_deg) / 2.0) * FIT_FILL
    wide = tall * shape
    need = offsets @ back + np.maximum(np.abs(offsets @ right) / wide, np.abs(offsets @ above) / tall)
    return float(need.max())


def fit_height(corners, centre, toward, up, shape: float) -> float:
    """The orthographic height at which every corner reaches at most FIT_FILL of the frame."""
    right, above, _ = axes(np.asarray(centre, dtype=float) + unit(toward), centre, up)
    offsets = np.asarray(corners, dtype=float) - np.asarray(centre, dtype=float)
    return float(2.0 * max(np.abs(offsets @ above).max(), np.abs(offsets @ right).max() / shape) / FIT_FILL)


def clear_distance(corners, centre, toward) -> float:
    """How far from `centre`, along `toward`, an eye stands in front of every corner."""
    offsets = np.asarray(corners, dtype=float) - np.asarray(centre, dtype=float)
    return float((offsets @ unit(toward)).max())


def in_gltf(view: dict) -> dict:
    """The same camera in the GLB's frame (Y up, front +Z): its eye, target and up."""
    from greenware.bundle.frame import TO_GLTF

    return {key: [float(x) + 0.0 for x in TO_GLTF @ np.asarray(view[key], dtype=float)]
            for key in ("eye", "target", "up")}
