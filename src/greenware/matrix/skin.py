"""Compare a skinned asset as an engine bends it with the bundle (M0-20).

A receipt for an asset with bones carries `skin`:
- `skinned_by`: "engine" when the engine's own skinning placed the vertices; "receipt" when the receipt worked
  them out from what the engine imported, its bones' poses and its weights (Unreal's Python reaches those, not
  the skinned vertices: a proposal);
- `bones`: each bone as the engine holds it, `name`, `parent` (the asset's name for the root) and `head` at rest,
  in the engine's own frame;
- `rest`: every vertex of the skinned mesh at rest, `position`, in the engine's own frame;
- `poses`: for each sample time of the test clip, `at` (seconds), `position` (the same vertices in the same order,
  as the engine's player put them) and `bones` (each bone's head then, by name).

Each engine vertex is matched by its rest place to the bundle's, within 0.1 mm; at each sample it must be where
the reference pose (bundle/pose.py) puts the same vertex, within 0.5 mm. Vertices that touch at rest may move
apart on different bones. Each motion must have a counterpart throughout the clip in both directions. A bone's head must be within 0.1 mm at rest and 0.5 mm posed.
"""
from __future__ import annotations

import numpy as np

from greenware.bundle.frame import from_gltf
from greenware.bundle.read import Bundle
from greenware.matrix.engines import FRAMES
from greenware.matrix.trajectories import match_trajectories

REST_TOLERANCE_M = 1e-4  # 0.1 mm: a vertex or a bone's head at rest
POSE_TOLERANCE_M = 5e-4  # 0.5 mm: posed, as the feature gives it
TIME_TOLERANCE_S = 1e-6
SKINNED_BY = ("engine", "receipt")


def reference(bundle: Bundle, level: int = 0) -> dict:
    """The bundle's own answer, in the program's frame: every vertex at rest and at each sample time, and each
    bone's head likewise."""
    from greenware.bundle.pose import posed, turns_at
    from greenware.bundle.skin import worlds

    skin, side = bundle.skin, bundle.sidecar["skeleton"]
    samples = [float(t) for t in side["clip"]["samples_s"]]
    prims = bundle.levels[level][1]
    rest = np.concatenate([from_gltf(np.asarray(p.positions, np.float64)) for p in prims])
    poses = {t: np.concatenate([from_gltf(posed(p, skin, t)) for p in prims]) for t in samples}

    def heads(turns=None) -> dict[str, np.ndarray]:
        return {b.name: from_gltf(w[:3, 3][None])[0] for b, w in zip(skin.bones, worlds(skin.bones, turns))}

    return {"samples": samples, "rest": rest, "poses": poses, "heads": heads(),
            "posed_heads": {t: heads(turns_at(skin, t)) for t in samples},
            "parents": {b["name"]: b["parent"] for b in side["bones"]}}


def _points(frame, value, count: int | None = None) -> np.ndarray | None:
    try:
        arr = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if arr.ndim != 2 or arr.shape[1] != 3 or (count is not None and len(arr) != count) or not np.isfinite(arr).all():
        return None
    return frame.to_program(arr)


def _bound_objects(engine, bundle, poses):
    """Compare native objects against the GLB bone animation applied to their rest frames."""
    from greenware.bundle.frame import TO_GLTF
    from greenware.bundle.pose import skinning
    from greenware.matrix.compare import ENGINE_POINTS, _apart, _frame_off, shape_points
    from greenware.matrix.corners import socket_frames

    slots = {s["node"]: s["parent"] for s in bundle.sidecar.get("attachments", [])}
    shapes = {s["group"]: s for s in bundle.sidecar.get("gameplay", {}).get("collision", []) if "bone" in s}
    if not slots and not shapes:
        return [], {}
    frame = FRAMES[engine]
    change = np.eye(4)
    change[:3, :3] = TO_GLTF
    frames = socket_frames(bundle)
    errors = []
    worst = {}

    def observe(field, name, at, distance):
        worst[field] = max(worst.get(field, 0.0), distance)
        if not distance <= POSE_TOLERANCE_M:
            errors.append(f"{field} {name} at {at:g} s: off by {1000 * distance:.3f} mm")

    for pose in poses:
        time = pose.get("at")
        if not isinstance(time, (float, int)) or not np.isfinite(time):
            continue
        moves = {b.name: change.T @ m @ change for b, m in
                 zip(bundle.skin.bones, skinning(bundle.skin, time))}
        for field, needed, key in (("sockets", slots, "name"), ("collision", shapes, "group")):
            items = pose.get(field, [])
            if not isinstance(items, list) or any(not isinstance(s, dict) for s in items):
                errors.append(f"{field} at {time:g} s: missing or malformed")
                continue
            actual = {s.get(key): s for s in items}
            if set(actual) != set(needed) or len(actual) != len(items):
                errors.append(f"{field} at {time:g} s: expected {list(needed)}, got {[s.get(key) for s in items]}")
            for name in needed.keys() & actual.keys():
                got = actual[name]
                if field == "sockets":
                    bone = slots[name]
                    if got.get("parent") != bone:
                        errors.append(f"socket {name} at {time:g} s: expected parent {bone}")
                    try:
                        distance, axes = _frame_off(engine, got, moves[bone] @ frames[name])
                    except (ValueError, KeyError, TypeError):
                        distance = axes = float("inf")
                    if not axes <= 0.001:
                        errors.append(f"socket {name} at {time:g} s: axes differ by {axes:.5g}")
                    observe("attachment", name, time, distance)
                else:
                    shape = shapes[name]
                    kind, bone = shape["shape"], shape["bone"]
                    if got.get("shape") != kind or got.get("bone") != bone:
                        errors.append(f"collision {name} at {time:g} s: expected {kind} on {bone}")
                    want = shape_points(shape) @ moves[bone][:3, :3].T + moves[bone][:3, 3]
                    points = _points(frame, got.get(ENGINE_POINTS[kind]), len(want))
                    distance = _apart(points, want) if points is not None else float("inf")
                    if kind == "capsule":
                        radius = got.get("radius")
                        delta = abs(radius / frame.scale - shape["radius"]) if isinstance(radius, (int, float)) else float("inf")
                        distance = max(distance, delta) if np.isfinite(delta) else float("inf")
                    observe("collision", name, time, distance)
    return errors, {f"{f}_pose_worst_mm": round(d * 1000, 4) if np.isfinite(d) else None for f, d in worst.items()}


def compare_skin(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """(mismatches, checks) for the skeleton, the skin and the test clip."""
    got = receipt.get("skin")
    if getattr(bundle, "skin", None) is None:
        return (["skin: the engine reports a skin, the bundle has none"] if got else []), {}
    if not isinstance(got, dict):
        return ["skin: missing from the receipt"], {}
    out, checks = _compare_level(engine, bundle, got, 0)
    if len(bundle.levels) == 1:
        return out, checks
    others = got.get("far")
    if not isinstance(others, list) or len(others) != len(bundle.levels) - 1:
        return out + ["skin: expected the bound vertices and poses of every far level"], checks
    checks["far"] = []
    identity = got.get("skeleton")
    shared = isinstance(identity, str) and bool(identity)
    for k, item in enumerate(others, 1):
        if not isinstance(item, dict) or item.get("level") != k:
            out.append(f"skin: missing level {k} in the engine's pose samples")
            shared = False
            continue
        if item.get("skeleton") != identity:
            shared = False
        failures, proof = _compare_level(engine, bundle, item, k)
        checks["far"].append(proof)
        out.extend(f"level {k}: {why}" for why in failures)
    checks["shared_skeleton"] = shared
    if not shared:
        out.append("skin: the levels did not report a single shared skeleton in the engine")
    return out, checks


def _compare_level(engine, bundle, got, level):
    out: list[str] = []
    frame = FRAMES[engine]
    ref = reference(bundle, level)
    checks: dict = {"skinned_by": got.get("skinned_by")}
    if got.get("skinned_by") not in SKINNED_BY:
        out.append(f"skin: skinned_by {got.get('skinned_by')!r}, expected one of {list(SKINNED_BY)}")

    # The bones at rest.
    bones = got.get("bones")
    if not isinstance(bones, list) or not all(isinstance(b, dict) for b in bones):
        out.append(f"skin bones: {bones!r} is not a list of bones")
        bones = []
    by_name = {b.get("name"): b for b in bones}
    if sorted(map(str, by_name)) != sorted(ref["heads"]) or len(by_name) != len(bones):
        out.append(f"skin bones: {[b.get('name') for b in bones]}, expected {list(ref['heads'])}")
    head_worst = 0.0
    for name, want in ref["heads"].items():
        b = by_name.get(name)
        if b is None:
            continue
        if b.get("parent") != ref["parents"][name]:
            out.append(f"bone {name}: parent {b.get('parent')!r}, expected {ref['parents'][name]!r}")
        head = _points(frame, [b.get("head")])
        d = float(np.linalg.norm(head[0] - want)) if head is not None else float("inf")
        head_worst = max(head_worst, d)
        if not d <= REST_TOLERANCE_M:
            out.append(f"bone {name}: head at rest off by {d * 1000:.3f} mm in the program frame")
    checks["bone_rest_worst_mm"] = round(head_worst * 1000, 4) if np.isfinite(head_worst) else None

    # The vertices at rest, matched to the bundle's places.
    rest = _points(frame, (got.get("rest") or {}).get("position"))
    if rest is None or not len(rest):
        out.append("skin rest: no vertices from the engine")
        return out, checks
    # Each sample of the test clip.
    poses = got.get("poses")
    if not isinstance(poses, list):
        poses = []
    worst: dict[str, float | None] = {}
    positions = {}
    bone_worst = 0.0
    for t in ref["samples"]:
        entry = next((p for p in poses if isinstance(p, dict) and isinstance(p.get("at"), (int, float))
                      and abs(float(p["at"]) - t) <= TIME_TOLERANCE_S), None)
        if entry is None:
            out.append(f"skin at {t:g} s: no pose from the engine")
            worst[f"{t:g}"] = None
            continue
        pos = _points(frame, entry.get("position"), len(rest))
        if pos is None:
            out.append(f"skin at {t:g} s: the positions are malformed or not one per rest vertex")
            worst[f"{t:g}"] = None
            continue
        positions[t] = pos
        heads = entry.get("bones") if isinstance(entry.get("bones"), dict) else {}
        for name, want in ref["posed_heads"][t].items():
            head = _points(frame, [heads.get(name)])
            d = float(np.linalg.norm(head[0] - want)) if head is not None else float("inf")
            bone_worst = max(bone_worst, d)
            if not d <= POSE_TOLERANCE_M:
                out.append(f"bone {name} at {t:g} s: head off by {d * 1000:.3f} mm" if head is not None
                           else f"bone {name} at {t:g} s: no head from the engine")

    if level == 0:
        errors, bound_checks = _bound_objects(engine, bundle, [p for p in poses if isinstance(p, dict)])
        out.extend(errors)
        checks.update(bound_checks)
    pairs = [(pos, ref["poses"][t]) for t, pos in positions.items()]
    groups = None
    if bundle.sidecar.get("slots") and any(p.swap_slot is not None for p in bundle.levels[level][1]):
        label = np.concatenate([np.full(len(p.positions), p.swap_slot, dtype=object)
                                for p in bundle.levels[level][1]])
        actual = _vertex_slots(got.get("vertex_ranges"), len(rest))
        if actual is None or set(actual) != set(label):
            out.append("skin: missing or incorrect vertex ranges for the swap slots. Use the current importer")
        else:
            groups = (actual, label)
    match, at_rest, tracked = match_trajectories(rest, ref["rest"], pairs, REST_TOLERANCE_M, POSE_TOLERANCE_M,
                                                 groups=groups)
    lost = int((match < 0).sum())
    places = np.unique(np.rint(ref["rest"] / 1e-6).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1)
    covered = len(np.unique(places[at_rest]))
    total = int(places.max()) + 1
    checks.update({"vertices": len(rest), "places": total, "places_covered": covered})
    if lost:
        out.append(f"skin rest: {lost} of {len(rest)} engine vertices are where the bundle has none (0.1 mm)")
    if covered != total:
        out.append(f"skin rest: the engine's vertices reach {covered} of the bundle's {total} places")

    if not tracked.all():
        out.append(f"skin: {int((~tracked).sum())} bundle vertices have no matching engine trajectory")
    for t, pos in positions.items():
        ok = match >= 0
        d = np.linalg.norm(pos[ok] - ref["poses"][t][match[ok]], axis=1)
        w = float(d.max()) if len(d) else float("inf")
        worst[f"{t:g}"] = round(w * 1000, 4) if np.isfinite(w) else None
        far = int((~(d <= POSE_TOLERANCE_M)).sum())
        if far:
            out.append(f"skin at {t:g} s: {far} of {len(d)} vertices are more than 0.5 mm from the bundle's pose "
                       f"(worst {w * 1000:.3f} mm)")
    checks["pose_worst_mm"] = worst
    checks["bone_pose_worst_mm"] = round(bone_worst * 1000, 4) if np.isfinite(bone_worst) else None
    if groups is not None:
        # With swap slots (M1-51): the worst over the test clip of each slot's own vertices, and of the body's, each
        # engine vertex counted with the bundle vertex its trajectory matched.
        body = "<body>" if "body" in label else "body"
        label = np.where(label == None, body, label)  # noqa: E711
        ok = match >= 0
        apart = {name: [] for name in dict.fromkeys(label)}
        for t, pos in positions.items():
            d = np.linalg.norm(pos[ok] - ref["poses"][t][match[ok]], axis=1)
            for name in apart:
                apart[name].extend(d[label[match[ok]] == name])
        checks["slots_pose_worst_mm"] = {name: round(float(max(ds)) * 1000, 4) if ds else None for name, ds in apart.items()}
        out.extend(f"skin of {name}: no engine vertex follows it" for name, ds in apart.items() if not ds)
    return out, checks


def _vertex_slots(ranges, total):
    """Decode the engine's contiguous mesh ranges, validating lengths before allocating."""
    if not isinstance(ranges, list):
        return None
    result = np.empty(total, dtype=object)
    first = 0
    for row in ranges:
        if not isinstance(row, dict) or "slot" not in row:
            return None
        name, count = row["slot"], row.get("count")
        if (name is not None and not isinstance(name, str)) or type(count) is not int or not 0 < count <= total - first:
            return None
        result[first:first + count] = name
        first += count
    return result if first == total else None
