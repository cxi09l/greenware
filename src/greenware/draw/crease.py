"""A sweep's bends folded into creases (M2-05).

A sweep is a grid: a ring of corners at each station along its path, and for each corner a line of points running the
length of the part. Where a bend is tighter than the outline is wide, the lines on its inside run backward for a
while. Seen along the bend's axis, such a line crosses itself where the surfaces of the bend's two sides meet. That
place is the crease: the stations between are drawn together onto it, and the triangles that lose their area are left
out. So the part stays closed, and both sides hold the same corners along the crease."""
from __future__ import annotations

import numpy as np

from greenware.draw.kinds import _against_normals
from greenware.draw.mesh import Mesh

SHORT = 0.02  # a step this small a share of the path's own is drawn together with its neighbour
HEM = 0.1  # a crease has a narrow hem on either side, this share of the outline's reach, so that its shading stays there


class NoRoom(ValueError):
    """The station nearest a bend that cannot crease."""

    def __init__(self, station: int) -> None:
        super().__init__(f"no room to crease at station {station}")
        self.station = station


def creased(rings: np.ndarray, unit: np.ndarray, run: np.ndarray, *, closed: bool, shift: int):
    """The rings with each tight bend drawn together, and how far along the path's stations each corner now is: for its
    texture. `unit` and `run` are each segment's direction and length. On a closed path the last ring is the first
    again, turned by `shift` corners."""
    if not closed:
        return _open(rings, unit, run)
    # Three laps, for a bend that lies across the seam: the middle one is the part.
    n = len(unit)
    laps = [np.roll(rings[:n], -lap * shift, axis=1) for lap in (-1, 0, 1)]
    moved, place = _open(np.concatenate([*laps, np.roll(rings[:1], -2 * shift, axis=1)]), np.tile(unit, (3, 1)),
                         np.tile(run, 3), lap=n)
    moved, place = moved[n:2 * n], place[n:2 * n] - n
    return (np.concatenate([moved, np.roll(moved[:1], -shift, axis=1)]),
            np.concatenate([place, np.roll(place[:1], -shift, axis=1) + n]))


def _ahead(rings: np.ndarray, unit: np.ndarray, run: np.ndarray) -> np.ndarray:
    """How far each corner goes forward along each segment, as a share of the segment."""
    return np.einsum("jkc,jc->jk", np.diff(rings, axis=0), unit) / run[:, None]


def _open(rings: np.ndarray, unit: np.ndarray, run: np.ndarray, lap: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """The same for an open path, or for three laps of a closed one, of which only the middle has to crease."""
    rings = rings.copy()
    place = np.tile(np.arange(len(rings), dtype=np.float64)[:, None], (1, rings.shape[1]))
    tight = _ahead(rings, unit, run) <= SHORT
    hem = HEM * float(np.linalg.norm(rings - rings.mean(axis=1, keepdims=True), axis=2).max())
    for corner in np.flatnonzero(tight.any(axis=0)):
        line = rings[:, corner]
        at = np.flatnonzero(tight[:, corner])
        spans = [(int(g[0]), int(g[-1])) for g in np.split(at, 1 + np.flatnonzero(np.diff(at) > 1))]
        done = 0  # the last station already drawn together
        while spans:
            low, high = spans.pop(0)
            if high < done:
                continue
            while True:
                until = spans[0][0] if spans else len(unit)
                found = _meeting(line, unit, done, low, high, until, hem) or _beside(line, unit, run, done, low, high, until)
                if found or low <= done or not spans:
                    break
                high = spans.pop(0)[1]  # the next bend is part of this fold
            if not found or found[0] <= done or found[1] > len(line) - 2:
                if lap and (high < lap or low >= 2 * lap):
                    continue
                raise NoRoom(low)
            first, last, points, places = found
            line[first:last + 1], place[first:last + 1, corner] = points, places
            done = last
    return rings, place


def _meeting(line: np.ndarray, unit: np.ndarray, done: int, low: int, high: int, until: int, hem: float):
    """Where one corner's line crosses itself, seen along the axis of the bend over segments `low` to `high`: the first
    and last station to draw together, their places, and how far along the stations those are. The segment before lies
    after station `done`, and the one after it before segment `until`."""
    i, k = np.arange(done, low), np.arange(high + 1, until)
    if not len(i) or not len(k):
        return None
    around = unit[low - 1:high + 2]
    axis = np.cross(around[:-1], around[1:]).sum(axis=0)
    size = float(np.linalg.norm(axis))
    if size < 1e-9:
        return None
    axis = axis / size
    step = np.diff(line, axis=0)
    a, b, gap = step[i][:, None], step[k][None], line[k][None] - line[i][:, None]

    def turn(u, v):
        return np.cross(u, v) @ axis

    across = turn(a, b)
    with np.errstate(divide="ignore", invalid="ignore"):
        s, t = turn(gap, b) / across, turn(gap, a) / across
    hit = (np.abs(across) > 1e-12 * np.linalg.norm(a, axis=2) * np.linalg.norm(b, axis=2)) & \
        (s >= 0) & (s <= 1) & (t >= 0) & (t <= 1)
    if not hit.any():
        return None
    rows, columns = np.nonzero(hit)
    best = int(np.lexsort((-rows, k[columns] - i[rows]))[0])  # the smallest loop
    row, column = rows[best], columns[best]
    s, t, i, k = float(s[row, column]), float(t[row, column]), int(i[row]), int(k[column])
    meet = (line[i] + s * step[i] + line[k] + t * step[k]) / 2
    first = i if s < SHORT else i + 1
    last = k + 1 if t > 1 - SHORT else k
    count = last - first + 1
    points, places = np.tile(meet, (count, 1)), np.linspace(i + s, k + t, count)
    if count >= 4:  # two stations or more for the crease itself, one for each of its sides
        for at, station, side, share in ((0, i, first > i, -s), (-1, k + 1, last == k, 1 - t)):
            part = hem / max(float(np.linalg.norm(line[station] - meet)), 1e-12)
            if side and part < 0.5:
                points[at] += part * (line[station] - meet)
                places[at] += part * share
    return first, last, points, places


def _beside(line: np.ndarray, unit: np.ndarray, run: np.ndarray, done: int, low: int, high: int, until: int):
    """As `_meeting`, for a line that runs backward beside itself, as where the outline narrows through the bend: the
    fewest stations that leave it going forward are drawn together on their middle."""
    first, last = low, high + 1
    while first > done and last < until:
        meet = line[first:last + 1].mean(axis=0)
        back = (meet - line[first - 1]) @ unit[first - 1] <= SHORT * run[first - 1]
        front = (line[last + 1] - meet) @ unit[last] <= SHORT * run[last]
        if not back and not front:
            return first, last, meet, np.arange(first, last + 1)
        first, last = first - int(back), last + int(front)
    return None


def shaded(mesh: Mesh) -> Mesh:
    """A triangle that its corners' normals lean away from, as one a sharp fold smooths through, is shaded flat."""
    against = _against_normals(mesh.positions, mesh.normals, mesh.indices)
    if not len(against):
        return mesh
    rows = mesh.indices[against].ravel().astype(np.int64)
    faces = mesh.positions[rows].reshape(-1, 3, 3)
    flat = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    flat /= np.linalg.norm(flat, axis=1, keepdims=True)
    idx = mesh.indices.copy()
    idx[against] = len(mesh.positions) + np.arange(len(rows), dtype=np.uint32).reshape(-1, 3)
    used, idx = np.unique(idx, return_inverse=True)
    return Mesh(np.vstack([mesh.positions, mesh.positions[rows]])[used],
                np.vstack([mesh.normals, np.repeat(flat, 3, axis=0)])[used],
                np.vstack([mesh.uv0, mesh.uv0[rows]])[used], idx.reshape(-1, 3).astype(np.uint32))
