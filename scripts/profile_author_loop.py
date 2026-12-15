"""Time the authoring loop without adding instrumentation to Greenware itself.

From a quiet checkout with its environment ready, pass this script through
scripts/one_at_a_time.py with the virtual-environment Python.
"""
from __future__ import annotations

import argparse
import cProfile
from collections import defaultdict
from contextlib import ExitStack
from datetime import datetime, timezone
from functools import wraps
import hashlib
from importlib import import_module
import json
import os
from pathlib import Path
import platform
import pstats
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

from greenware.ops.build import build
from greenware.ops.check import check
from greenware.ops.measure import measure
from greenware.ops.picture import picture
from greenware.ops.sheet import sheet

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = {
    name: ROOT / "tests" / "programs" / f"{name}.gw.py"
    for name in ("mallotus", "rifle", "character", "building", "bush", "tagged", "box",
                 "frame", "uv_shelter", "made", "potted", "bracket", "figure", "crate")
}
FIXTURES["ridge_lake"] = ROOT / "examples/ridge_lake/ridge_lake.scene.gw.py"
FIXTURES["worklight"] = ROOT / "examples/solid_edges/worklight.gw.py"
FIXTURES["station"] = ROOT / "examples/solid_edges/station.gw.py"
FIXTURES["ranger"] = ROOT / "tests/fixtures/ranger.gw.py"
DEFAULT_ASSETS = ("mallotus", "rifle", "character", "building", "station")

# These are the bindings used at the call sites, including locally imported functions.
STAGES = {
    "run.native": {"run_program": "program and subprocess"},
    "draw.merge": {
        "draw_level": lambda _, level: f"geometry level {level}",
        "draw_shape": lambda shape, *_: f"geometry kind {shape['kind']}",
        "_concat": "merge meshes",
    },
    "levels.rules": {
        "present": "far-level presence",
        "thin_survivors": "far-level thinning",
        "widened": "far-level widening",
    },
    "bundle.write": {
        "make_bundle": "assemble bundle",
        "write_glb": "encode GLB",
        "write_bundle": "publish bundle",
    },
    "measure.report": {
        "report": "measure report",
        "views": "silhouettes and cover",
        "read_surfaces": "read surfaces",
        "self_crossings": "self-crossings",
        "part_gap": "part gap",
        "flush_faces": "flush faces",
        "targets": "targets",
        "group_bounds": "group bounds",
        "attachment_frames": "attachment frames",
    },
    "measure.projection": {"_union": "polygon union"},
    "view.sheets": {"draw": "draw sheet"},
    "view.pictures": {"draw_views": "draw camera views"},
    "ops.scene": {"run_scene": "execute distinct assets", "_draw": "draw and measure assets",
                  "scene_files": "assemble scene", "_write": "publish scene"},
    "ops.scene_ops": {"_open": "read placed bundles", "_boxes": "placement bounds",
                      "_asset_files": "verify placed asset"},
}


def load():
    getloadavg = getattr(os, "getloadavg", None)
    if getloadavg is None:
        return None
    try:
        return list(getloadavg())
    except OSError:
        return None


def windows_cpu_ticks():
    if os.name != "nt":
        return None
    from ctypes import byref, windll
    from ctypes.wintypes import FILETIME

    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
    if not windll.kernel32.GetSystemTimes(byref(idle), byref(kernel), byref(user)):
        return None

    def ticks(value):
        return (value.dwHighDateTime << 32) | value.dwLowDateTime

    # Windows includes idle time in the kernel counter.
    return ticks(idle), ticks(kernel) + ticks(user)


def cpu_busy_percent(before, after):
    if before is None or after is None:
        return None
    idle = after[0] - before[0]
    total = after[1] - before[1]
    if total <= 0 or not 0 <= idle <= total:
        return None
    return 100 * (total - idle) / total


def load_fields(before, cpu_start):
    fields = {"load_before": before, "load_after": load()}
    if os.name == "nt":
        fields["windows_cpu_busy_percent"] = cpu_busy_percent(cpu_start, windows_cpu_ticks())
    return fields


def cpu_name():
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "model name":
                return value.strip()
    return os.environ.get("PROCESSOR_IDENTIFIER") or platform.processor()


def command(*args):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def timed_function(function, label, spans):
    @wraps(function)
    def wrapped(*args, **kwargs):
        name = label(*args) if callable(label) else label
        start = perf_counter()
        try:
            return function(*args, **kwargs)
        finally:
            spans[name].append(perf_counter() - start)

    return wrapped


def profile_call(operation, profile, spans):
    with ExitStack() as stack:
        for module_name, functions in STAGES.items():
            module = import_module(f"greenware.{module_name}")
            for name, label in functions.items():
                wrapped = timed_function(getattr(module, name), label, spans)
                stack.enter_context(patch.object(module, name, wrapped))
        return profile.runcall(operation)


def function_rows(profile):
    root = str(ROOT).replace("\\", "/") + "/"
    rows = []
    for (file, line, name), (_, calls, own, total, _) in pstats.Stats(profile).stats.items():
        file = file.replace("\\", "/").removeprefix(root)
        if file.startswith("src/greenware/"):
            rows.append({"function": f"{file}:{line} {name}", "calls": calls, "self_s": own, "total_s": total})
    return sorted(rows, key=lambda row: row["total_s"], reverse=True)[:40]


def route_times(program, out, bundle):
    """One complete request on each route. The MCP sample includes in-memory session setup."""
    sys.path.insert(0, str(ROOT / "tests"))
    try:
        from helpers import three_ways as routes
    finally:
        sys.path.pop(0)
    timings = {}
    for op, args in [("build", dict(program=str(program), out=str(out))),
                     ("measure", dict(bundle=str(bundle))),
                     ("picture", dict(bundle=str(bundle), name="profile_routes",
                                      kind="orbit" if program.name.endswith(".scene.gw.py") else "sides")),
                     ("check", dict(bundle=str(bundle)))]:
        measurements = {}
        for fn in (routes.sdk, routes.cli, routes.mcp):
            start = perf_counter()
            result = routes._strip(fn(op, **args))
            measurements[fn.__name__] = perf_counter() - start
            if "error" in result or result.get("ok") is False:
                raise RuntimeError(f"{fn.__name__} {op} failed: {result.get('error')}")
            if fn is routes.sdk:
                expected = result
            elif result != expected:
                raise RuntimeError(f"{fn.__name__} {op} differed from the SDK for {program.name}")
        timings[op] = measurements
    return timings


def run_asset(program, out, repeats, *, routes=False):
    scene = program.name.endswith(".scene.gw.py")
    bundle = out / program.name.removesuffix(".scene.gw.py" if scene else ".gw.py")
    operations = {
        "build": lambda: build(str(program), out=str(out)),
        "measure_summary": lambda: measure(str(bundle)),
        "measure_full": lambda: measure(str(bundle), detail="full"),
        "sheet": lambda: sheet(str(bundle)),
        "picture": lambda: picture(str(bundle), kind="sides", name="profile_picture"),
        "check": lambda: check(str(bundle)),
    }
    if scene:
        del operations["sheet"]
        operations["picture"] = lambda: picture(str(bundle), name="profile_picture")
    fingerprint = None
    samples = defaultdict(list)
    devices = defaultdict(list)
    for _ in range(repeats):
        for name, operation in operations.items():
            before = load()
            cpu_start = windows_cpu_ticks()
            start = perf_counter()
            result = operation()
            samples[name].append({"wall_s": perf_counter() - start, **load_fields(before, cpu_start)})
            if name in ("sheet", "picture") or name == "build" and not scene:
                devices[name].append(result.device)
            if name == "check" and not result.ok:
                raise RuntimeError(f"check failed for {program.name}")
            if name == "build":
                if fingerprint is not None and result.fingerprint != fingerprint:
                    raise RuntimeError(f"profile build changed the fingerprint for {program.name}")
                fingerprint = result.fingerprint
                if scene:
                    if result.assets_not_shown:
                        raise RuntimeError("the scene summary omitted some variants")
                    parts = sum(item.parts for item in result.assets)
                    triangles = [result.totals.triangles]
                    placed = {"placements": result.placements, "variants": len(result.assets),
                              "stored_triangles": result.totals.triangles_stored,
                              "draw_calls": result.totals.draw_calls}
                else:
                    parts = result.parts
                    triangles = [level.triangles for level in result.levels]

    breakdown = {}
    for name, operation in operations.items():
        profile = cProfile.Profile()
        spans = defaultdict(list)
        before = load()
        cpu_start = windows_cpu_ticks()
        result = profile_call(operation, profile, spans)
        profile_load = load_fields(before, cpu_start)
        if name == "build" and result.fingerprint != fingerprint:
            raise RuntimeError(f"profiling changed the fingerprint for {program.name}")
        if name == "check" and not result.ok:
            raise RuntimeError(f"profiled check failed for {program.name}")
        breakdown[name] = {
            "profile_total_s": pstats.Stats(profile).total_tt,
            **profile_load,
            "spans": {key: {"calls": len(values), "total_s": sum(values)} for key, values in spans.items()},
            "functions": function_rows(profile),
        }
    return {
        "program_sha256": hashlib.sha256(program.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "fingerprint": fingerprint,
        "parts": parts,
        "triangles": triangles,
        **({"scene": placed} if scene else {}),
        **({"routes_s": route_times(program, out, bundle)} if routes else {}),
        "devices": dict(devices),
        "samples": dict(samples),
        "breakdown": breakdown,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", nargs="+", choices=FIXTURES, default=DEFAULT_ASSETS)
    parser.add_argument("--out", type=Path, default=ROOT / "out/author-profile")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--routes", action="store_true", help="also compare wall time and results across SDK, CLI and MCP")
    parser.add_argument("--commit", help="source commit of a Git archive")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    commit = args.commit or command("git", "rev-parse", "HEAD")
    if commit is None:
        parser.error("record the archive's source hash with --commit")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    receipt = {
        "schema": 1,
        "commit": commit,
        "scene_jobs": os.getenv("GREENWARE_SCENE_JOBS", "1"),
        "span_units": "cumulative seconds, including overlapping workers. Use samples.wall_s for elapsed time.",
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "machine": {
            "hostname": platform.node(),
            "platform": platform.platform(),
            "cpu": cpu_name(),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
            "load_before": load(),
        },
        "repeats": args.repeat,
        "assets": {},
    }
    for name in args.assets:
        print(f"Timing {name}", flush=True)
        receipt["assets"][name] = run_asset(FIXTURES[name], out / "bundles", args.repeat, routes=args.routes)
        (out / "timings.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(out / "timings.json")


if __name__ == "__main__":
    main()
