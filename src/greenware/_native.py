"""One dispatch point for compiled functions and their Python twins."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from importlib import import_module
import os
import sys
from typing import Any, Callable, NamedTuple

import numpy as np

from greenware import _native_loops as loops

MODULE = "greenware._native_core"
SWITCH = "GREENWARE_NATIVE"


class Case(NamedTuple):
    arguments: Callable[[], tuple]
    refusal: type[Exception] | None = None


@dataclass(frozen=True)
class Pair:
    python: Callable
    compiled: Callable
    supports: Callable
    cases: tuple[Case, ...]


def _reverse_winding(indices: np.ndarray) -> np.ndarray:
    return indices[:, [0, 2, 1]].copy()


def _can_reverse_winding(indices: np.ndarray) -> bool:
    # Keep the original NumPy behavior for strided input and unusual shapes,
    # including the exact errors it has always emitted.
    return (indices.ndim == 2 and indices.shape[1] == 3 and indices.dtype == np.uint32
            and indices.flags.c_contiguous and indices.flags.aligned)


def _native_reverse_winding(function, indices: np.ndarray) -> np.ndarray:
    out = np.empty(indices.shape, dtype=np.uint32)
    function(indices, out)
    return out


def _boxes(bounds):
    return [(index, np.array(lo, dtype=np.float64), np.array(hi, dtype=np.float64))
            for index, (lo, hi) in enumerate(bounds)]


def _touching_boxes():
    tolerance = 0.0005
    xs = (1.0 + tolerance, np.nextafter(1.0 + tolerance, np.inf))
    return _boxes([([0, 0, 0], [1, 1, 1]),
                   ([xs[0], 0, 0], [2, 1, 1]),
                   ([xs[0], 1.0 + tolerance, 0], [2, 2, 1]),
                   ([xs[1], 0, 0], [2, 1, 1]),
                   ([xs[1], 0, xs[1]], [2, 1, 2])]), tolerance


def _round_cap():
    angles = np.arange(256) * (np.pi / 128)
    return (np.column_stack((np.cos(angles), np.sin(angles))),)


REGISTRY = {
    "grid_counts": Pair(loops.grid_counts, loops.native_grid_counts, loops.can_grid_counts, (
        Case(lambda: (np.empty((0, 3, 2)), 0., 10, .1, 0., 8, .1)),
        Case(lambda: (np.array([[[.5, .5], [4.5, .5], [4.5, 4.5]]]), 0., 6, 1., 0., 7, 1.)),
        Case(lambda: (np.random.default_rng(8).normal(size=(500, 3, 2)), -.6, 240, .005, -.1, 120, .005)),
    )),
    "reverse_winding": Pair(_reverse_winding, _native_reverse_winding, _can_reverse_winding, (
        Case(lambda: (np.empty((0, 3), dtype=np.uint32),)),
        Case(lambda: (np.array([[0, 1, 2], [4294967295, 20, 7]], dtype=np.uint32),)),
        Case(lambda: (np.arange(6144, dtype=np.uint32).reshape(-1, 3),)),
        Case(lambda: (np.arange(24, dtype=np.uint32).reshape(4, 6)[:, ::2],)),
        Case(lambda: (np.asfortranarray(np.arange(6, dtype=np.uint32).reshape(2, 3)),)),
        Case(lambda: (np.arange(6, dtype=">u4").reshape(2, 3),)),
        Case(lambda: (np.arange(12, dtype=np.uint32).reshape(3, 4),)),
        Case(lambda: (np.zeros((1, 2), dtype=np.uint32),), IndexError),
        Case(lambda: (np.zeros(3, dtype=np.uint32),), IndexError),
    )),
    "triangulate_cap": Pair(loops.triangulate_cap, loops.native_triangulate_cap,
                            loops.can_triangulate_cap, (
        Case(lambda: (np.empty((0, 2)),)),
        Case(lambda: (np.array([[0, 0], [1, 0], [0, 1]], dtype=np.float64),)),
        Case(lambda: (np.array([[0, 0], [2, 0], [1, 0.75], [2, 2], [0, 2]], dtype=np.float64),)),
        Case(lambda: (np.array([[0, 0], [0, 1], [1, 1], [1, 0]], dtype=np.float64),), ValueError),
        Case(lambda: (np.array([[0, 0], [1, 1], [0, 1], [1, 0]], dtype=np.float64),)),
        Case(lambda: (np.array([[np.nan, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float64),)),
        Case(lambda: (np.asfortranarray([[0., 0.], [1., 0.], [1., 1.], [0., 1.]]),)),
        Case(_round_cap),
    )),
    "flush_candidate_pairs": Pair(loops.flush_candidate_pairs, loops.native_flush_candidate_pairs,
                                  loops.can_flush_candidate_pairs, (
        Case(lambda: ([], 0.0005)),
        Case(lambda: (_boxes([([0, 0, 0], [1, 1, 1]), ([2, 0, 0], [3, 1, 1])]), 0.0005)),
        Case(_touching_boxes),
    )),
    "meshopt_run": Pair(loops.meshopt_run, loops.native_meshopt_run,
                        lambda node, request, env: isinstance(request, bytes), (Case(loops.meshopt_case),)),
    "meshopt_order": Pair(loops.meshopt_order, loops.native_meshopt_order, loops.can_meshopt_order, (
        Case(lambda: (np.empty((0, 3), np.uint32),) * 2),
        Case(lambda: (np.array([[4, 5, 9], [2, 4, 9]], np.uint32),
                      np.array([[2, 4, 9], [4, 5, 9]], np.uint32))),
        Case(lambda: (np.array([[4294967295, 0, 90]], np.uint32),) * 2),
        Case(lambda: (np.array([[1, 2, 3]], np.uint32), np.array([[3, 2, 1]], np.uint32)), ValueError),
        Case(lambda: (np.arange(2048 * 3, dtype=np.uint32).reshape(-1, 3) % 63,) * 2),
    )),
}


@lru_cache(maxsize=1)
def _load_extension():
    if sys.platform not in {"win32", "linux", "darwin"}:
        return None
    try:
        return import_module(MODULE)
    except ModuleNotFoundError as error:
        if error.name != MODULE:
            raise
        return None


def call(name: str, *args: Any):
    pair = REGISTRY[name]
    if os.environ.get(SWITCH) == "0" or not pair.supports(*args):
        return pair.python(*args)
    try:
        module = _load_extension()
        if module is not None and hasattr(module, name):
            result = pair.compiled(getattr(module, name), *args)
            if result is not None:
                return result
    except (KeyboardInterrupt, SystemExit, GeneratorExit):
        raise
    except BaseException as error:
        # PyO3's PanicException also derives directly from BaseException.
        raise RuntimeError(f"native function {name} failed: {error}") from error
    return pair.python(*args)


def capabilities() -> dict:
    try:
        module = _load_extension()
    except (KeyboardInterrupt, SystemExit, GeneratorExit):
        raise
    except BaseException as error:
        # A damaged install can still be diagnosed while the caller uses the twins.
        return {"available": False, "active": False, "functions": [], "load_error": type(error).__name__}
    functions = sorted(name for name in REGISTRY if callable(getattr(module, name, None)))
    return {
        "available": module is not None,
        "active": bool(functions) and os.environ.get(SWITCH) != "0",
        "functions": functions,
    }
