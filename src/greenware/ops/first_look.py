"""Build a fresh game preview from a received parts record, without opening any program."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

from greenware.bundle.storage import bad_bundle, bundle_session
from greenware.errors import GreenwareError
from greenware.ops.library import _apart, _new, _path, _writing
from greenware.ops.paths import shown
from greenware.ops.sheet import PictureResult
from greenware.ops.table import operation


class FirstLook(PictureResult):
    asset: str
    source: str
    fingerprint: str
    output_id: str
    bundle_generation: str
    bundle: str
    triangles: list[int]
    parts: int
    program_run: bool = False

    def text(self):
        look = "   clay" if self.clay else ""
        return (f"{self.asset}{look}   redrawn from {self.parts} parts without running the program\n"
                f"triangles by level   {self.triangles}\n{self.bundle}/   game copy for matrix\n"
                + "\n".join(self.pictures)
                + "\nFor another finish, run first_look on the received folder with a new --out path.")


def _redraw(folder: Path, dest: Path, *, clay: bool):
    from greenware.bundle.read import read_bundle
    from greenware.bundle.runtime import write_data
    from greenware.ops.build import Authored, Ran, _check_group_slots, _check_joints_at_full_detail, _check_merge, draw_asset
    from greenware.record.received import load
    from greenware.view.sheets import review

    record, binary, reader, side, rows = load(folder)
    merge = side.get("merge", "material")
    _check_merge(merge)
    if merge == "group":
        _check_group_slots(record)
    _check_joints_at_full_detail(record)
    # Recreate only the declaration fields that participate in the fingerprint.
    # The recipe's presence contributes its filename. No program, recipe, input,
    # function or GLB in the incoming folder is opened by this path.
    parameters = {k: side[k] for k in ("params", "families") if k in side}
    data = Ran(Path(record.asset + ".gw.py"), "", {}, binary, {}, {}, parameters=parameters)
    made = Authored(record, data, {} if "recipe" in side else None, {}, reader)
    from greenware.bundle.history import parents
    _, _, built = draw_asset(made, merge=merge, recorded=True, inherited=parents(rows))
    fresh = built["sidecar"]
    if any(fresh[k] != side[k] for k in ("fingerprint", "output_id")):
        raise bad_bundle("drawing the supplied record does not reproduce the asset's fingerprint and output id")
    generation = write_data(fresh, dest, rows, built["files"].__getitem__)
    scene = read_bundle(dest, runtime=True)
    if generation != scene.generation:
        raise bad_bundle("the game preview changed while drawing")
    device, _, pictures = review(scene, clay=clay)
    for name, raw in pictures.items():
        (dest / name).write_bytes(raw)
    return dict(asset=record.asset, source=record.source, fingerprint=fresh["fingerprint"], output_id=fresh["output_id"],
                bundle_generation=generation, device=device, pictures=list(pictures), parts=len(record.parts),
                triangles=[lv["triangles"] for lv in fresh["levels"]])


def _worker():
    from greenware.record.received import refused

    folder, dest = map(Path, sys.argv[1:3])
    try:
        report = _redraw(folder, dest, clay=sys.argv[3] == "clay")
    except GreenwareError as exc:
        report = exc.to_json()
    except (MemoryError, OSError, OverflowError, IndexError, TypeError, KeyError, AttributeError,
            ValueError, ArithmeticError, RecursionError, RuntimeError) as exc:
        report = refused(f"The data is invalid or exceeds a limit ({type(exc).__name__}).").to_json()
    (dest.parent / "answer.json").write_text(json.dumps(report), encoding="utf8")


def _run(folder: Path, dest: Path, *, clay: bool):
    from greenware.run.native import TIMEOUT_S
    from greenware.record.received import refused

    # Start outside the received tree with isolated Python imports and one bounded
    # process for the record, mesh operations and picture. No pickle or executable input.
    script = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
              "from greenware.ops.first_look import _worker; _worker()")
    args = [sys.executable, "-I", "-c", script, str(Path(__file__).resolve().parents[2]), str(folder), str(dest),
            "clay" if clay else "finish"]
    env = {**os.environ, "GREENWARE_VIEW_IN_PROCESS": "1"}
    try:
        proc = subprocess.run(args, cwd=dest.parent, timeout=TIMEOUT_S, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise refused(f"Drawing took more than {TIMEOUT_S} seconds.") from None
    if proc.returncode:
        raise refused(f"The isolated drawing process stopped (exit {proc.returncode}).")
    report = json.loads((dest.parent / "answer.json").read_bytes())
    if "error" in report:
        error = report["error"]
        if error["code"] not in ("DEVICE_LOST", "NO_DEVICE"):
            raise GreenwareError(error["code"], error["message"],
                                 "Ask the author for a complete current build and retry first_look. "
                                 "Keep the received program closed.")
        raise GreenwareError(error["code"], error["message"],
                             error.get("next") or "Request a complete bundle from its author and try again.")
    return report


@operation("first_look", collection=True, pictures=True)
def first_look(bundle: str, out: str, clay: bool = False) -> FirstLook:
    """Redraw a received asset from checked parts. Return pictures and a new game copy, without granting trust.

    Args:
        bundle: a received asset folder. Its original program, GLBs and pictures may be absent.
        out: fresh destination for the pictures and game files. Use this folder with matrix.
        clay: use matte gray in the review pictures only. Glass and cutouts draw solid.
    """
    with _writing():
        source, dest = _path(bundle), _path(out)
        _apart(source, dest)
        with _new(dest) as stage:
            with bundle_session(source, recover=False):
                report = _run(source, stage, clay=clay)
            names = report.pop("pictures")
            answer = FirstLook(**report, bundle=shown(dest), clay=clay, pictures=[shown(dest / name) for name in names])
            answer._image_bytes = tuple((stage / name).read_bytes() for name in names)
        return answer
