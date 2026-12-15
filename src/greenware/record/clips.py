"""Constructor and record validation for sampled skeletal motion.

A take occupies one binary table. Each row stores time, xyzw turns and
xyz shifts, in skeleton order within each block. No buffer is appended
until the complete take is valid.
"""
from __future__ import annotations

from collections.abc import Mapping
import re

import numpy as np


def check_name(name, existing):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", name):
        raise ValueError("a clip name begins with a letter and uses up to 64 letters, digits, - or _")
    if name.casefold() in ("test", "reset"):
        raise ValueError(f"clip {name!r} is reserved for the diagnostic sweep or the game engine reset pose")
    if name.casefold() in existing:
        raise ValueError(f"duplicate clip name {name!r}. Give each take its own name, even ignoring case")


def _numbers(data, label):
    try:
        if not isinstance(data, np.ndarray) and any(
                isinstance(v, (bool, np.bool_)) for v in np.asarray(data, dtype=object).flat):
            raise ValueError
        a = np.asarray(data)
        if a.dtype.kind not in "iuf":
            raise ValueError
        a = a.astype(np.float64)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{label} needs an array of finite numbers") from exc
    if not np.isfinite(a).all():
        raise ValueError(f"{label} must be finite")
    return a


def check_times(times):
    if times.ndim != 1 or len(times) < 2 or not np.isfinite(times).all():
        raise ValueError("a clip needs at least two finite times in seconds")
    if times[0] != 0:
        raise ValueError("start the clip at zero seconds")
    if not np.all(times[1:] > times[:-1]):
        raise ValueError("clip times must be strictly increasing even after conversion to float32 seconds")


def _track(values, name, size, n):
    data = _numbers(values, f"clip track for {name!r}")
    if data.shape != (n, size):
        raise ValueError(f"the track for bone {name!r} must have shape ({n}, {size}), got {data.shape}")
    if size == 3:
        if (np.abs(data) > np.finfo(np.float32).max).any():
            raise ValueError(f"clip translations on {name!r} must fit in finite float32 metres")
        return data
    scale = np.abs(data).max(axis=1, keepdims=True)
    if not np.all(scale):
        raise ValueError(f"the clip has a zero quaternion on bone {name!r}. Use (0, 0, 0, 1) for rest")
    data /= scale
    data /= np.linalg.norm(data, axis=1, keepdims=True)
    # Keep equivalent q and -q on the nearer hemisphere for engine interpolators.
    data[0] *= -1 if data[0, 3] < 0 else 1
    signs = np.where(np.sum(data[1:] * data[:-1], axis=1) < 0., -1, 1)
    data[1:] *= np.cumprod(signs)[:, None]
    return data


def record_clip(name, times, rotations, translations, bones, resolve, store):
    t = _numbers(times, f"clip {name!r} times")
    check_times(t)
    with np.errstate(over="ignore"):
        check_times(t.astype(np.float32))
    columns = [t[:, None]]
    record = {"name": name}
    for kind, supplied, size in (("rotations", rotations, 4), ("translations", translations, 3)):
        tracks = {}
        if supplied is not None:
            if not isinstance(supplied, Mapping):
                raise ValueError(f"clip {kind} must map bones to samples")
            for key, values in supplied.items():
                joint = resolve(key)
                if not isinstance(joint, str) or joint not in bones or joint in tracks:
                    raise ValueError(f"clip {kind} need distinct bones from this asset, got {joint!r}")
                tracks[joint] = values
        record[kind] = [joint for joint in bones if joint in tracks]
        columns.extend(_track(tracks[joint], joint, size, len(t)) for joint in record[kind])
    if len(columns) == 1:
        raise ValueError(f"clip {name!r} needs at least one rotation or translation track")
    record["samples"] = store.add_array(np.column_stack(columns), dtype="f4")
    return record


def read_samples(clip, binary):
    rows = binary.read_array(clip.samples, expected_dtype="f4",
                             expected_cols=1 + 4*len(clip.rotations) + 3*len(clip.translations))
    check_times(rows[:, 0])
    if not np.isfinite(rows).all():
        raise ValueError(f"clip {clip.name!r} has non-finite samples")
    split = 1 + 4*len(clip.rotations)
    q = rows[:, 1:split].reshape(len(rows), len(clip.rotations), 4)
    if not np.allclose(np.linalg.norm(q, axis=2), 1., rtol=0., atol=2e-6):
        raise ValueError(f"clip {clip.name!r} must contain normalized rotations")
    return rows[:, 0], q, rows[:, split:].reshape(len(rows), len(clip.translations), 3)
