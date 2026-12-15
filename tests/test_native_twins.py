"""Exercise the extension dispatch, all registered twins, and their public callers."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from shutil import copy
from types import SimpleNamespace

import numpy as np
import pytest

from greenware import _native, discover, geom
from greenware.ops.build import build_bundle
from helpers.three_ways import three_ways


def _extension():
    extension = _native._load_extension()
    if extension is None:
        if os.environ.get("GREENWARE_REQUIRE_NATIVE") == "1":
            pytest.fail("the Greenware native module is required for this run")
        pytest.skip("the optional Greenware native module is unavailable")
    return extension


def _outcome(fn, args):
    try:
        result = fn(*args)
    except Exception as error:
        return type(error), str(error)
    return result.dtype.str, result.shape, result.flags.writeable, result.tobytes()


def test_registered_pairs_cover_the_native_exports():
    extension = _extension()
    exports = {name for name in dir(extension)
               if not name.startswith("_") and callable(getattr(extension, name))}
    assert exports == set(_native.REGISTRY)
    assert all(pair.cases for pair in _native.REGISTRY.values())


@pytest.mark.parametrize("workers", [1, 4])
def test_registered_cases_have_identical_bytes_and_refusals(workers, monkeypatch):
    _extension()
    monkeypatch.delenv(_native.SWITCH, raising=False)
    for name, pair in _native.REGISTRY.items():
        args = [case.arguments() for case in pair.cases]
        assert any(case.refusal is None and pair.supports(*values)
                   for case, values in zip(pair.cases, args, strict=True)), name
        expected = [_outcome(pair.python, values) for values in args]
        for case, outcome in zip(pair.cases, expected, strict=True):
            if case.refusal:
                assert outcome[0] is case.refusal and outcome[1]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for mode in ("1", "0"):
                monkeypatch.setenv(_native.SWITCH, mode)
                outcomes = pool.map(lambda values: _outcome(lambda *x: _native.call(name, *x), values),
                                    args * 3)
                assert list(outcomes) == expected * 3


def test_the_public_mesh_path_uses_the_module_and_returns_a_writable_copy(monkeypatch):
    extension = _extension()
    reverse = extension.reverse_winding
    calls = []

    def found(source, out):
        calls.append(source)
        reverse(source, out)

    monkeypatch.setattr(extension, "reverse_winding", found)
    monkeypatch.delenv(_native.SWITCH, raising=False)
    positions = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
    indices = np.array([[0, 1, 2]], dtype=np.uint32)
    _, flipped = geom.mirror_mesh(positions, indices)
    np.testing.assert_array_equal(flipped, [[0, 2, 1]])
    assert len(calls) == 1 and calls[0] is indices
    assert flipped.flags.writeable and not np.shares_memory(indices, flipped)

    monkeypatch.setenv(_native.SWITCH, "0")
    _, fallback = geom.mirror_mesh(positions, indices)
    assert len(calls) == 1
    np.testing.assert_array_equal(fallback, flipped)


def test_missing_module_runs_the_python_twin(monkeypatch):
    def missing(name):
        raise ModuleNotFoundError("optional native extension", name=name)

    monkeypatch.delenv(_native.SWITCH, raising=False)
    # Replace the loader's cache for this probe without affecting later tests.
    loader = _native._load_extension.__wrapped__
    monkeypatch.setattr(_native, "_load_extension", loader)
    monkeypatch.setattr(_native, "import_module", missing)
    monkeypatch.setattr(_native, "sys", SimpleNamespace(platform="linux"))
    assert _native.capabilities() == {"available": False, "active": False, "functions": []}
    indices = np.array([[1, 2, 3]], dtype=np.uint32)
    np.testing.assert_array_equal(_native.call("reverse_winding", indices), [[1, 3, 2]])


def test_unexpected_native_failure_names_the_function(monkeypatch):
    class NativePanic(BaseException):
        pass

    def broken(*args):
        raise NativePanic("example compiled failure")

    monkeypatch.delenv(_native.SWITCH, raising=False)
    monkeypatch.setattr(_native, "_load_extension", lambda: SimpleNamespace(reverse_winding=broken))
    with pytest.raises(RuntimeError, match="native function reverse_winding failed: example compiled failure") as result:
        _native.call("reverse_winding", np.zeros((1, 3), dtype=np.uint32))
    assert isinstance(result.value.__cause__, NativePanic)


def test_discovery_can_diagnose_a_broken_module_while_its_twin_is_enabled(monkeypatch):
    def broken_loader():
        raise ImportError("an unusable shared library")

    monkeypatch.setenv(_native.SWITCH, "0")
    monkeypatch.setattr(_native, "_load_extension", broken_loader)
    report = discover(capabilities=True)
    assert report.capabilities["native"] == {
        "available": False, "active": False, "functions": [], "load_error": "ImportError",
    }
    assert "compiled module could not load" in report.text()
    assert "unusable shared library" not in report.model_dump_json()
    data = np.array([[1, 2, 3]], dtype=np.uint32)
    np.testing.assert_array_equal(_native.call("reverse_winding", data), [[1, 3, 2]])
    monkeypatch.setenv(_native.SWITCH, "1")
    with pytest.raises(RuntimeError, match="native function reverse_winding failed: an unusable shared library"):
        _native.call("reverse_winding", data)


@pytest.mark.parametrize("switch", ["1", "0"])
def test_discover_capabilities_matches_the_active_switch_on_every_route(workspace, switch, monkeypatch):
    monkeypatch.setenv(_native.SWITCH, switch)
    results = three_ways("discover", capabilities=True)["capabilities"]
    actual = results["native"]
    assert actual["available"] == (_native._load_extension() is not None)
    assert actual["active"] == (actual["available"] and switch != "0")
    assert actual["functions"] == (sorted(_native.REGISTRY) if actual["available"] else [])
    assert len(discover(capabilities=True).model_dump_json()) <= 8192


def test_public_author_bundle_and_legacy_fingerprint_are_unchanged(workspace, monkeypatch):
    _extension()
    fixture = Path(__file__).resolve().parents[1] / "tests/fixtures/kept_programs/rail_and_flange.gw.py"
    copied = Path(copy(fixture, workspace / "programs"))
    program = copied.relative_to(workspace)
    for name in (program.as_posix(), "programs/bracket.gw.py"):
        monkeypatch.setenv(_native.SWITCH, "1")
        compiled = build_bundle(name)[2]
        monkeypatch.setenv(_native.SWITCH, "0")
        fallback = build_bundle(name)[2]
        assert compiled["files"] == fallback["files"]
        if name.endswith("bracket.gw.py"):
            assert fallback["sidecar"]["fingerprint"] == "9494212156fad0f2025d8cc2f7dcf35650c08d031871bb2f616bf902a9e231a8"
