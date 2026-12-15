"""Compare warm and cold editors on the same bundles (src/greenware/matrix/warm.py): each receipt without its timing,
each picture, and the wall time of each matrix call. Run it from the checkout root, alone in the drawing queue:

    & $py scripts/one_at_a_time.py $py scripts/warm_equivalence.py --engines unreal --out out/warm-equivalence

The first bundle runs cold twice, for the noise floor of a cold editor against itself. Then the whole sequence runs
cold, then warm in one session per engine, so each bundle after the first meets an editor that has served others,
including a same-named asset with changed geometry. It writes report.json and each run's matrix folder under --out.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from uuid import UUID
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOLATILE = {"timing_s", "files_sha256", "sheet_sha256"}  # as tests/engines/common.py and tests/helpers/three_ways.py
# (name, program, params): A, far levels, an assembly, A again, A with changed geometry, A once more.
SEQUENCE = [
    ("box", "box.gw.py", None),
    ("building", "building.gw.py", None),
    ("cabinet", "cabinet.gw.py", None),
    ("plant", "plant.gw.py", None),
    ("box", "box.gw.py", None),
    ("box-wide", "box.gw.py", {"width": 0.6}),
    ("crate", "crate.gw.py", None),
    ("box", "box.gw.py", None),
]
RIGGED = [("character", "character.gw.py", None), ("box", "box.gw.py", None)]


def _steady(obj):
    if isinstance(obj, dict):
        return {k: _steady(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_steady(v) for v in obj]
    return obj


def _differences(a, b, at="") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{at}.{k}: only in {'cold' if k in a else 'warm'}")
            else:
                out += _differences(a[k], b[k], f"{at}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in _differences(x, y, f"{at}[{i}]")]
    return [] if a == b else [f"{at}: cold {json.dumps(a)[:160]} warm {json.dumps(b)[:160]}"]


def _receipt(engine, job):
    """Keep raw receipts. Compare browser-local identities by their references within each import."""
    value = _steady(job["receipt"])
    if engine != "three" or not value:
        return value
    ids = {}

    def identify(record, field):
        if not isinstance(record, dict) or field not in record:
            return
        token = record[field]
        if token is None:
            return
        if not isinstance(token, str) or str(UUID(token)) != token or UUID(token).version != 4:
            raise ValueError(f"Expected a browser-generated UUID in {field}")
        record[field] = ids.setdefault(token, len(ids))

    for _, bindings in sorted(value.get("bound", {}).items()):
        for binding in bindings:
            identify(binding, "id")
    identify(value.get("skin"), "skeleton")
    return value


def _same_images(engine, a, b):
    if not a["pictures"] or a["pictures"].keys() != b["pictures"].keys():
        return False
    for name, digest in a["pictures"].items():
        if digest != b["pictures"][name]:
            if engine != "blender" or _pixel_gap(Path(a["folder"]) / name, Path(b["folder"]) / name) != 0:
                return False
    return True


def _pictures(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.glob("*.png"))}


def _pixel_gap(a: Path, b: Path) -> int | None:
    from PIL import Image, ImageChops

    with Image.open(a) as x, Image.open(b) as y:
        if x.size != y.size or x.mode != y.mode:
            return None
        box = ImageChops.difference(x.convert("RGBA"), y.convert("RGBA")).getextrema()
        return max(hi for _, hi in box)


def _run(engine: str, bundle: str, keep: Path) -> dict:
    import greenware

    started = time.time()
    answer = greenware.matrix(bundle=bundle, engines=[engine]).model_dump(mode="json")
    wall = time.time() - started
    (report,) = answer["engines"]
    folder = Path(bundle) / "matrix" / engine
    shutil.rmtree(keep, ignore_errors=True)
    shutil.copytree(folder, keep)
    receipt = json.loads((keep / "receipt.json").read_text(encoding="utf-8")) if (keep / "receipt.json").is_file() else None
    log = (keep / "log.txt").read_text(encoding="utf-8", errors="replace") if (keep / "log.txt").is_file() else ""
    return {"wall_s": round(wall, 2), "engine_s": report.get("timing_s"), "ok": report.get("ok"),
            "error": report.get("error"), "mismatches": report.get("mismatches"), "receipt": receipt,
            "pictures": _pictures(keep), "warm": "warm " in log.split("\n", 1)[0] or "session" in log[:400],
            "fell_back": "so this job ran cold" in log, "folder": str(keep)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engines", nargs="+", required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "warm-equivalence")
    parser.add_argument("--no-rigged", action="store_true", help="leave out the rigged character (Unreal's probe project)")
    parser.add_argument("--idle", type=float, default=150.0, help="seconds to leave the warm editor waiting before one "
                                                                  "more job (0: none)")
    args = parser.parse_args()
    out = args.out.resolve()
    work = out / "work"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    shutil.copytree(ROOT / "tests" / "programs", work / "programs")
    os.chdir(work)
    import greenware
    from greenware.matrix import warm

    sequence = SEQUENCE + ([] if args.no_rigged else RIGGED)
    bundles = {}
    for name, program, params in sequence:
        if name not in bundles:
            built = greenware.build(program=f"programs/{program}", params=params, out=f"out/{name}").model_dump(mode="json")
            assert not built.get("error"), built
            bundles[name] = built["bundle"]
    report = {"engines": {}}
    for engine in args.engines:
        runs = {"floor": [], "cold": [], "warm": []}
        os.environ[warm.ENV] = "0"
        for i in range(2):
            runs["floor"].append(_run(engine, bundles[sequence[0][0]], out / engine / "floor" / str(i)))
        for i, (name, _, _) in enumerate(sequence):
            runs["cold"].append({"name": name, **_run(engine, bundles[name], out / engine / "cold" / f"{i}-{name}")})
        os.environ[warm.ENV] = str(os.getpid())
        os.environ[warm.ENGINES_ENV] = engine
        for i, (name, _, _) in enumerate(sequence):
            runs["warm"].append({"name": name, **_run(engine, bundles[name], out / engine / "warm" / f"{i}-{name}")})
        idle = None
        if args.idle:  # an editor left waiting, as between test files of other engines
            launches = warm.summary()["engines"].get(engine, {}).get("launches", 0)
            time.sleep(args.idle)
            name = sequence[0][0]
            after = _run(engine, bundles[name], out / engine / "warm" / "after-idle")
            idle = {"ok": after["ok"], "pictures_same": _same_images(engine, runs["cold"][0], after),
                    "mismatches_same": after["mismatches"] == runs["cold"][0]["mismatches"],
                    "seconds": args.idle, "same_editor": warm.summary()["engines"][engine].get("launches", 0) == launches,
                    "wall_s": after["wall_s"], "fell_back": after["fell_back"],
                    "receipt_differences": _differences(_receipt(engine, runs["cold"][0]), _receipt(engine, after))}
            idle["run"] = after
        report.setdefault("warm_counts", {})[engine] = warm.summary()["engines"].get(engine, {})
        report.setdefault("warm_fallbacks", {})[engine] = warm.summary()["fallbacks"]
        warm.close_all()
        os.environ[warm.ENV] = "0"
        floor = _differences(_receipt(engine, runs["floor"][0]), _receipt(engine, runs["floor"][1]))
        rows = []
        for cold, hot in zip(runs["cold"], runs["warm"]):
            gaps = {name: _pixel_gap(Path(cold["folder"]) / name, Path(hot["folder"]) / name)
                    for name in cold["pictures"] if name in hot["pictures"] and cold["pictures"][name] != hot["pictures"][name]}
            rows.append({"name": cold["name"], "cold_wall_s": cold["wall_s"], "warm_wall_s": hot["wall_s"],
                         "cold_engine_s": cold["engine_s"], "warm_engine_s": hot["engine_s"],
                         "cold_ok": cold["ok"], "warm_ok": hot["ok"], "warm_fell_back": hot["fell_back"],
                         "receipt_differences": _differences(_receipt(engine, cold), _receipt(engine, hot)),
                         "pictures_same": _same_images(engine, cold, hot), "png_bytes_same": cold["pictures"] == hot["pictures"], "picture_gaps": gaps,
                         "mismatches_same": cold["mismatches"] == hot["mismatches"]})
        report["engines"][engine] = {"floor_receipt_differences": floor, "rows": rows, "idle": idle, "runs": runs}
        print(f"\n{engine}: cold editor against itself, receipt differences: {len(floor)}")
        print(f"warm editors: {report['warm_counts'][engine]}; fallbacks: {report['warm_fallbacks'][engine]}")
        if idle:
            print(f"after {idle['seconds']} s idle: same editor {idle['same_editor']}, {idle['wall_s']} s, "
                  f"fell back {idle['fell_back']}, receipt differences {len(idle['receipt_differences'])}")
        print(f"{'#':>2} {'bundle':10} {'cold s':>7} {'warm s':>7} {'diffs':>5} {'pictures':>9} {'fallback':>8}")
        for i, row in enumerate(rows):
            print(f"{i:2} {row['name']:10} {row['cold_wall_s']:7.1f} {row['warm_wall_s']:7.1f} "
                  f"{len(row['receipt_differences']):5} {'same' if row['pictures_same'] else 'differ':>9} "
                  f"{'yes' if row['warm_fell_back'] else 'no':>8}")
            for d in row["receipt_differences"][:8]:
                print(f"     {d}")
    report["warm_summary_note"] = "see stderr for the warm editors' own summary"
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"\nreport: {out / 'report.json'}")
    for engine, result in report["engines"].items():
        counts = report["warm_counts"][engine]
        if (counts.get("warm jobs", 0) != len(sequence) + int(bool(args.idle))
                or report["warm_fallbacks"][engine] or result["floor_receipt_differences"]):
            return 1
        if any(not job["ok"] or not job["receipt"] for group in result["runs"].values() for job in group):
            return 1
        if any(row["receipt_differences"] or not row["pictures_same"] or not row["mismatches_same"]
               or row["warm_fell_back"] for row in result["rows"]):
            return 1
        idle = result["idle"]
        if idle and (idle["fell_back"] or idle["receipt_differences"] or not idle["ok"]
                     or not idle["pictures_same"] or not idle["mismatches_same"]):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
