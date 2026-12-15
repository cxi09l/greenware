"""What Greenware draws, as NumPy arrays an author can check with code of their own (MS-13).

- `draw(shape, level=0)`: what one shape draws, in the shape's own frame, through the code a build draws with.
- `read(bundle, level=0)`: a built bundle's parts at one level, split back per part, in the asset's frame at rest,
  with its bones, colliders and attachment points.

Both answer in metres, +Z up, front -Y. Every array is a fresh copy: changing one changes no bundle and no later
build. Positions, normals, texture coordinates, values and colours are float64; indices and joints are int64. The GLB
stores 32-bit floats, so a number read back from it, or drawn and then built, differs from a drawn one by at most
float32 rounding.

Proposals (MS-13):
- `read` splits the GLB's merged primitives back into parts by the `part` number each vertex carries. Each part keeps
  its material and moving-part node, so the merged view can be put back together; the cost is a sort per primitive.
- `draw`'s `level` is the level as a part whose group keeps it draws it: fewer round sides, segments and bevel
  strips. A group's thin, drop and block rules belong to an asset, and `draw` does not apply them.
- A kind placed on a parent (`along=` on a stem or a ribbon) is a part's placement, not the shape's: `draw` gives the
  shape in its own frame, foot at its origin.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, fields

import numpy as np

from greenware.errors import GreenwareError

MAX_LEVEL = 5  # an asset holds at most six levels, level 0 included (record.schema.LevelsRecord)


class _Shown:
    """A short repr: arrays by their shape and dtype, the rest as themselves."""

    def __repr__(self) -> str:
        def shown(v):
            if isinstance(v, np.ndarray):
                return f"array{tuple(v.shape)} {v.dtype}"
            if isinstance(v, dict):
                return "{" + ", ".join(f"{k!r}: {shown(x)}" for k, x in v.items()) + "}"
            if isinstance(v, list) and len(v) > 3:
                return f"[{len(v)} {type(v[0]).__name__}]"
            return repr(v)

        return f"{type(self).__name__}(" + ", ".join(f"{f.name}={shown(getattr(self, f.name))}"
                                                     for f in fields(self) if f.repr) + ")"


@dataclass(eq=False, repr=False)
class Drawn(_Shown):
    """What one shape draws, in its own frame (metres, +Z up), the same names `mesh()` takes.

    - positions: (n, 3) float64, each corner's place.
    - indices: (m, 3) int64, each triangle's three corners, counter-clockwise seen from outside.
    - normals: (n, 3) float64 unit normals.
    - uv0: (n, 2) float64 texture coordinates.
    - values: name -> (n,) float64, the per-corner values a mesh() carries (a bevel blends them); else empty.
    - colors: (n, 4) float64 RGBA, where a mesh() gave colours; else None.
    """

    positions: np.ndarray
    indices: np.ndarray
    normals: np.ndarray
    uv0: np.ndarray
    values: dict[str, np.ndarray] = field(default_factory=dict)
    colors: np.ndarray | None = None

    @property
    def triangles(self) -> int:
        return int(len(self.indices))

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        """(lowest, highest) corner, each (3,), in metres."""
        return self.positions.min(axis=0), self.positions.max(axis=0)


@dataclass(eq=False, repr=False)
class Part(Drawn):
    """One part of a built bundle at one level, in the asset's frame at rest (metres, +Z up, front -Y).

    Its arrays are as `Drawn`'s, and:
    - id, group, material: as the program gave them; id is the part's number, from 0, in the order it was added.
      (With merge="group" the GLB names its material slot after the group; material is still the program's.)
    - node: the moving part's node it rides in (its own or a parent's), or None for the asset's root.
    - values: every named value the bundle stores, per corner: the part's own `values=` too, and the wind's.
    - joints: (n, 4) int64, for a skinned part: each corner's bones, as indexes into `Built.bones`; else None.
    - weights: (n, 4) float64, each joint's weight, summing to 1; else None.
    """

    id: int = 0
    group: str = ""
    material: str = ""
    node: str | None = None
    joints: np.ndarray | None = None
    weights: np.ndarray | None = None


@dataclass(eq=False, repr=False)
class Bone(_Shown):
    """A bone at rest: `rest` is its 4x4 frame in the asset (metres, +Z up), whose own +Z runs along it for
    `length` metres. To pose a corner: sum over its joints of weight * posed @ inv(rest) @ (x, y, z, 1)."""

    name: str
    parent: str | None
    length: float
    rest: np.ndarray


@dataclass(eq=False, repr=False)
class Collider(_Shown):
    """A collision shape as the bundle stores it, in the asset's frame (metres, +Z up), the numbers engines read.

    - shape: box, capsule or hull.
    - box: center (3,), axes (3, 3) (rows: its own X, Y and Z), size (3,).
    - capsule: center (3,), axis (3,), radius, and length between its two sphere centres.
    - hull: points (k, 3); reduced says how far a reduced hull stands out, when it was reduced.
    - bone and node: what it rides on, where the asset has bones or moving parts."""

    group: str
    shape: str
    center: np.ndarray | None = None
    axes: np.ndarray | None = None
    size: np.ndarray | None = None
    axis: np.ndarray | None = None
    radius: float | None = None
    length: float | None = None
    points: np.ndarray | None = None
    reduced: dict | None = None
    bone: str | None = None
    node: str | None = None


@dataclass(eq=False, repr=False)
class Attachment(_Shown):
    """An attachment point at rest, with the numbers `measure` reports: its place, the way its front (-Y), up (+Z)
    and right (+X) point in the asset's frame, and a turn= (degrees) that gives that frame."""

    name: str
    part: int
    group: str
    node: str
    position: np.ndarray
    front: np.ndarray
    up: np.ndarray
    right: np.ndarray
    turn: np.ndarray


@dataclass(eq=False, repr=False)
class Built(_Shown):
    """A built bundle read back at one level: `levels` is how many it holds; `parts` the parts that level draws, in
    part order; `bones`, `colliders` and `attachments` the asset's own (the same at every level)."""

    asset: str
    level: int
    levels: int
    parts: list[Part]
    bones: list[Bone]
    colliders: list[Collider]
    attachments: list[Attachment]
    _skin: object = field(default=None, repr=False)

    @property
    def clips(self) -> dict[str, float]:
        """Names and durations in seconds, excluding the diagnostic sweep."""
        return {c.name: float(c.times[-1]) for c in self._skin.clips} if self._skin else {}

    def pose(self, clip: str, seconds: float) -> np.ndarray:
        """Bind-to-posed matrices in bone order for motion.deform. Endpoints hold."""
        from greenware.bundle.pose import performance
        return performance(self._skin, clip, seconds)

    def part(self, name: str | int) -> Part:
        """The one part this names, as `measure` takes it: a part number (4 or "4"), or a group that has one part."""
        if isinstance(name, bool) or not isinstance(name, (str, int, np.integer)):
            raise GreenwareError("BAD_ARGUMENT", f"a part is named by its number or its group, not {name!r}",
                                 "give a part number, such as part(0), or a group name, such as part('handle')")
        found = [p for p in self.parts if str(name) == str(p.id) or name == p.group]
        if len(found) == 1:
            return found[0]
        if found:
            ids = ", ".join(str(p.id) for p in found)
            raise GreenwareError("BAD_ARGUMENT", f"{name!r} names {len(found)} parts at level {self.level}: {ids}",
                                 f"give one part number, such as part({found[0].id}), or take them all with "
                                 f"group({name!r})")
        raise GreenwareError("BAD_ARGUMENT", f"level {self.level} of {self.asset} draws no part {name!r}",
                             f"give a part number from 0, or one of the groups it draws: {self._groups()}")

    def group(self, name: str) -> list[Part]:
        """Every part of this group that this level draws, in part order."""
        if not isinstance(name, str):
            raise GreenwareError("BAD_ARGUMENT", f"a group is named by its name, not {name!r}",
                                 f"give one of the groups it draws: {self._groups()}; part() takes a part number")
        found = [p for p in self.parts if p.group == name]
        if not found:
            raise GreenwareError("BAD_ARGUMENT", f"level {self.level} of {self.asset} draws no group {name!r}",
                                 f"give one of the groups it draws: {self._groups()}")
        return found

    def _groups(self) -> str:
        return ", ".join(dict.fromkeys(p.group for p in self.parts))

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        """(lowest, highest) corner of every part, each (3,), in metres."""
        pos = np.concatenate([p.positions for p in self.parts])
        return pos.min(axis=0), pos.max(axis=0)


def _f64(a) -> np.ndarray:
    return np.array(a, dtype=np.float64, copy=True)


def _i64(a) -> np.ndarray:
    return np.array(a, dtype=np.int64, copy=True)


def _check_level(level, top: int, what: str, step: str) -> None:
    if isinstance(level, bool) or not isinstance(level, (int, np.integer)) or not 0 <= int(level) <= top:
        raise GreenwareError("BAD_ARGUMENT", f"level must be a whole number from 0 to {top} {what}, not {level!r}",
                             step)


def draw(shape, level: int = 0) -> Drawn:
    """What one shape draws, as NumPy arrays in its own frame: the code a build draws with, at that far level.

    Args:
        shape: a shape from greenware, such as box(...), cut(...) or bevel(...), with its own at= and turn=.
        level: the far level to draw it at, 0 to 5, as a part its group keeps draws it.
    """
    from greenware.author.kinds import Shape

    if not isinstance(shape, Shape):
        raise GreenwareError("BAD_ARGUMENT", f"draw takes one shape, not {type(shape).__name__}",
                             "pass a shape made by box(), cut(), bevel(), mesh() or another kind from greenware")
    _check_level(level, MAX_LEVEL, "(an asset holds six levels at most)", "give level=0 for full detail, or 1 to 5")
    level = int(level)
    from pydantic import ValidationError

    from greenware.draw.merge import draw_part_shape
    from greenware.record.binary import BinaryReader, BinaryStore
    from greenware.record.schema import ShapeRecord

    what = f"the {shape.kind}{f' at far level {level}' if level else ''}"
    try:
        store = BinaryStore()
        record = ShapeRecord.model_validate(store.record_shape(shape)).model_dump()
        blob = store.finish("drawn")[1]
        local = draw_part_shape(record, level, binary=BinaryReader(blob) if blob else None)
    except ValidationError as e:
        raise GreenwareError("BAD_RECORD", f"{what} is not a shape a part can hold: {e.errors()[0]['msg']}",
                             "make the shape with the kind's own function, then draw it again") from None
    except ValueError as e:
        raise GreenwareError("BAD_GEOMETRY", f"{what} cannot be drawn: {e}",
                             getattr(e, "next", "") or "change the shape's sizes, as the message says") from None
    # The build places every part by its frame, which sets each normal's length to one: so the arrays are its own.
    mesh = local.transformed(np.eye(4))
    return Drawn(_f64(mesh.positions), _i64(mesh.indices), _f64(mesh.normals), _f64(mesh.uv0),
                 {k: _f64(v) for k, v in mesh.values.items()}, None if mesh.colors is None else _f64(mesh.colors))


def read(bundle: str, level: int = 0) -> Built:
    """A built bundle's parts at one far level, each with its arrays in the asset's frame at rest, and the asset's
    bones, colliders and attachment points.

    Args:
        bundle: the bundle's folder, `out/<asset>`.
        level: the far level to read, from 0 to the bundle's last.
    """
    from greenware.bundle.read import open_bundle
    from greenware.bundle.storage import bad_bundle, relative_file
    from greenware.ops.paths import resolve
    from greenware.record.schema import PartsRecord

    if not isinstance(bundle, (str, os.PathLike)):
        raise GreenwareError("BAD_ARGUMENT", f"bundle is the bundle's folder, as text, not {bundle!r}",
                             "give the folder build wrote, such as read('out/crate')")
    if isinstance(level, bool) or not isinstance(level, (int, np.integer)):
        raise GreenwareError("BAD_ARGUMENT", f"level must be a whole number, not {level!r}",
                             "give level=0 for full detail, or a far level the bundle holds")
    with open_bundle(resolve(bundle), looking=True) as stored:
        _check_level(level, len(stored.levels) - 1, f"(this bundle holds {len(stored.levels)})",
                     f"give a level from 0 to {len(stored.levels) - 1}")
        try:
            record = PartsRecord.model_validate_json(
                relative_file(stored.path, f"{stored.asset}.parts.json").read_bytes())
            if record.asset != stored.asset or record.source != stored.sidecar["source"]:
                raise bad_bundle("the parts record belongs to another asset or source")
            return _read(stored, record, int(level))
        except (OSError, ValueError, IndexError, KeyError, TypeError) as exc:
            if isinstance(exc, GreenwareError):
                raise
            raise bad_bundle("the geometry, parts or gameplay data are malformed") from exc


def _read(stored, record, level: int) -> Built:
    from greenware.bundle.frame import from_gltf
    from greenware.bundle.storage import bad_bundle
    from greenware.measure.report import attachment_frames

    layout = stored.sidecar["values"]
    pieces: dict[int, list[dict]] = {}
    for prim, position, normal in stored.at_rest(level):
        named = {name: prim.uv_sets[where["set"]][:, "xy".index(where["channel"])] for name, where in layout.items()}
        owner = np.asarray(named.pop("part"), dtype=np.float64)
        ids = owner.astype(np.int64)
        tri = np.asarray(prim.indices, dtype=np.int64)
        if (ids != owner).any() or (ids[tri] != ids[tri[:, :1]]).any():
            raise bad_bundle("a triangle lacks a single part number")
        # The build adds each part's corners after the last part's, and never welds them, so each part is one run
        # of corners; sorting keeps that order and also takes a merged bundle's parts apart if it did not.
        order = np.argsort(ids, kind="stable")
        rank = np.empty_like(order)
        rank[order] = np.arange(len(order))
        tri_order = np.argsort(ids[tri[:, 0]], kind="stable")
        part_ids, starts = np.unique(ids[order], return_index=True)
        tri_ids = ids[tri[tri_order, 0]]
        for pid, start, stop in zip(part_ids, starts, [*starts[1:], len(order)]):
            corners = order[start:stop]
            rows = tri_order[np.searchsorted(tri_ids, pid, "left"):np.searchsorted(tri_ids, pid, "right")]
            pieces.setdefault(int(pid), []).append(dict(
                positions=from_gltf(position[corners]), normals=from_gltf(normal[corners]), uv0=prim.uv0[corners],
                indices=rank[tri[rows]] - start, values={k: v[corners] for k, v in named.items()},
                colors=None if prim.colors is None else _rgba(prim.colors[corners]),
                joints=None if prim.joints is None else prim.joints[corners],
                weights=None if prim.weights is None else prim.weights[corners],
                node=prim.node))
    parts = []
    for pid in sorted(pieces):
        if not 0 <= pid < len(record.parts):
            raise bad_bundle("a drawn part number is absent from the parts record")
        chunks, rec = pieces[pid], record.parts[pid]
        offsets = np.cumsum([0] + [len(c["positions"]) for c in chunks[:-1]])

        def joined(key, convert):
            if chunks[0][key] is None:
                return None
            return convert(np.concatenate([c[key] for c in chunks]))

        parts.append(Part(
            joined("positions", _f64), _i64(np.concatenate([c["indices"] + o for c, o in zip(chunks, offsets)])),
            joined("normals", _f64), joined("uv0", _f64),
            {k: _f64(np.concatenate([c["values"][k] for c in chunks])) for k in chunks[0]["values"]},
            joined("colors", _f64), id=pid, group=rec.group, material=rec.material, node=chunks[0]["node"],
            joints=joined("joints", _i64), weights=joined("weights", _f64)))
    return Built(record.asset, level, len(stored.levels), parts, _bones(stored, record),
                 [_collider(c) for c in stored.sidecar.get("gameplay", {}).get("collision", [])],
                 [Attachment(a["name"], a["part"], a["group"], a["node"], _f64(a["position_m"]), _f64(a["front"]),
                             _f64(a["up"]), _f64(a["right"]), _f64(a["turn_deg"]))
                  for a in attachment_frames(record)], stored.skin)


def _rgba(colors: np.ndarray) -> np.ndarray:
    if colors.shape[1] == 4:
        return colors
    return np.column_stack([colors, np.ones(len(colors), dtype=colors.dtype)])


def _bones(stored, record) -> list[Bone]:
    """The skin's bones in its joint order, which a part's `joints` index, with their rest frames from the record:
    the frames the build placed and weighted them by."""
    if stored.skin is None or not record.bones:
        return []
    from greenware.draw.bones import bone_frames

    frames = bone_frames(record)
    by_name = {b.name: b for b in record.bones}
    return [Bone(n.name, by_name[n.name].on, float(by_name[n.name].length), _f64(frames[n.name]))
            for n in stored.skin.bones]


def _collider(c: dict) -> Collider:
    def arr(key):
        return None if key not in c else _f64(c[key])

    return Collider(c["group"], c["shape"], arr("center"), arr("axes"), arr("size"), arr("axis"),
                    None if "radius" not in c else float(c["radius"]),
                    None if "length" not in c else float(c["length"]), arr("points"),
                    None if "reduced" not in c else dict(c["reduced"]), c.get("bone"), c.get("node"))
