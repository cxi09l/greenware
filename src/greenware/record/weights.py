"""Four bone influences in two or three little-endian words per vertex.

An authored mesh uses a local, lexically ordered table, independent of the
skeleton onto which it will be placed. A vertex holds four byte indices
followed by four unsigned shares, each one or two bytes wide. The draw
maps the table to asset bones.
"""
from __future__ import annotations

import numpy as np

from greenware.author.bones import INFLUENCES
from greenware.record.limits import LIMITS


def quantised(weights: np.ndarray, bone_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Automatic skinning keeps its four influences per vertex in whole 255ths."""
    ids, whole = _whole_shares(weights, bone_ids, 255)
    return ids, (whole / 255.).astype(np.float32)


def _whole_shares(weights: np.ndarray, bone_ids: np.ndarray, units: int) -> tuple[np.ndarray, np.ndarray]:
    """Award spare units by largest remainder, breaking ties in bone order. Pad with zeroes."""
    # Rounded first, so two coincident vertices of different parts (a knee's two rings), whose shares differ only
    # in the last bit, get the same weights, ties going to the earlier bone.
    weights = np.round(weights, 9)
    n, nb = weights.shape
    order = np.lexsort((np.broadcast_to(bone_ids, (n, nb)), -weights), axis=1)[:, :INFLUENCES]
    top = np.take_along_axis(weights, order, axis=1)
    ids = np.take_along_axis(np.broadcast_to(bone_ids, (n, nb)), order, axis=1)
    total = top.sum(axis=1, keepdims=True)
    scaled = top / total * float(units)
    whole = np.floor(np.round(scaled, 6))
    left = (units - whole.sum(axis=1)).astype(np.int64)
    rem = np.round(scaled - whole, 6)
    rank = np.argsort(np.lexsort((ids, -rem), axis=1), axis=1)  # each slot's place by remainder, then bone
    whole += rank < left[:, None]
    ids = np.where(whole > 0, ids, 0)
    k = top.shape[1]
    if k < INFLUENCES:
        padding = ((0, 0), (0, INFLUENCES - k))
        ids = np.pad(ids, padding)
        whole = np.pad(whole, padding)
    return ids.astype(np.uint8, copy=False), whole


def _layout(bits):
    if not isinstance(bits, int) or bits not in (8, 16):
        raise ValueError("mesh weight_bits must be 8 or 16")
    return np.dtype("<u2" if bits == 16 else "u1"), (1 << bits) - 1


def pack(columns, n: int, name_pattern, *, bits: int = 8):
    """Read one column at a time to avoid an N by skeleton-size temporary."""
    dtype, units = _layout(bits)
    if not isinstance(columns, dict) or not 1 <= len(columns) <= LIMITS["bones"]:
        raise ValueError(f"mesh weights need a mapping of 1 to {LIMITS['bones']} bone names to vertex shares")
    for name in columns:
        if not isinstance(name, str) or not name_pattern.fullmatch(name):
            raise ValueError(f"mesh weights have an invalid bone name {name!r}")
    names = sorted(columns)
    shares = np.zeros((n, INFLUENCES), dtype=np.float64)
    ids = np.zeros((n, INFLUENCES), dtype=np.uint8)
    count = np.zeros(n, dtype=np.uint8)
    for i, name in enumerate(names):
        col = np.asarray(columns[name])
        if col.shape != (n,) or col.dtype.kind not in "fiu" or not np.all(np.isfinite(col)):
            raise ValueError(f"mesh weights for {name} must be {n} finite numbers, one per vertex")
        bad = np.flatnonzero((col < 0) | (col > 1))
        if len(bad):
            raise ValueError(f"mesh weights for {name} must be between 0 and 1. Check vertex {bad[0]}")
        rows = np.flatnonzero(col > 0)
        slots = count[rows]
        full = np.flatnonzero(slots == INFLUENCES)
        if len(full):
            raise ValueError(f"mesh weights at vertex {rows[full[0]]} use more than four bones. "
                             "Keep up to four and make their shares sum to one")
        ids[rows, slots] = i
        shares[rows, slots] = col[rows]
        count[rows] += 1
    sums = shares.sum(axis=1)
    bad = np.flatnonzero(np.abs(sums - 1.0) > 1e-6)
    if len(bad):
        raise ValueError(f"mesh weights must sum to 1 at each vertex. At vertex {bad[0]} they sum to "
                         f"{sums[bad[0]]:.9g}")
    indices, whole = _whole_shares(shares, ids, units)
    data = np.concatenate([indices, whole.astype(dtype).view(np.uint8)], axis=1)
    return names, data.view("<u4")


def unpack(binary, params, n: int):
    """Check the actual bytes too, including rows a triangle never uses."""
    dtype, units = _layout(params.get("weight_bits", 8))
    rows = binary.read_array(params["weights"], expected_dtype="u4", expected_cols=1 + dtype.itemsize,
                             expected_rows=n)
    data = np.ascontiguousarray(rows, dtype="<u4").view(np.uint8)
    indices, shares = data[:, :4], data[:, 4:].view(dtype)
    bad = (shares.sum(axis=1) != units) | (indices.max(axis=1) >= len(params["weight_bones"]))
    bad |= np.any((shares == 0) & (indices != 0), axis=1)
    active = np.sort(np.where(shares > 0, indices, 255), axis=1)
    bad |= np.any((active[:, 1:] == active[:, :-1]) & (active[:, 1:] != 255), axis=1)
    if np.any(bad):
        raise ValueError(f"mesh weights at vertex {np.flatnonzero(bad)[0]} need distinct bone indices in range, "
                         f"shares summing to {units} and zeroes in empty slots. Rebuild from the source")
    return indices, shares.astype(np.float32) / units
