"""Shared steps for the engine tests: build a test program, run one engine, keep the evidence. The
comparison runs through the SDK; test_matrix.py runs it through the SDK, the CLI and MCP, on the box."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from helpers.three_ways import sdk

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "evidence"
# Where an ordinary run keeps the same files: untracked, so a test run leaves the repository clean.
RUN_EVIDENCE = ROOT / "out" / "evidence"


# Timings and each request's own file digests. bundle_generation stays: it is the digest of the bundle's exact files, the same for identical
# builds, and it ties each receipt to the bundle it read.
VOLATILE = {"timing_s", "files_sha256", "sheet_sha256"}


def _steady(obj):
    """Drop what changes from run to run, so kept evidence changes only when results do."""
    if isinstance(obj, dict):
        return {k: _steady(v) for k, v in obj.items() if k not in VOLATILE}
    if isinstance(obj, list):
        return [_steady(v) for v in obj]
    return obj


def keep(feature: str, files: dict[str, Path | str | dict | list]) -> None:
    """Copy files (or write JSON) into evidence/<feature>/ when GREENWARE_WRITE_EVIDENCE=1.

    Without it, the same files go to out/evidence/<feature>/, untracked, so ordinary pytest runs never change
    git-tracked evidence. Every test that keeps evidence does it through here (tests/test_hygiene.py holds it).
    """
    dest = (EVIDENCE if os.environ.get("GREENWARE_WRITE_EVIDENCE") == "1" else RUN_EVIDENCE) / feature
    dest.mkdir(parents=True, exist_ok=True)
    for name, src in files.items():
        if isinstance(src, (dict, list)):
            data = src
        elif str(src).endswith(".json"):
            data = json.loads(Path(src).read_text(encoding="utf-8"))
        else:
            shutil.copyfile(src, dest / name)
            continue
        (dest / name).write_text(json.dumps(_steady(data), indent=2) + "\n", encoding="utf-8", newline="\n")


def through(engine: str, program: str, feature: str) -> dict:
    """Build `program`, run `engine` on it, check its picture is a PNG, keep the evidence."""
    built = sdk("build", program=program)
    assert "error" not in built, built
    result = sdk("matrix", bundle=built["bundle"], engines=[engine])
    (report,) = result["engines"]
    assert report["error"] is None, report["error"]
    assert report["mismatches"] == [], report["mismatches"]
    assert result["ok"], result
    assert Path(report["picture"]).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", report["picture"]
    asset = built["asset"]
    keep(feature, {
        f"{asset}.{engine}.matrix.json": result,
        f"{asset}.{engine}.receipt.json": Path(report["receipt"]),
        f"{asset}.{engine}.png": Path(report["picture"]),
    })
    return report


def box_through(engine: str, feature: str) -> dict:
    return through(engine, "programs/box.gw.py", feature)
