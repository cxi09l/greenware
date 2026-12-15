"""Colours and named values that come from a function of the program's (M2-06; a proposal).

A program runs in its own process and hands back a record, and a function cannot travel in a record. So that process,
once build(p) has returned, draws each part that has a function at every level that draws it, as the build will
(`draw.merge.part_mesh`), calls the function with those vertices, and writes what it gave into the record's binary
file. The build reads the answers back onto the same vertices: each level's answers carry the digest of the
positions they were given, and a build that would draw other vertices refuses instead of misplacing them.

The call: `fn(positions, normals)`, two float64 arrays of shape (n, 3), copies, in the part's own frame (the shape's
`at` and `turn` applied, the part's place not), one row for each vertex the level stores, seams counted twice. No
level number is given, on purpose: a value is a function of place, so far levels agree with full detail wherever
they meet. A value's function returns n numbers, each finite and within a 32-bit float; a colours function returns
(n, 3) RGB or (n, 4) RGBA, linear, from 0 to 1, as mesh(colors=) takes. Copies of one shape (parts()) give the same
vertices, so a function is called once for each different set of vertices and each copy carries its answer.
"""
from __future__ import annotations

import hashlib
import json
import sys
import traceback
from pathlib import Path
from typing import Any

import numpy as np

from greenware.errors import GreenwareError

FLOAT32_MAX = 3.4028234663852886e38


def warm_up() -> None:
    """Load what drawing needs before the program's functions are called, so the recipe can tell the modules the
    program's functions load from Greenware's own (run/child.py)."""
    import manifold3d  # noqa: F401
    import pydantic  # noqa: F401

    import greenware.draw.bevel  # noqa: F401
    import greenware.draw.bevel_result  # noqa: F401
    import greenware.draw.curved  # noqa: F401
    import greenware.draw.merge  # noqa: F401
    import greenware.draw.solids  # noqa: F401
    import greenware.levels.block  # noqa: F401
    import greenware.record.schema  # noqa: F401


def points_digest(positions: np.ndarray) -> str:
    """The SHA-256 of positions as the 32-bit floats a level stores."""
    return hashlib.sha256(np.ascontiguousarray(positions, dtype="<f4").tobytes()).hexdigest()


def describe(fn: Any) -> dict[str, Any]:
    """A function's name, and the file (its name only) and line it is defined at, when Python knows them."""
    code = getattr(fn, "__code__", None)
    out: dict[str, Any] = {"name": str(getattr(fn, "__qualname__", None) or type(fn).__name__)[:200]}
    if code is not None:
        out["file"] = Path(code.co_filename).name[:200]
        out["line"] = int(code.co_firstlineno)
    return out


def _shown(fn: Any) -> str:
    d = describe(fn)
    return d["name"] + (f" ({d['file']} line {d['line']})" if "line" in d else "")


def _program_frames(e: BaseException) -> str:
    """Where in the program's own files a function failed: the last frame outside Greenware and the installed
    packages, as the program's own failures are reported (run/child.py)."""
    import greenware

    own = str(Path(greenware.__file__).resolve().parent)
    installed = {str(Path(p).resolve()) for p in (sys.prefix, sys.base_prefix, sys.exec_prefix)}
    frames = []
    for f in traceback.extract_tb(e.__traceback__):
        where = str(Path(f.filename).resolve()) if f.filename and not f.filename.startswith("<") else ""
        if not where or where.startswith(own) or any(where.startswith(p) for p in installed):
            continue
        frames.append(f"{Path(f.filename).name} line {f.lineno}" + ("" if f.name == "<module>" else f", in {f.name}"))
    return f" ({frames[-1]})" if frames else ""


def _call(fn, positions: np.ndarray, normals: np.ndarray, what: str, part: str, level: int) -> Any:
    try:
        return fn(positions.copy(), normals.copy())
    except Exception as e:  # the program's own failure, with its file and line
        at = f" at far level {level}" if level else ""
        raise GreenwareError(
            "PROGRAM_FAILED",
            f"{part}: the function {_shown(fn)} for {what} failed{at}: {type(e).__name__}: {e}{_program_frames(e)}",
            f"change the function so it takes positions and normals, two (n, 3) arrays in the part's frame, and "
            f"returns {'one number for each vertex' if what.startswith('value') else 'a colour for each vertex'}",
        ) from None


def _numbers(got: Any, fn, what: str, part: str, n: int, cols: tuple[int, ...]) -> np.ndarray:
    """What a function gave, as float64, or its refusal: the wrong shape, or numbers out of range."""
    wanted = f"({n},)" if not cols else " or ".join(f"({n}, {c})" for c in cols)
    gives = "one number for each vertex" if not cols else "an RGB or RGBA colour for each vertex"

    def refused(said: str) -> GreenwareError:
        return GreenwareError("BAD_VALUES", f"{part}: the function {_shown(fn)} for {what} {said}",
                              f"return {gives}: an array of shape {wanted}, one row for each row of positions"
                              + ("" if not cols else ", each channel linear from 0 to 1"))

    try:
        raw = np.asarray(got)
        if raw.dtype.kind not in "biuf":
            raise TypeError
        arr = raw.astype(np.float64)
    except (TypeError, ValueError):
        raise refused(f"gave {type(got).__name__}, not numbers") from None
    shape = arr.shape
    if (not cols and shape != (n,)) or (cols and (len(shape) != 2 or shape[0] != n or shape[1] not in cols)):
        raise refused(f"gave an array of shape {shape} for {n} vertices; it must be {wanted}")
    bad = ~np.isfinite(arr)
    if bad.any():
        row = int(np.argwhere(bad)[0][0])
        raise refused(f"gave a number that is not finite (NaN or infinite), first at vertex {row}")
    if cols:
        low, high = float(arr.min()), float(arr.max())
        if low < 0.0 or high > 1.0:
            row = int(np.argwhere((arr < 0) | (arr > 1))[0][0])
            raise refused(f"gave a colour channel outside 0 to 1 ({low:.9g} to {high:.9g}), first at vertex {row}")
        if arr.shape[1] == 3:
            arr = np.column_stack([arr, np.ones(n)])
    elif np.abs(arr).max(initial=0.0) > FLOAT32_MAX:
        row = int(np.argwhere(np.abs(arr) > FLOAT32_MAX)[0][0])
        raise refused(f"gave {arr[row]:.4g} at vertex {row}, beyond what the bundle stores: a 32-bit float holds at "
                      "most about 3.4e38 either way")
    return arr


def _calibrated_parts(record, given) -> bool:
    """Whether a part with functions is one a cover target's calibration chooses or widens: a thinned or folded one,
    or one grown on such a part."""
    from greenware.levels.rules import rule
    from greenware.record.schema import FoldRecord

    if "cover_by_band" not in (record.targets or {}) or record.levels is None:
        return False
    moved: list[bool] = []
    for p in record.parts:
        r = rule(record, p.group)
        moved.append(r == "thin" or isinstance(r, FoldRecord) or (p.on is not None and moved[p.on]))
    return any(moved[pid] for pid in given)


def evaluate(asset, out: dict[str, Any], given: dict[int, dict[str, Any]]) -> None:
    """Call each part's functions at every level that draws it, and write their answers into `out`, the asset's parts
    record, and into its binary store. `given` holds each part's functions: {"values": {name: fn}, "colors": fn}."""
    from pydantic import ValidationError

    from greenware.draw.merge import part_mesh, world_transforms
    from greenware.levels.rules import block_leads, level_count, levels_of_bevels, present
    from greenware.record.binary import BinaryReader
    from greenware.record.schema import PartsRecord

    functions: list[Any] = []

    def index(fn) -> int:
        for i, f in enumerate(functions):
            if f is fn:
                return i
        functions.append(fn)
        return len(functions) - 1

    for pid, fns in sorted(given.items()):
        entry: dict[str, Any] = {"values": {name: index(fn) for name, fn in fns["values"].items()}}
        if fns.get("colors") is not None:
            entry["colors"] = index(fns["colors"])
        entry["levels"] = []
        out["parts"][pid]["per_vertex"] = entry
    out["functions"] = [describe(fn) for fn in functions]
    out["answers"] = []
    listed: dict[str, int] = {}  # each answer once: copies of one shape given the same name it by its place
    meta, blob = asset._binary.finish(asset.name)
    if meta is not None:
        out["binary"] = meta
    try:
        record = PartsRecord.model_validate({**out, "source": ""})
    except ValidationError:
        return  # the build refuses the record in its schema's own words (ops/build.py)
    reader = BinaryReader(blob) if blob else None
    if _calibrated_parts(record, given):  # a cover target settles those parts' far levels first (M1-13)
        from greenware.levels.calibrate import calibrate

        record, _ = calibrate(record, reader)  # the build calibrates again, alike to the byte, and draws these
    bevelled = levels_of_bevels(record)
    answers: dict[tuple[int, str, str], np.ndarray] = {}  # (function, positions, normals) -> its answer
    for level in range(level_count(record) - int(record.levels is not None and record.levels.card is not None)):
        worlds = world_transforms(record, level)
        shown, proxies = present(record, level), set(block_leads(record, level).values())
        for pid, fns in sorted(given.items()):
            if not shown[pid]:
                continue
            p = record.parts[pid]
            local, _ = part_mesh(record, p, level, worlds, binary=reader, proxies=proxies, bevelled=bevelled)
            positions = np.array(local.positions, dtype=np.float64)
            normals = np.array(local.normals, dtype=np.float64)
            points = points_digest(local.positions)
            facing = hashlib.sha256(np.ascontiguousarray(normals, dtype="<f8").tobytes()).hexdigest()
            name = f"part {p.id} ({p.group})"
            level_entry: dict[str, Any] = {"level": level, "points": points, "values": {}}
            jobs = [(f"value {v}", fn, ()) for v, fn in fns["values"].items()]
            if fns.get("colors") is not None:
                jobs.append(("its colours", fns["colors"], (3, 4)))
            for what, fn, cols in jobs:
                key = (index(fn), hashlib.sha256(positions.tobytes()).hexdigest() + facing, str(cols))
                if key not in answers:
                    got = _call(fn, positions, normals, what, name, level)
                    answers[key] = _numbers(got, fn, what, name, len(positions), cols)
                desc = asset._binary.add_array(answers[key], dtype="f4")
                if cols:
                    level_entry["colors"] = desc
                else:
                    level_entry["values"][what.removeprefix("value ")] = desc
            key = json.dumps(level_entry, sort_keys=True)
            if key not in listed:
                listed[key] = len(out["answers"])
                out["answers"].append(level_entry)
            out["parts"][pid]["per_vertex"]["levels"].append(listed[key])
    meta, _ = asset._binary.finish(asset.name)
    out["binary"] = meta


def attach(record, p, level: int, local, binary) -> None:
    """Put what a part's functions gave at `level` on its vertices, as drawn here, in the part's frame."""
    entry = next((e for e in record.answers_of(p) if e.level == level), None)
    name = f"part {p.id} ({p.group})"
    if entry is None or binary is None:
        raise GreenwareError("BAD_RECORD", f"{name} has no answers from its functions for level {level}",
                             "rebuild the bundle from its program")
    if points_digest(local.positions) != entry.points:
        raise GreenwareError("BAD_RECORD", f"{name}: its functions were given other vertices at level {level} than "
                             "this build draws", "build again from the program; if it repeats, report it as a bug in "
                                                 "Greenware")
    n = len(local.positions)
    try:
        for vname, desc in entry.values.items():
            local.values[vname] = binary.read_array(desc, expected_dtype="f4", expected_rows=n)
        if entry.colors is not None:
            local.colors = binary.read_array(entry.colors, expected_dtype="f4", expected_cols=4,
                                             expected_rows=n).astype(np.float32)
    except ValueError as e:
        raise GreenwareError("BAD_RECORD", f"{name}: the answers of its functions at level {level} cannot be read: "
                             f"{e}", "rebuild the bundle from its program") from None
