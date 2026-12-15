"""Compare each 10 cm strip band with the 5 mm search grid. No pictures or game timing."""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import tempfile
import time
from unittest.mock import patch

import numpy as np

from greenware import _native
from greenware.measure import projection, raster
from greenware.measure.surface import read_surfaces
from greenware.ops.build import build_bundle
from greenware.bundle.read import Bundle, decode_level

ROOT = Path(__file__).resolve().parents[1]
PLANTS = ("plant", "potted", "bush", "stalked", "tagged", "mallotus", "ridge_fir", "calibrated")


def geometry(name):
    folder = "fixtures" if name == "ridge_fir" else "programs"
    source = ROOT / "tests" / folder / f"{name}.gw.py"
    if name == "calibrated":
        source = ROOT / "tests/programs/calibrated/mallotus.gw.py"
    shutil.copyfile(source, source.name)
    record, _, data = build_bundle(source.name)
    side = data["sidecar"]
    decoded = [decode_level(data["files"][lv["file"]]) for lv in side["levels"]]
    made = Bundle(Path("."), side, decoded, data["generation"])
    return [np.concatenate([s.faces for s in read_surfaces(made, k, record.parts)[0].values()])
            for k in range(len(decoded))]


def calibration(repeats):
    """Measure the search in a real build. Check that proposals, the final record
    and all four GLBs agree before comparing the times of the two paths."""
    from greenware.levels import calibrate

    if "grid_counts" not in _native.capabilities()["functions"]:
        raise RuntimeError("Install the native wheel with grid_counts to compare the two paths.")
    source = ROOT / "tests/programs/calibrated/mallotus.gw.py"
    shutil.copyfile(source, source.name)
    baseline = None
    times = {"python": [], "native": []}
    for i in range(repeats):
        for name in (("python", "native") if i % 2 == 0 else ("native", "python")):
            spans = {}

            def traced(fn, key):
                spans[key] = 0.

                def call(*args, **kw):
                    start = time.perf_counter()
                    result = fn(*args, **kw)
                    spans[key] += time.perf_counter() - start
                    return result

                return call

            with (patch.dict(os.environ, GREENWARE_NATIVE=str(int(name == "native"))),
                  patch.object(raster, "_row_counts", traced(raster._row_counts, "scan_s")),
                  patch.object(raster, "strip", traced(raster.strip, "search_grid_s")),
                  patch.object(projection, "views", traced(projection.views, "exact_s")),
                  patch.object(calibrate, "calibrate", traced(calibrate.calibrate, "calibrate_s"))):
                start = time.perf_counter()
                record, _, data = build_bundle(source.name)
                spans["build_s"] = time.perf_counter() - start
            hashes = {key: sha256(value).hexdigest() for key, value in data["files"].items()
                      if key.endswith(".glb")}
            hashes["record"] = sha256(record.model_dump_json().encode()).hexdigest()
            if len(hashes) != 5 or not record.levels.calibrated or not min(spans.values()) > 0:
                raise RuntimeError(f"Expected a timed four-level calibrated build. Got {hashes} and {spans}.")
            if baseline is None:
                baseline = hashes
            if hashes != baseline:
                raise RuntimeError(f"Calibrated record or geometry changed for {name} on build {i}.")
            times[name].append(spans)
            print(name, i, {k: round(v, 4) for k, v in spans.items()}, flush=True)
    return dict(hashes=baseline, seconds=times)


def timed(fn, repeat):
    samples = []
    for _ in range(repeat):
        start = time.perf_counter()
        result = fn()
        samples.append(time.perf_counter() - start)
    return result, statistics.median(samples)


def measure(name, faces, out, repeat):
    exact, polygon = timed(lambda: projection.views(faces, strip_only=True), repeat)
    grid, scan = timed(lambda: raster.views(faces, .005, silhouette=False), repeat)
    rows = []
    for k, ((_, a), (_, b)) in enumerate(zip(exact, grid, strict=True)):
        for band, (ref, approx) in enumerate(zip(a["fractions"], b["fractions"], strict=True)):
            rows.append((k, band, ref, approx, round((approx - ref) * 100, 10)))
    with (out / f"{name}.csv").open("w", encoding="utf-8", newline="") as f:
        table = csv.writer(f)
        table.writerow(("level", "band_from_bottom", "polygon_fraction", "grid_fraction", "difference_points"))
        table.writerows(rows)
    np.savez_compressed(out / f"{name}.npz", **{f"level_{i}": f for i, f in enumerate(faces)})
    worst = max(rows, key=lambda row: abs(row[-1]))
    print(name, len(rows), f"{polygon:.4f}s {scan:.4f}s", "worst", worst, flush=True)
    return dict(levels=len(faces), bands=len(rows), triangles=list(map(len, faces)),
                polygon_s=polygon, grid_s=scan, worst=worst)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--plants", nargs="+", choices=PLANTS, default=PLANTS)
    cli.add_argument("--repeat", type=int, default=3)
    cli.add_argument("--calibration", action="store_true",
                     help="Time a complete target-driven Mallotus build with and without the extension instead.")
    args = cli.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.repeat < 1:
        cli.error("repeat must be positive")
    report = dict(host=platform.platform(), python=platform.python_version(), native=_native.capabilities(),
                  repeats=args.repeat, plants={})
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as temp:
        os.chdir(temp)
        try:
            if args.calibration:
                report["calibration"] = calibration(args.repeat)
            for name in (() if args.calibration else args.plants):
                faces = geometry(name)
                report["plants"][name] = measure(name, faces, out, args.repeat)
        finally:
            os.chdir(previous)
    (out / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
