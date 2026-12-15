"""Opt-in preparation of large or finely weighted local Studio meshes.

A split keeps indexed surface data. Snapping skin coefficients to Studio's
byte grid is lossy. Keep the original bundle and the conversion receipt.
Neither operation changes the default importer or its native tolerances.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import hashlib
import json

import numpy as np

from greenware.errors import GreenwareError
from greenware.ops.roblox_asset import _asset_plan, _part_key
from greenware.record.weights import quantised

_NOTE = "original skin precision (explicitly converted to whole 255ths)"
_TAG = "greenware-studio-weights-1"


def _piece(mesh, faces):
    vertices, local = np.unique(faces.ravel(), return_inverse=True)
    fields = {}
    for name in ("positions", "normals", "uv0", "colors", "tangents", "joints", "weights"):
        data = getattr(mesh, name)
        if data is not None:
            fields[name] = data[vertices]
    uv = {i: values[vertices] for i, values in mesh.uv_sets.items()}
    part = replace(mesh, indices=local.reshape(-1, 3).astype(faces.dtype), uv_sets=uv, **fields)
    return part, vertices


def split_plan(bundle, *, max_triangles: int = 20_000, counts: dict[str, int] | None = None) -> tuple[dict, dict]:
    """Make an editable plan while open_bundle pins the revision. Keep weights unchanged.

    Each source key is 'level/node/slot/material', with absent fields empty.
    Request exact positive piece counts by source key to stabilize identities
    across revisions. A missing key or insufficient count is an error.
    Return (plan, pieces) with a source vertex index per local vertex and a
    zero-based, half-open source face interval per piece. Shared seam vertices
    can occur in several pieces. Faces are never repeated, reordered or removed.
    """
    if type(max_triangles) is not int or not 1 <= max_triangles <= 20_000:
        raise ValueError("max_triangles must be an integer from 1 through 20000")
    if counts is not None and not isinstance(counts, dict):
        raise ValueError("counts must map source keys to exact piece counts")
    requested = dict(counts or {})
    levels, piece_keys, pieces, seen = [], [], {}, set()
    for level, (doc, meshes) in enumerate(bundle.levels):
        children, keys = [], []
        for mesh in meshes:
            source = _part_key(level, mesh)
            if source in seen:
                raise GreenwareError("ROBLOX_UNSUPPORTED", f"repeated Studio identity {source}",
                                     "give each source batch a separate material")
            seen.add(source)
            faces = mesh.indices
            n = len(faces)
            minimum = (n + max_triangles - 1) // max_triangles
            count = requested.pop(source, minimum)
            if type(count) is not int or not 1 <= count <= n or count < minimum:
                raise ValueError(f"{source} needs an integer piece count from {max(1, minimum)} to {n}")
            if count > 1 and (faces.min() < 0 or faces.max() >= len(mesh.positions)
                              or len(np.unique(faces)) != len(mesh.positions)):
                raise ValueError(f"{source} has invalid indices or unused vertices. Clean it before splitting.")
            for i in range(count):
                start, stop = n * i // count, n * (i + 1) // count
                if count == 1:
                    key, part, vertices = source, mesh, np.arange(len(mesh.positions))
                else:
                    key = f"{source}/piece_{i+1}"
                    part, vertices = _piece(mesh, faces[start:stop])
                pieces[key] = dict(source=source, count=count, start=start, stop=stop, vertices=vertices.tolist())
                children.append(part)
                keys.append(key)
        levels.append((doc, children))
        piece_keys.append(keys)
    if requested:
        raise ValueError(f"unknown source key in counts: {next(iter(requested))!r}")
    return _asset_plan(replace(bundle, levels=levels), piece_keys), pieces


def _digest(data):
    raw = json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def _skinned(plan):
    if not isinstance(plan, dict) or plan.get("schema") != "greenware-studio-1":
        raise ValueError("expected an editable Studio plan")
    result = {}
    for level in plan["levels"]:
        for p in level["primitives"]:
            if "joints" not in p and "weights" not in p:
                continue
            if "weights" not in p or "joints" not in p or p["key"] in result:
                raise ValueError("expected one set of joints and weights per Studio part")
            result[p["key"]] = p
    return result


def _snap(p, bones):
    n = len(p["positions_m"])
    for name, kinds in (("weights", (float, int)), ("joints", (int,))):
        rows = p[name]
        if (not isinstance(rows, list) or not n or len(rows) != n
                or any(not isinstance(row, list) or len(row) != 4
                       or any(type(x) not in kinds for x in row) for row in rows)):
            raise ValueError(f"expected four numeric {name} per vertex on {p['key']}")
    ids = np.asarray(p["joints"])
    w = np.asarray(p["weights"], dtype=float)
    if (not np.isfinite(w).all() or w.min() < 0 or w.max() > 1 or np.max(abs(w.sum(1) - 1)) > 1e-6
            or ids.min() < 0 or ids.max() >= bones or not 1 <= bones <= 256):
        raise ValueError(f"invalid joint index, weight or sum on {p['key']}")
    active = np.sort(np.where(w > 0, ids, -1), axis=1)
    if ((active[:, 1:] == active[:, :-1]) & (active[:, 1:] >= 0)).any():
        raise ValueError(f"duplicate active bone on {p['key']}")
    # Use the same largest-remainder rule as the author, including bone-ID
    # ties. Put the shares back into the original columns. No joint ID changes.
    picked, values = quantised(w, ids)
    match = (ids[:, :, None] == picked[:, None, :]) & (w > 0)[:, :, None]
    after = np.sum(values[:, None, :] * match, axis=2).astype(float)
    if not (np.rint(after * 255).sum(axis=1) == 255).all():
        raise ValueError(f"unrepresentable skin on {p['key']}")
    delta = abs(after - w)
    changes = np.flatnonzero(delta.max(axis=1))
    prior = [[int(i), p["weights"][i]] for i in changes]
    for i in changes:
        p["weights"][i] = after[i].tolist()
    return dict(vertices=n, changed=len(prior), zeroed=int(((w > 0) & (after == 0)).sum()),
                max_error=float(delta.max()), max_l1_error=float(delta.sum(axis=1).max()),
                max_sum_error_before=float(abs(w.sum(axis=1) - 1).max()),
                max_sum_error_after=float(abs(after.sum(axis=1) - 1).max()), rows=prior)


def snap_skin(plan: dict) -> tuple[dict, dict]:
    """Return a fresh plan with weights in whole 255ths and a JSON undo receipt.

    Normalize only valid input shares. Break equal remainders by lower joint
    index. Inspect each part's zeroed influence count, maximum absolute change
    and largest total change at one vertex before accepting this approximation.
    The undo rows contain original values. Keep them beside the adapted plan.
    """
    result = deepcopy(plan)
    parts = {k: _snap(p, len(result["bones"])) for k, p in _skinned(result).items()}
    note = any(row["changed"] for row in parts.values()) and _NOTE not in result["skipped"]
    if note:
        for entry in (result, *result["levels"]):
            entry["skipped"] = [*entry["skipped"], _NOTE]
    return result, dict(schema=_TAG, before_sha256=_digest(plan), after_sha256=_digest(result),
                        added_note=note, parts=parts)


def restore_skin(plan: dict, receipt: dict) -> dict:
    """Recover the original editable plan. Verify both digests before returning.

    This reverses the Python preparation, not edits in an existing place.
    """
    if (not isinstance(receipt, dict) or receipt.get("schema") != _TAG
            or receipt.get("after_sha256") != _digest(plan)):
        raise ValueError("the skin receipt does not match this Studio plan")
    restored = deepcopy(plan)
    try:
        pieces = _skinned(restored)
        if pieces.keys() != receipt["parts"].keys():
            raise ValueError("different skin parts in this receipt")
        for key, p in pieces.items():
            for index, row in receipt["parts"][key]["rows"]:
                if type(index) is not int or not 0 <= index < len(p["weights"]):
                    raise ValueError("invalid vertex in skin receipt")
                p["weights"][index] = list(row)
        if receipt["added_note"]:
            for entry in (restored, *restored["levels"]):
                entry["skipped"].remove(_NOTE)
        if _digest(restored) != receipt["before_sha256"]:
            raise ValueError("the recovered plan differs from the original")
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("incomplete Studio skin receipt") from exc
    return restored
