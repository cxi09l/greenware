"""Runs inside a dedicated Unreal editor process for MS-14: a build that missed its targets is refused, and nothing
is added to the project. Then a good bundle of the same asset imports.

Its request, in GREENWARE_FAILED_GATE: {"failed": <folder>, "good": <folder>, "output": <file.json>}.
"""
import json
import os
from pathlib import Path
import sys
import traceback

import unreal

importers = Path(__file__).resolve().parents[2] / "importers"
sys.path[:0] = [str(importers / "greenware-unreal"), str(importers / "shared")]
from greenware_unreal.importer import import_bundle  # noqa: E402

DESTINATION = "/Game/FailedGate"
assets = unreal.EditorAssetLibrary


def project() -> list:
    return sorted(str(a) for a in assets.list_assets("/Game", recursive=True, include_folder=False))


def run(args):
    out = {"engine": unreal.SystemLibrary.get_engine_version(), "pid": os.getpid()}
    before = project()
    try:
        import_bundle(args["failed"], DESTINATION)
        out["refused"] = None
    except ValueError as e:
        out["refused"] = str(e)
    try:
        import_bundle(str(Path(args["good"]).parents[1] / "overfull"), DESTINATION)
        out["overfull"] = "accepted"
    except ValueError as e:
        out["overfull"] = str(e)
    out["added_by_refused"] = sorted(set(project()) - set(before))
    imported, sidecar = import_bundle(args["good"], DESTINATION)
    out["good"] = {"asset": imported.get_path_name(), "fingerprint": sidecar["fingerprint"],
                   "added": sorted(set(project()) - set(before))}
    return out


args = json.loads(os.environ["GREENWARE_FAILED_GATE"])
try:
    result = run(args)
except Exception:
    result = {"error": traceback.format_exc()}
Path(args["output"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
