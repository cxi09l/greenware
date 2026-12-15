"""Digests of unwrapped UVs, to compare machines: run it here and on the Linux test machine, and compare the lines.

    .venv/Scripts/python scripts/uv_digest.py            (Windows)
    .venv/bin/python scripts/uv_digest.py                (Linux)

It runs tests/programs/uv_shelter.gw.py's build(p) in this process and draws its levels as a build does, on the
processor only (nothing is written and no picture is made), and digests the UVs a bundle would store, at every
level. Then the same walls and rail with a far level, made here, whose rail is drawn with fewer sides there and
takes level 0's image. Then, as a larger input, it packs every part of tests/programs/building.gw.py into one image. For each it prints two digests: `stored`, the UVs as the bundle holds
them (rounded, each chart placed whole), and `raw`, xatlas's own packed UVs before that. It runs each in this
process twice, then again in `--runs` fresh processes, one of them held to one processor, and says whether all
agree. Needs the unwrap extra (xatlas).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def drawn(name: str) -> list:
    """A test program's levels, drawn as a build draws them, from its build(p) run here."""
    import importlib.util
    from types import SimpleNamespace

    from greenware.draw.merge import draw_level
    from greenware.levels.rules import level_count
    from greenware.record.schema import PartsRecord

    spec = importlib.util.spec_from_file_location(name, ROOT / "tests" / "programs" / f"{name}.gw.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    asset = module.build(SimpleNamespace(**getattr(module, "PARAMS", {})))
    record = PartsRecord.model_validate(asset.to_record(source=name, params={}))
    return [draw_level(record, k) for k in range(level_count(record))]


def far_levels() -> list:
    """The walls and the rail with a second level: a bench is dropped there, the rest drawn more coarsely."""
    from greenware import Asset, box, cut, drop, tube
    from greenware.draw.merge import draw_level
    from greenware.record.schema import PartsRecord

    a = Asset("uv_far")
    front = box(6, .025, 2.70, at=(0, -1.9875, 1.51))
    a.part(cut(front, box(1.20, .5, 2.42, at=(-1.0, -2, 1.06)), box(1.80, .5, 1.05, at=(1.40, -2, 1.575))),
           group="front_wall", material="plaster")
    a.part(box(.025, 3.64, 2.70, at=(2.9875, 0, 1.51)), group="east_wall", material="plaster")
    a.part(tube(1.2, 0.05, bend=40), group="rail", material="plaster", at=(-2.2, -2.3, .16))
    a.part(box(1, .4, .45, at=(0, 1, .22)), group="bench", material="wood")
    a.unwrap(["front_wall", "east_wall", "rail"], texels_per_metre=96, size=1024)
    a.levels(count=2, bench=drop(from_level=1))
    record = PartsRecord.model_validate(a.to_record(source="uv_far", params={}))
    return [draw_level(record, k) for k in range(2)]


def once() -> dict:
    from importlib import metadata

    import numpy as np

    from greenware.draw.unwrap import pack

    out: dict = {"python": platform.python_version(), "numpy": np.__version__,
                 "xatlas": metadata.version("xatlas"), "platform": f"{platform.system()} {platform.machine()}"}
    levels = drawn("uv_shelter")
    h = hashlib.sha256()
    for lv in levels:
        for p in lv.primitives:
            h.update(np.ascontiguousarray(p.mesh.uv0, "<f4").tobytes())
    out["uv_shelter"] = {"stored": h.hexdigest()[:16], "images": levels[0].images}
    h = hashlib.sha256()
    for lv in far_levels():
        for p in lv.primitives:
            h.update(np.ascontiguousarray(p.mesh.uv0, "<f4").tobytes())
    out["uv_far"] = {"stored": h.hexdigest()[:16]}
    # A larger input: every part of the building at full detail, packed together at 64 texels a metre.
    levels = drawn("building")
    meshes = [p.mesh for p in levels[0].primitives]
    packed = pack(meshes, 64.0, None, 4096)
    h = hashlib.sha256()
    for m in packed.meshes:
        h.update(np.ascontiguousarray(m.uv0, "<f4").tobytes())
    out["building_packed"] = {"stored": h.hexdigest()[:16], "raw": packed.raw[:16], "size": packed.size,
                              "charts": packed.charts, "triangles": int(sum(len(m.indices) for m in meshes))}
    return out


def fresh(pinned: bool) -> dict:
    command = [sys.executable, str(Path(__file__).resolve()), "--once"]
    if pinned and sys.platform == "win32":
        command = ["cmd", "/c", "start", "/affinity", "1", "/b", "/wait", *command]
    elif pinned and shutil.which("taskset"):
        command = ["taskset", "-c", "0", *command]
    elif pinned:
        return {"pinned": "not available on this machine"}
    done = subprocess.run(command, capture_output=True, text=True, cwd=ROOT, check=True)
    return json.loads(done.stdout.strip().splitlines()[-1])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=3, help="fresh processes to compare (default 3)")
    parser.add_argument("--once", action="store_true", help="one run, as JSON (used by the fresh processes)")
    args = parser.parse_args()
    if args.once:
        print(json.dumps(once(), sort_keys=True))
        return
    first, second = once(), once()
    others = [fresh(pinned=i == 0) for i in range(args.runs)]
    runs = [first, second, *[o for o in others if "pinned" not in o]]
    same = all(r == first for r in runs)
    print(json.dumps(first, indent=1, sort_keys=True))
    print(f"{len(runs)} runs ({args.runs} in fresh processes, the first held to one processor): "
          f"{'all the same' if same else 'THEY DIFFER'}")
    if not same:
        for r in runs:
            print(json.dumps(r, sort_keys=True))
        sys.exit(1)


if __name__ == "__main__":
    main()
