"""Compare every level as an engine holds it, triangle by triangle, with the bundle.

Each receipt carries `corners`: level 0's triangles as the engine stores them, three corners each, in the
engine's own frame: positions, normals and every UV set, raw, and `material`, the name of the material the
engine draws each triangle with. Every far level's entry in `levels` carries its own `corners` the same way.

Engines may reorder, weld or split vertices, list triangles in any order and start a triangle at any of its
corners. So triangles are matched by what they are, not by index, one engine triangle to one bundle triangle:
the same three corners in the same turning order (after the engine's own winding rule), each at its place
(within 0.1 mm, mapped back to the program frame) with its normal and UV0 (within 1e-6), and the same
material. A face dropped, repeated, flipped, moved, given other UVs or another material leaves a triangle on
one side or the other unmatched.

Also, corner by corner:
- every engine corner must match a bundle corner by place and normal;
- every named value at every matched corner must be the bundle's within 1e-6 (see compare_values);
- each part's bounds, grouped by the engine's own `part` value, must match the bundle's within 0.1 mm;
- facing: every triangle must wind as the engine's front-face rule expects (see FACING).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from greenware.bundle.frame import from_gltf
from greenware.bundle.read import Bundle
from greenware.matrix.engines import FRAMES

GRID = 1e-4  # 0.1 mm
VALUE_TOLERANCE = 1e-6  # a named value, as the engine holds it, against the bundle's float
UV0_TOLERANCE = 1e-6  # UV0 as the engine holds it; measured at 3e-8 at most, from turning V up and back
NORMAL_DOT = 0.999  # two normals agree when their unit vectors are this close

# cross(b - a, c - a) . normal, in the engine's frame, is positive (+1) or negative (-1) for a front
# face. Right-handed engines with counter-clockwise fronts (Blender, three.js) give +1. Godot keeps
# glTF's frame but draws clockwise fronts, so its importer reverses the order: -1. Unity is left-handed
# and clockwise, and glTFast reverses the order as it reflects X: +1. Unreal is left-handed and
# clockwise; the axis swap alone turns glTF's order clockwise: -1.
FACING = {"blender": 1, "three": 1, "godot": -1, "unity": 1, "unreal": -1}


@dataclass
class Corners:
    position: np.ndarray  # (n, 3) program frame, metres
    normal: np.ndarray  # (n, 3) program frame
    uv: dict[int, np.ndarray]  # set -> (n, 2), glTF convention
    material: np.ndarray | None = None  # (n / 3,) each triangle's material name; None where not reported
    color: np.ndarray | None = None  # linear RGBA, one row per corner


def bundle_corners(bundle: Bundle, level: int = 0) -> Corners:
    """The level's corners in the asset at rest, in the program frame; moving parts in their nodes' places."""
    return _stored_corners(bundle.at_rest(level))


def _stored_corners(primitives, move=None) -> Corners:
    pos, nrm, uvs, mats = [], [], {}, []
    colors = []
    for p, rest_pos, rest_nrm in primitives:
        idx = p.indices.reshape(-1)
        points, normals = from_gltf(rest_pos[idx]), from_gltf(rest_nrm[idx])
        if move is not None:
            points = points @ move[:3, :3].T + move[:3, 3]
            normals = normals @ move[:3, :3].T
        pos.append(points)
        nrm.append(normals)
        rgba = getattr(p, "colors", None)
        if rgba is not None:
            rgba = rgba[idx]
            if rgba.shape[1] == 3:
                rgba = np.column_stack([rgba, np.ones(len(rgba))])
        colors.append(rgba)
        mats.extend([p.material] * (len(idx) // 3))
        for channel, data in {0: p.uv0, **p.uv_sets}.items():
            uvs.setdefault(channel, []).append(data[idx].astype(np.float64))
    rgba = None
    if any(c is not None for c in colors):
        rgba = np.concatenate([c if c is not None else np.ones((len(points), 4))
                               for c, points in zip(colors, pos)])
    return Corners(np.concatenate(pos), np.concatenate(nrm), {channel: np.concatenate(rows) for channel, rows in uvs.items()},
                   np.array(mats, dtype=object), rgba)


def subtree(sidecar: dict, node: str) -> set[str]:
    """A joint's node and every node that rides on it."""
    parent = {j["node"]: j["parent"] for j in sidecar.get("joints", [])}
    out = {node}
    changed = True
    while changed:
        changed = False
        for child, up in parent.items():
            if up in out and child not in out:
                out.add(child)
                changed = True
    return out


def _to_program() -> np.ndarray:
    from greenware.bundle.frame import TO_GLTF

    c = np.eye(4)
    c[:3, :3] = TO_GLTF
    return c


def joint_move(bundle: Bundle, node: str, amount: float, level: int = 0) -> np.ndarray:
    """A joint moved `amount` (metres or degrees), as a 4x4 in the program frame that takes its node, and every
    node on it, from where they are at rest to where they land."""
    from greenware.bundle.read import node_rest
    from greenware.draw.nodes import motion
    from greenware.record.schema import MovesRecord

    joint = next(j for j in bundle.sidecar["joints"] if j["node"] == node)
    c = _to_program()
    world = c.T @ node_rest(bundle.levels[level][0])[node] @ c  # the node's frame at rest, program frame
    moves = MovesRecord(kind=joint["kind"], axis=joint["axis"], limits=joint["limits"])
    return world @ motion(moves, amount) @ np.linalg.inv(world)


def socket_frames(bundle: Bundle, node: str | None = None, amount: float = 0.0, level: int = 0) -> dict:
    """Each attachment point's frame (a 4x4 in the program frame, by its node's name) in the asset at rest, or
    with the joint `node` moved `amount`."""
    from greenware.bundle.read import node_rest

    c = _to_program()
    rest = node_rest(bundle.levels[level][0])
    out = {a["node"]: c.T @ rest[a["node"]] @ c for a in bundle.sidecar.get("attachments", [])}
    if node is not None:
        move, inside = joint_move(bundle, node, amount, level), subtree(bundle.sidecar, node)
        for a in bundle.sidecar.get("attachments", []):
            if a["parent"] in inside:
                out[a["node"]] = move @ out[a["node"]]
    return out


def moved_corners(bundle: Bundle, node: str, amount: float, level: int = 0) -> Corners:
    """Where the bundle says a joint's node and the nodes on it land, moved `amount` (metres or degrees) along
    or about its axis: the level's corners in the program frame, the rest of the asset left out."""
    move = joint_move(bundle, node, amount, level)
    inside = subtree(bundle.sidecar, node)
    return _stored_corners((item for item in bundle.at_rest(level) if item[0].node in inside), move)


def engine_corners(engine: str, corners: dict) -> Corners:
    frame = FRAMES[engine]
    pos = frame.to_program(np.asarray(corners["position"], dtype=np.float64))
    nrm = (np.asarray(corners["normal"], dtype=np.float64)) @ frame.axes
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    uv = {}
    for k, v in corners.get("uv", {}).items():
        try:
            uv[int(k)] = np.asarray(v, dtype=np.float64)
        except (TypeError, ValueError):
            uv[int(k)] = np.empty((0,))  # ragged or not numbers: reported as a malformed set
    if 0 in uv and uv[0].ndim == 2 and corners.get("uv0_v_up"):
        uv[0] = np.column_stack([uv[0][:, 0], 1.0 - uv[0][:, 1]])
    names = corners.get("material")
    material = np.array([str(m) for m in names], dtype=object) if isinstance(names, list) else None
    try:
        color = np.asarray(corners["color"], dtype=np.float64) if "color" in corners else None
    except (TypeError, ValueError):
        color = np.empty((0, 4))
    return Corners(pos, nrm, uv, material, color)


def candidates(engine: Corners, bundle: Corners) -> list[list[int]]:
    """For each engine corner, every bundle corner at its place (within 0.1 mm) with its normal, nearest
    first. Parts can touch, so one place may hold corners of several parts."""
    cells: dict[tuple, list[int]] = {}
    keys = np.rint(bundle.position / GRID).astype(np.int64)
    for i, k in enumerate(map(tuple, keys)):
        cells.setdefault(k, []).append(i)
    ekeys = np.rint(engine.position / GRID).astype(np.int64)
    offsets = [(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)]
    out = []
    for i, k in enumerate(map(tuple, ekeys)):
        found = []
        for o in offsets:
            for j in cells.get((k[0] + o[0], k[1] + o[1], k[2] + o[2]), ()):
                d = float(np.linalg.norm(engine.position[i] - bundle.position[j]))
                if d <= GRID and float(engine.normal[i] @ bundle.normal[j]) > 0.999:
                    found.append((d, j))
        out.append([j for _, j in sorted(found)])
    return out


def match(engine: Corners, bundle: Corners, found: list[list[int]] | None = None) -> np.ndarray:
    """For each engine corner, the index of the nearest matching bundle corner, or -1."""
    found = candidates(engine, bundle) if found is None else found
    return np.array([c[0] if c else -1 for c in found], dtype=np.int64)


def compare_values(e: Corners, b: Corners, found: list[list[int]], values: dict) -> tuple[list[str], dict]:
    """Every named value in the sidecar, read where the sidecar says it lives, at every matched corner: each
    must be the bundle's within 1e-6. A corner passes when one bundle corner at its place and normal agrees
    on every value at once, since touching parts can share a place. NaN never passes. Returns (mismatches,
    the worst difference per name)."""
    out: list[str] = []
    names, ecols, bcols = [], [], []
    n = len(e.position)
    for name, where in sorted(values.items()):
        s, ch = where["set"], "xy".index(where["channel"])
        arr = e.uv.get(s)
        if arr is None:
            out.append(f"value {name}: UV set {s} is missing in the engine")
            continue
        if arr.ndim != 2 or arr.shape[0] != n or arr.shape[1] < 2:
            out.append(f"value {name}: UV set {s} has shape {arr.shape}; expected ({n}, 2), one pair a corner")
            continue
        names.append(name)
        ecols.append(arr[:, ch])
        bcols.append(b.uv[s][:, ch])
    if not names:
        return out, {}
    ev, bv = np.column_stack(ecols), np.column_stack(bcols)
    worst = np.zeros(len(names))
    off = np.zeros(len(names), dtype=np.int64)
    for i, c in enumerate(found):
        if not c:
            continue  # reported as unmatched
        diffs = np.abs(bv[c] - ev[i])
        diffs[np.isnan(diffs)] = np.inf  # NaN counts as infinitely far
        best = diffs[int(np.argmin(diffs.max(axis=1)))]
        off += ~(best <= VALUE_TOLERANCE)
        worst = np.maximum(worst, best)
    for name, w, k in zip(names, worst, off):
        if k:
            out.append(f"value {name}: off by up to {w:.3g} at {k} of {n} corners; expected within "
                       f"{VALUE_TOLERANCE:g}")
    return out, {name: (float(w) if np.isfinite(w) else None) for name, w in zip(names, worst)}


ROTATIONS = ((0, 1, 2), (1, 2, 0), (2, 0, 1))  # the three corners a triangle may start at, turning the same way


def _triangles(c: Corners, reverse: bool):
    """(positions, normals, UV0 or None) per triangle, (t, 3, ...), turning as the bundle's do."""
    pos, nrm = c.position.reshape(-1, 3, 3), c.normal.reshape(-1, 3, 3)
    uv = c.uv.get(0)
    uv = uv.reshape(-1, 3, 2) if uv is not None and uv.ndim == 2 and uv.shape == (len(c.position), 2) else None
    if reverse:
        pos, nrm = pos[:, [0, 2, 1]], nrm[:, [0, 2, 1]]
        uv = uv[:, [0, 2, 1]] if uv is not None else None
    color = c.color
    if color is not None and color.shape == (len(c.position), 4):
        color = color.reshape(-1, 3, 4)
        if reverse:
            color = color[:, [0, 2, 1]]
    else:
        color = None
    return pos, nrm, uv, color


def _one_to_one(found: list[list[int]], size: int) -> np.ndarray:
    """For each bundle triangle, the engine triangle matched to it, or -1: as many pairs as the candidates allow,
    each triangle used once (augmenting paths), so a repeated face cannot borrow its twin's match."""
    owner = np.full(size, -1, dtype=np.int64)
    for start in range(len(found)):
        if not found[start]:
            continue
        seen = np.zeros(size, dtype=bool)
        # iterative depth-first search for an augmenting path from `start`
        stack, path = [(start, iter(found[start]))], []
        while stack:
            i, options = stack[-1]
            j = next((j for j in options if not seen[j]), None)
            if j is None:
                stack.pop()
                if path:
                    path.pop()
                continue
            seen[j] = True
            path.append(j)
            if owner[j] < 0:
                for (ii, _), jj in zip(stack, path):
                    owner[jj] = ii
                break
            stack.append((int(owner[j]), iter(found[owner[j]])))
    return owner


def _triangle_values(corners: Corners, values: dict, reverse: bool):
    columns = []
    for field in values.values():
        uv = corners.uv.get(field["set"])
        if uv is None or uv.shape != (len(corners.position), 2):
            return None  # compare_values describes missing or malformed channels
        columns.append(uv[:, "xy".index(field["channel"])])
    if not columns:
        return None
    triangles = np.column_stack(columns).reshape(-1, 3, len(columns))
    return triangles[:, [0, 2, 1]] if reverse else triangles


def compare_triangles(engine_name: str, e: Corners, b: Corners, values: dict | None = None) -> tuple[list[str], dict]:
    """Every engine triangle against the bundle's, one to one (see the module's notes). Returns (mismatches, summary)."""
    out: list[str] = []
    if len(e.position) % 3:
        return [], {}  # reported by the corner count
    reverse = int(np.sign(np.linalg.det(FRAMES[engine_name].axes))) != FACING[engine_name]
    ep, en, euv, ec = _triangles(e, reverse)
    bp, bn, buv, bc = _triangles(b, False)
    if bc is not None and ec is None:
        out.append("COLOR_0: expected four colour channels per corner")
    # Godot and Unreal store colour in byte channels in the runtime mesh.
    color_tolerance = 1 / 255 + 1e-6 if engine_name in {"godot", "unreal"} else 1e-6
    ev = _triangle_values(e, values or {}, reverse)
    bv = _triangle_values(b, values or {}, False)
    near_color, near_value = 0, 0
    worst_color = 0.0
    if euv is None:
        out.append("UV0: missing from the engine's corners, or not one pair a corner")
    if e.material is None or len(e.material) != len(ep):
        out.append(f"material: the receipt names no material for each of its {len(ep)} triangles")
    cells: dict[tuple, list[int]] = {}
    for j, k in enumerate(map(tuple, np.rint(bp.mean(axis=1) / GRID).astype(np.int64))):
        cells.setdefault(k, []).append(j)
    offsets = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
    found: list[list[int]] = []
    near_uv, near_material = 0, 0  # triangles in a bundle face's place, but with other UV0 or another material
    worst_uv = 0.0
    wrong: dict[tuple, int] = {}
    for i, k in enumerate(map(tuple, np.rint(ep.mean(axis=1) / GRID).astype(np.int64))):
        hits, placed, uv_ok, material_ok, color_ok = [], False, False, False, False
        for o in offsets:
            for j in cells.get((k[0] + o[0], k[1] + o[1], k[2] + o[2]), ()):
                for r in ROTATIONS:
                    if np.linalg.norm(ep[i][list(r)] - bp[j], axis=1).max() > GRID:
                        continue
                    if (en[i][list(r)] * bn[j]).sum(axis=1).min() <= NORMAL_DOT:
                        continue
                    placed = True
                    if euv is not None:
                        du = float(np.abs(euv[i][list(r)] - buv[j]).max())
                        if not du <= UV0_TOLERANCE:
                            continue
                        worst_uv = max(worst_uv, du)
                    uv_ok = True
                    if e.material is not None and len(e.material) == len(ep) and e.material[i] != b.material[j]:
                        wrong[(e.material[i], b.material[j])] = wrong.get((e.material[i], b.material[j]), 0) + 1
                        continue
                    material_ok = True
                    if bc is not None:
                        if ec is None:
                            continue
                        difference = float(np.max(np.abs(ec[i][list(r)] - bc[j])))
                        if not difference <= color_tolerance:
                            continue
                        worst_color = max(worst_color, difference)
                    color_ok = True
                    if ev is not None and bv is not None and not np.all(np.abs(ev[i][list(r)] - bv[j]) <= VALUE_TOLERANCE):
                        continue
                    hits.append(j)
                    break
        found.append(sorted(set(hits)))
        if not hits and placed:
            near_uv += not uv_ok
            near_material += uv_ok and not material_ok
            near_color += material_ok and not color_ok
            near_value += color_ok
    owner = _one_to_one(found, len(bp))
    matched = int((owner >= 0).sum())
    extra, missing = len(ep) - matched, len(bp) - matched
    if extra or missing:
        out.append(f"triangles: {matched} of the engine's {len(ep)} match the bundle's {len(bp)} one to one by place, "
                   f"turning, normal, UV0 and material; {extra} extra in the engine, {missing} missing from it")
        used = set(owner[owner >= 0].tolist())
        repeats = sum(1 for i, c in enumerate(found) if c and i not in used)
        if repeats:
            out.append(f"triangles: {repeats} repeat a bundle face another engine triangle already matches")
        if euv is not None and near_uv:
            out.append(f"UV0: {near_uv} triangles sit where a bundle triangle does but carry other UV0 "
                       f"(within {UV0_TOLERANCE:g} expected)")
        if near_material:
            pairs = ", ".join(f"{g!r} where the bundle has {w!r}" for (g, w) in sorted(wrong))
            out.append(f"material: {near_material} triangles are drawn with another material: {pairs}")
    if near_value:
        out.append(f"named values: {near_value} triangles carry different values on their matched corners")
    summary = {"engine": len(ep), "bundle": len(bp), "matched": matched, "uv0_worst": worst_uv}
    if bc is not None:
        if near_color and ec is not None:
            out.append(f"COLOR_0: {near_color} triangles have other vertex colours (tolerance {color_tolerance:g})")
        summary.update(color_corners=matched * 3, color_worst=worst_color, color_tolerance=color_tolerance)
    return out, summary


def facing(engine_name: str, raw: dict) -> float:
    """The share of triangles that wind as the engine's front-face rule expects."""
    pos = np.asarray(raw["position"], dtype=np.float64).reshape(-1, 3, 3)
    nrm = np.asarray(raw["normal"], dtype=np.float64).reshape(-1, 3, 3).sum(axis=1)
    geo = np.cross(pos[:, 1] - pos[:, 0], pos[:, 2] - pos[:, 0])
    agree = np.sign(np.einsum("ij,ij->i", geo, nrm)) == FACING[engine_name]
    return float(agree.mean()) if len(agree) else 0.0


def level_corners(receipt: dict, level: int) -> dict | None:
    """A level's corners as the receipt reports them: level 0's in `corners`, a far level's in its `levels` entry."""
    if level == 0:
        return receipt.get("corners")
    entry = next((lv for lv in receipt.get("levels", []) if isinstance(lv, dict) and lv.get("level") == level), None)
    return entry.get("corners") if entry else None


def compare_corners(engine: str, receipt: dict, bundle: Bundle) -> tuple[list[str], dict]:
    """(mismatches, summary): every level's triangles and corners, each by place, turning, normal, UV0, material,
    every UV set and value, and each part's bounds. Level 0's summary is the top level; every far level's is in
    `levels`, by number, and the last also as `far`."""
    raw = level_corners(receipt, 0)
    if not raw:
        return ["corners: missing from the receipt"], {}
    out, summary = _compare_level(engine, raw, bundle, 0, "")
    # Older saved receipts contain the part channel only. Current adapters expose its native lookup table.
    if "part_names" in receipt:
        expected_names = {str(p["id"]): p["group"] for p in bundle.sidecar["parts"]}
        if receipt["part_names"] != expected_names:
            out.append("part names: imported ID-to-group lookup differs from the bundle")
        else:
            summary["part_names"] = len(expected_names)
    last = len(bundle.sidecar["levels"]) - 1
    for level in range(1, last + 1):
        far = level_corners(receipt, level)
        if not far:
            out.append(f"level {level} corners: missing from the receipt")
            continue
        far_out, far_summary = _compare_level(engine, far, bundle, level, f"level {level} ")
        far_summary["level"] = level
        summary.setdefault("levels", {})[str(level)] = far_summary
        if level == last:
            summary["far"] = far_summary
        out += far_out
    return out, summary


def _compare_level(engine: str, raw: dict, bundle: Bundle, level: int, label: str) -> tuple[list[str], dict]:
    out: list[str] = []
    e = engine_corners(engine, raw)
    b = bundle_corners(bundle, level)
    if len(e.position) % 3:
        out.append(f"{label}corners: {len(e.position)} is not a multiple of three")
    found = candidates(e, b)
    m = match(e, b, found)
    unmatched = int((m < 0).sum())
    if unmatched:
        out.append(f"{label}corners: {unmatched} of {len(m)} match no bundle corner by place (0.1 mm) and normal")
    face = facing(engine, raw)
    if face < 1.0:
        out.append(f"{label}facing: {face:.1%} of triangles wind as {engine}'s front faces should; expected all")
    summary = {"corners": int(len(m)), "unmatched": unmatched, "facing": face}
    # Corners can carry the paint while the engine's material draws without it; a receipt that can tell says so.
    for name in raw.get("colours_ignored_by", []):
        out.append(f"{label}COLOR_0: {engine}'s material {name!r} draws without its surface's vertex colours")
    triangle_mismatches, summary["triangles"] = compare_triangles(engine, e, b, bundle.sidecar.get("values"))
    out += [label + t for t in triangle_mismatches]
    value_mismatches, summary["values_worst"] = compare_values(e, b, found, bundle.sidecar.get("values", {}))
    out += [label + v for v in value_mismatches]
    part = bundle.sidecar.get("values", {}).get("part")
    part_set = e.uv.get(part["set"]) if part else None
    if part and part_set is not None and part_set.ndim == 2 and len(part_set) == len(e.position)             and part["set"] in b.uv:
        ch = "xy".index(part["channel"])
        e_ids = np.rint(e.uv[part["set"]][:, ch]).astype(int)
        b_ids = np.rint(b.uv[part["set"]][:, ch]).astype(int)
        worst = 0.0
        for pid in sorted(set(b_ids)):
            ep = e.position[e_ids == pid]
            bp = b.position[b_ids == pid]
            if len(ep) == 0:
                out.append(f"{label}part {pid}: no corners in the engine")
                continue
            d = max(np.abs(ep.min(0) - bp.min(0)).max(), np.abs(ep.max(0) - bp.max(0)).max())
            worst = max(worst, float(d))
            if d > GRID:
                out.append(f"{label}part {pid} bounds off by {d * 1000:.2f} mm in the program frame")
        summary["part_bounds_worst_mm"] = round(worst * 1000, 4)
    else:
        out.append(f"{label}corners: the part value's UV set is missing")
    return out, summary
