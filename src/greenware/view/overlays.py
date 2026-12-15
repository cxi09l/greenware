"""Project the bundle's fitted collision shapes and measured attachment frames onto a picture."""

from __future__ import annotations

import itertools
import math

import numpy as np
from PIL import ImageDraw, ImageFont

from greenware.measure.report import attachment_frames
from greenware.view.camera import axes


def wire_paths(shape):
    """Polylines in metres in the asset frame, using the exact fitted sidecar dimensions."""
    kind = shape["shape"]
    if kind == "box":
        center = np.asarray(shape["center"])
        half_axes = np.asarray(shape["axes"]) * np.asarray(shape["size"])[:, None] / 2
        for axis in range(3):
            others = np.delete(half_axes, axis, axis=0)
            for signs in itertools.product((-1, 1), repeat=2):
                middle = center + signs @ others
                yield [middle - half_axes[axis], middle + half_axes[axis]]
    elif kind == "capsule":
        axis = np.asarray(shape["axis"])
        axis = axis / np.linalg.norm(axis)
        across = np.cross(axis, np.eye(3)[np.argmin(abs(axis))])
        across /= np.linalg.norm(across)
        up = np.cross(axis, across)
        center, radius = np.asarray(shape["center"]), shape["radius"]
        ends = [center + sign * axis * shape["length"] / 2 for sign in (-1, 1)]
        circle = np.linspace(0, math.tau, 49)
        for end in ends:
            yield [end + radius * (math.cos(t) * across + math.sin(t) * up) for t in circle]
        for direction in (across, up):
            for sign, end in zip((-1, 1), ends):
                yield [end + radius * (math.cos(t) * direction + sign * math.sin(t) * axis)
                       for t in circle[:25]]
            for sign in (-1, 1):
                yield [end + sign * radius * direction for end in ends]
    elif kind == "hull":
        import manifold3d

        mesh = manifold3d.Manifold.hull_points(np.asarray(shape["points"])).to_mesh64()
        corners = np.asarray(mesh.vert_properties)[:, :3]
        edges = {}
        for face in np.asarray(mesh.tri_verts):
            a, b, c = corners[face]
            normal = np.cross(b - a, c - a)
            normal /= np.linalg.norm(normal)
            for i, j in zip(face, np.roll(face, -1)):
                edge = tuple(sorted((i, j)))
                prior = edges.get(edge)
                if prior is None:
                    edges[edge] = normal
                elif np.linalg.norm(normal - prior) > 1e-6:
                    yield corners[list(edge)]


_DARK = (22, 28, 32)
_POINT = (252, 249, 231)
_FRONT = (100, 236, 154)
_MAX_LABELS = 24


def _front_marker(draw, point, direction, size):
    x, y = point
    dx, dy, depth_direction = direction
    magnitude = math.hypot(dx, dy)
    if magnitude < .16:
        draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=_DARK, outline=_FRONT)
        if depth_direction < 0:
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=_FRONT)
        else:
            draw.line((x - 3, y - 3, x + 3, y + 3), fill=_FRONT)
            draw.line((x - 3, y + 3, x + 3, y - 3), fill=_FRONT)
        return point

    dx, dy = dx / magnitude, dy / magnitude
    width, height = size
    # Keep the arrow inside the frame when the socket lies right at its edge.
    length, margin = 23, 5
    start_x = min(max(x, margin - min(0., length * dx)), width - 1 - margin - max(0., length * dx))
    start_y = min(max(y, margin - min(0., length * dy)), height - 1 - margin - max(0., length * dy))
    tail = start_x, start_y
    tip = start_x + length * dx, start_y + length * dy
    head = [(tip[0] - 6 * dx - 3 * dy, tip[1] - 6 * dy + 3 * dx), tip,
            (tip[0] - 6 * dx + 3 * dy, tip[1] - 6 * dy - 3 * dx)]
    if math.hypot(start_x - x, start_y - y) > 5:
        draw.line([point, tail], fill=_DARK, width=2)
    for color, weight in ((_DARK, 5), (_FRONT, 2)):
        draw.line([tail, tip], fill=color, width=weight)
        draw.line(head, fill=color, width=weight, joint="curve")
    return tuple(round(v) for v in tip)


def _label_position(x, y, w, h, size, occupied, marks):
    width, height = size
    if w > width - 4 or h > height - 4:
        return None
    for gap in (8, 18, 30):
        candidates = [(x + gap, y - h // 2), (x - gap - w, y - h // 2),
                      (x - w // 2, y + gap), (x - w // 2, y - gap - h),
                      (x + gap, y + gap), (x - gap - w, y + gap),
                      (x + gap, y - gap - h), (x - gap - w, y - gap - h)]
        for left, top in candidates:
            left = min(max(2, left), width - w - 2)
            top = min(max(2, top), height - h - 2)
            right, bottom = left + w, top + h
            if any(left <= r and right >= l and top <= b and bottom >= t for l, t, r, b in occupied):
                continue
            if any((mx, my) in marks for my in range(top - 4, bottom + 5) for mx in range(left - 4, right + 5)):
                continue
            return left, top, right, bottom
    return None


def _attachment_labels(draw, size, requested, occupied, marks):
    font = ImageFont.load_default(size=11)
    placements = []
    for name, (x, y), color in requested:
        text = name
        max_width = size[0] - 12
        if draw.textlength(name, font=font) > max_width:
            lines = [""]
            for char in name:
                if draw.textlength(lines[-1] + char, font=font) > max_width:
                    lines.append(char)
                else:
                    lines[-1] += char
            text = "\n".join(lines)
        l, t, r, b = draw.multiline_textbbox((0, 0), text, font=font, spacing=1)
        box = _label_position(x, y, r - l + 8, b - t + 6, size, occupied, marks)
        if box is None:
            continue
        left, top, right, bottom = box
        occupied.append(box)
        edge = min(max(left, x), right), min(max(top, y), bottom)
        placements.append(((x, y), edge, box, (left + 4 - l, top + 3 - t), text, color, name))

    for (x, y), edge, _, _, _, color, _ in placements:
        dx, dy = edge[0] - x, edge[1] - y
        distance = math.hypot(dx, dy)
        inset = min(6, distance) / distance if distance else 0
        leader = [(x + dx * inset, y + dy * inset), edge]
        draw.line(leader, fill=_DARK, width=3)
        draw.line(leader, fill=color)
    for _, _, box, origin, text, color, _ in placements:
        draw.rounded_rectangle(box, 3, fill=_DARK)
        if "\n" in text:
            draw.multiline_text(origin, text, fill=color, font=font, spacing=1)
        else:
            draw.text(origin, text, fill=color, font=font)
    return {(name, color) for _, _, _, _, _, color, name in placements}


def _attachment_marks(draw, size, camera, frames, overlays, eye, basis, ortho, slope, selected):
    width, height = size
    labels = dict.fromkeys(camera.get("attachment_labels") or ())
    facing = camera.get("attachment_facing")
    points = {}
    for frame in frames:
        name = frame["name"]
        if (selected is not None and frame["part"] not in selected
                or "attachments" not in overlays and name not in labels and name != facing):
            continue
        x, y, z = (np.asarray(frame["position_m"]) - eye) @ basis.T
        if z < 1e-8:
            continue
        span = ortho if ortho else 2 * z * slope
        if abs(x) > span * width / height / 2 or abs(y) > span / 2:
            continue
        px = round(width / 2 + x * height / span - .5)
        py = round(height / 2 - y * height / span - .5)
        points[name] = min(width - 1, max(0, px)), min(height - 1, max(0, py))
        if name == facing:
            dx, dy, dz = np.asarray(frame["front"]) @ basis.T
            if not ortho:
                dx, dy = dx - x * dz / z, dy - y * dz / z
            direction = dx, -dy, dz

    marks = set(points.values())
    occupied, requested = [], []
    if facing in points:
        tip = _front_marker(draw, points[facing], direction, size)
        x, y = points[facing]
        tx, ty = tip
        occupied.append((min(x, tx) - 6, min(y, ty) - 6, max(x, tx) + 6, max(y, ty) + 6))
        requested.append(("Front", tip, _FRONT))
        if tip == points[facing]:
            marks.remove(tip)
    visible_labels = [name for name in labels if name in points]
    requested.extend((name, points[name], _POINT) for name in itertools.islice(visible_labels, _MAX_LABELS))
    drawn = _attachment_labels(draw, size, requested, occupied, marks)
    for x, y in marks:
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=_POINT, outline=_DARK)
    return [name for name in visible_labels if (name, _POINT) not in drawn]


def paint(image, camera, bundle, record, overlays):
    """Paint in camera space, clipping segments to the visible frustum before dividing by depth."""
    width, height = image.size
    right, up, back = axes(camera["eye"], camera["target"], camera["up"])
    basis = np.array([right, up, -back])
    eye = np.asarray(camera["eye"])
    ortho = camera.get("ortho_height")
    slope = 0.0 if ortho else math.tan(math.radians(camera["fov_deg"]) / 2)
    draw = ImageDraw.Draw(image)

    def segment(start, end, color, weight):
        points = (np.asarray([start, end]) - eye) @ basis.T
        x, y, z = points.T
        half = np.full(2, ortho / 2) if ortho else z * slope
        wide = half * width / height
        enter, leave = 0., 1.
        for a, b in (z - 1e-8, wide + x, wide - x, half + y, half - y):
            if a < 0 and b < 0:
                return
            if a < 0:
                enter = max(enter, a / (a - b))
            elif b < 0:
                leave = min(leave, a / (a - b))
        if enter > leave:
            return
        clipped = points[0] + np.array([[enter], [leave]]) * (points[1] - points[0])
        coords = []
        for x, y, z in clipped:
            pixels = height / (ortho if ortho else 2 * z * slope)
            coords.append((round(width / 2 + x * pixels - .5), round(height / 2 - y * pixels - .5)))
        draw.line(coords, fill=color, width=weight)

    selected = camera.get("parts")
    groups = None if selected is None else {record.parts[i].group for i in selected}
    if "colliders" in overlays:
        for shape in bundle.sidecar.get("gameplay", {}).get("collision", []):
            if groups is None or shape["group"] in groups:
                for path in wire_paths(shape):
                    for a, b in zip(path, path[1:]):
                        segment(a, b, (255, 196, 40), 1)
    if "attachments" in overlays or camera.get("attachment_labels") or camera.get("attachment_facing"):
        return _attachment_marks(draw, image.size, camera, attachment_frames(record), overlays,
                                 eye, basis, ortho, slope, selected)
    return []
