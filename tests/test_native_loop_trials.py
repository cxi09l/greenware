"""Check the trial kernels at their numerical and public operation boundaries."""
from pathlib import Path
from shutil import copy

import numpy as np

from greenware import _native
from helpers.three_ways import three_ways
from test_native_twins import _extension, _outcome


def test_nonstandard_indexing_and_malformed_bounds_use_the_reference(monkeypatch):
    monkeypatch.setenv(_native.SWITCH, "1")
    polygon = np.array([[0., 0.], [1., 0.], [1., 1.], [0., 1.]]).view(np.matrix)
    square = np.zeros(3)
    for name, args in (
        ("triangulate_cap", (polygon,)),
        ("flush_candidate_pairs", ([(0, square, square), (1, square[:1], square)], .001)),
        ("flush_candidate_pairs", ([(0, square, square), (1, square, square.view(np.matrix))], .001)),
    ):
        expected = _outcome(_native.REGISTRY[name].python, args)
        assert _outcome(lambda *values: _native.call(name, *values), args) == expected


def test_cap_keeps_the_python_ear_near_the_collinearity_limit():
    _extension()
    pair = _native.REGISTRY["triangulate_cap"]
    limit = 1e-15
    for height in (np.nextafter(limit, 0.), limit, np.nextafter(limit, np.inf)):
        outline = np.array([[0., 0.], [1., 0.], [2., height], [2., 1.], [0., 1.]])
        for shifted in range(len(outline)):
            poly = np.roll(outline, shifted, axis=0)
            assert _outcome(lambda *args: _native.call("triangulate_cap", *args), (poly,)) == (
                _outcome(pair.python, (poly,))
            )


def test_flush_scan_keeps_stable_pair_order_and_inclusive_bounds():
    _extension()
    tolerance = 0.0005
    edge = 1. + tolerance
    beyond = np.nextafter(edge, np.inf)
    boxes = [(index, np.array(lo, dtype=float), np.array(hi, dtype=float)) for index, lo, hi in (
        (10, [0, 0, 0], [1, 1, 1]),
        (12, [edge, edge, edge], [2, 2, 2]),
        (19, [edge, beyond, edge], [2, 2, 2]),
        (5, [beyond, edge, edge], [2, 2, 2]),
    )]
    expected = np.array([[0, 1], [1, 2], [1, 3], [2, 3]], dtype=np.intp)
    pair = _native.REGISTRY["flush_candidate_pairs"]
    np.testing.assert_array_equal(pair.python(boxes, tolerance), expected)
    np.testing.assert_array_equal(_native.call("flush_candidate_pairs", boxes, tolerance), expected)


def test_pavilion_and_flush_report_match_on_all_routes(workspace, monkeypatch):
    _extension()
    root = Path(__file__).resolve().parents[1]
    sources = (root / "tests/fixtures/kept_programs/pavilion.gw.py", root / "tests/programs/bush.gw.py")
    for source in sources:
        copied = Path(copy(source, workspace / "programs"))
        program = copied.relative_to(workspace)
        results = {}
        for mode in ("0", "1"):
            monkeypatch.setenv(_native.SWITCH, mode)
            result = three_ways("build", program=program.as_posix())
            bundle = Path(result["bundle"])
            files = {file.name: file.read_bytes() for file in bundle.iterdir()
                     if file.is_file() and file.suffix in {".glb", ".json", ".py"}}
            measure = three_ways("measure", bundle=str(bundle), detail="full")
            result_check = three_ways("check", bundle=str(bundle))
            assert result_check["ok"]
            results[mode] = result["fingerprint"], files, measure, result_check
        assert results["0"] == results["1"]
