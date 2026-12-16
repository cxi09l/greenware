"""Read-only Studio projection. The stored GLB is already in Studio's XYZ basis."""
from __future__ import annotations

import math

from pydantic import BaseModel

from greenware.errors import GreenwareError


class StudioMeasure(BaseModel):
    asset: str
    bundle_generation: str
    level: int
    metres_per_stud: float
    min_studs: list[float]
    max_studs: list[float]
    size_studs: list[float]
    sockets: dict
    colliders: list[dict]
    grid: dict | None

    def text(self):
        lines = [f"{self.asset} level {self.level}, Studio XYZ in studs",
                 "Size " + " × ".join(f"{v:g}" for v in self.size_studs),
                 f"Bounds {self.min_studs} to {self.max_studs}"]
        for name, row in self.sockets.items():
            lines.append(f"Socket {name} at {row['position']}")
        lines.append(f"{len(self.colliders)} colliders. Use JSON for shapes and rotations.")
        if self.grid:
            failed = [c for c in self.grid["checks"] if not c["ok"]]
            lines.append(f"Grid failures {len(failed)} of {len(self.grid['checks'])}")
            for c in failed:
                lines.append(f"{c['name']} at {c['actual']:g}, offset {c['offset']:g} studs")
        return "\n".join(lines)


def _invalid(msg):
    raise GreenwareError("BAD_ARGUMENT", f"Studio grid {msg}",
                         "give a footprint, named planes or sockets in studs with a positive step or an exact at value")


def _number(value):
    if type(value) not in (int, float) or not -1e12 <= value <= 1e12:
        _invalid("requires finite coordinates within a trillion studs")
    return float(value)


def _vector(value, size):
    if not isinstance(value, list) or len(value) != size:
        _invalid(f"expects {size} coordinates")
    return [_number(v) for v in value]


def check_grid(spec, low, high, sockets):
    """Check declared snapping dimensions independently of rendered trim."""
    if not isinstance(spec, dict) or spec.keys() - {"tolerance", "footprint", "planes", "sockets"}:
        _invalid("has unknown fields")
    tol = _number(spec.get("tolerance", .0001))
    if tol < 0:
        _invalid("has a negative tolerance")
    checks, overhang = [], {}

    def add(name, actual, step, at=None):
        offsets = {}
        if step is not None:
            step = _number(step)
            if step <= 0:
                _invalid("needs a positive step")
            offsets["grid"] = math.remainder(actual, step)
        if at is not None:
            offsets["target"] = actual - at
        if not offsets:
            _invalid(f"needs step or at for {name}")
        error = max(offsets.values(), key=abs)
        checks.append(dict(name=name, actual=actual, offset=error, offsets=offsets, ok=abs(error) <= tol))

    if "footprint" in spec:
        footprint = spec["footprint"]
        if not isinstance(footprint, dict) or set(footprint) != {"x", "z", "step"}:
            _invalid("footprint needs x and z intervals and a step")
        for axis, index in (("x", 0), ("z", 2)):
            left, right = _vector(footprint[axis], 2)
            if left >= right:
                _invalid("footprint intervals must increase")
            add(f"footprint {axis} min", left, footprint["step"])
            add(f"footprint {axis} max", right, footprint["step"])
            overhang[axis] = [max(0., left-low[index]), max(0., high[index]-right)]
    planes = dict(zip(("left", "bottom", "back", "right", "top", "front"), [*low, *high]))
    for group, available in (("planes", planes), ("sockets", sockets)):
        rules = spec.get(group, {})
        if not isinstance(rules, dict) or group in spec and not rules:
            _invalid(f"{group} needs a nonempty object")
        for name, rule in rules.items():
            if name not in available:
                _invalid(f"cannot find {group[:-1]} {name!r}")
            if not isinstance(rule, dict) or rule.keys() - {"step", "at"}:
                _invalid(f"invalid fields for {name}")
            step = _number(rule["step"]) if "step" in rule else None
            if group == "planes":
                add(name, planes[name], step, _number(rule["at"]) if "at" in rule else None)
            else:
                target = _vector(rule["at"], 3) if "at" in rule else [None]*3
                for axis, point, value in zip("xyz", sockets[name], target, strict=True):
                    add(f"socket {name} {axis}", point, step, value)
    if not checks:
        _invalid("has no constraints")
    return dict(ok=all(c["ok"] for c in checks), tolerance=tol, checks=checks, footprint_overhang=overhang)


def _stud_collider(shape, unit):
    from greenware.ops.roblox_asset import _collider

    c = _collider(shape)
    for name in ("center", "size"):
        if name in c:
            c[name] = [v/unit for v in c[name]]
    for name in ("length", "radius"):
        if name in c:
            c[name] /= unit
    if c["shape"] == "hull":
        import numpy as np
        points = np.asarray(c.pop("points")) / unit
        c.pop("triangles")
        c["min_studs"], c["max_studs"] = points.min(axis=0).tolist(), points.max(axis=0).tolist()
    return c


def studio_measure(bundle, level, grid):
    import numpy as np

    from greenware.bundle.read import node_rest, open_bundle
    from greenware.ops.paths import resolve
    from greenware.ops.roblox import METRES_PER_STUD as unit
    from greenware.ops.roblox_asset import _frame
    from greenware.ops.scene_ops import scene_of

    path = resolve(bundle)
    if scene_of(path) is not None:
        raise GreenwareError("BAD_ARGUMENT", "Studio measurements need one asset",
                             "pass a bundle under the scene's assets directory")
    with open_bundle(path, looking=True) as stored:
        if not 0 <= level < len(stored.levels):
            raise GreenwareError("BAD_ARGUMENT", f"the asset has no level {level}", "try level 0")
        bounds = [(p.min(axis=0), p.max(axis=0)) for _, p, _ in stored.at_rest(level) if len(p)]
        if not bounds:
            raise GreenwareError("BAD_BUNDLE", "empty geometry at this level", "rebuild this asset")
        lo = np.min([v[0] for v in bounds], axis=0).astype(float)/unit
        hi = np.max([v[1] for v in bounds], axis=0).astype(float)/unit
        frames = node_rest(stored.levels[0][0])
        sockets = {}
        from collections import Counter
        attachments = stored.sidecar.get("attachments", [])
        counts = Counter(a["name"] for a in attachments)
        for entry in attachments:
            node = entry["node"]
            name = entry["name"] if counts[entry["name"]] == 1 else node
            frame = _frame(frames[node])
            sockets[name] = dict(node=node, parent=entry["parent"], position=frame[:3], rotation=frame[3:])
        colliders = [_stud_collider(c, unit) for c in stored.sidecar.get("gameplay", {}).get("collision", [])]
        report = None if grid is None else check_grid(grid, lo.tolist(), hi.tolist(),
                                                      {k: s["position"] for k, s in sockets.items()})
        return StudioMeasure(asset=stored.asset, level=level, bundle_generation=stored.generation,
                             min_studs=lo.tolist(), max_studs=hi.tolist(), size_studs=(hi-lo).tolist(),
                             sockets=sockets, colliders=colliders, metres_per_stud=unit, grid=report)
