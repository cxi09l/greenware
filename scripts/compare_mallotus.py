"""Compare a *staged copy* of the lab tree with a Greenware bundle in an empty Unreal project.

No game project, materials or previous editor state are required. The only surviving
reference data are measurements and paired neutral captures. Keep these local.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np

from greenware.measure.projection import views


REFERENCE = "5f05ddc29542a32e3f30274f2955b2c632015dc0a77f62831fb3fe5f2e6b8fde"
# The staged package has the November 30 bark section at full detail.
TRIANGLES = [9776, 1516, 576, 220]


def check_render_counts(name, corners, meshes, expected):
    """Both the static mesh and the extracted positions must match the recorded build."""
    actual = [row["triangles"] for row in meshes]
    if actual != expected or [len(level) for level in corners] != [3 * n for n in expected]:
        raise ValueError(f"{name} triangle counts differ. Unreal {actual}, extracted "
                         f"{[len(level) / 3 for level in corners]}, expected {expected}.")
    if name == "reference":
        sections = [row["sections"] for row in meshes]
        slots = [row["slots"] for row in meshes]
        if sections != [2, 1, 1, 1] or slots != [[0, 1], [0], [0], [2]]:
            raise ValueError(f"Unexpected reference bark sections {sections} or material slots {slots}.")


def cameras():
    return {
        name: dict(position_cm=[0, y, z], yaw_deg=-90, pitch_deg=pitch, fov_deg=90)
        for name, y, z, pitch in (
            ("side", 1500, 199.943164, -4.2869945),
            ("raised", 4000, 3025.10434, -36.2936007),
        )
    }


def check_reference(path):
    if path.stat().st_size != 638173 or hashlib.sha256(path.read_bytes()).hexdigest() != REFERENCE:
        raise ValueError("Reference SHA-256 differs. Supply the unchanged local copy of SM_Mallotus_0.uasset.")


def _triangles(corners):
    points = np.array(corners, dtype=float)
    if (points.ndim != 2 or points.shape[1] != 3 or not len(points) or len(points) % 3
            or not np.isfinite(points).all() or not 0 < np.ptp(points[:, 2]) < 2000):
        raise ValueError("Missing or invalid render data in centimetres.")
    return points.reshape(-1, 3, 3) / 100


def _difference(a, b):
    return (np.asarray(a) - b).tolist()


def compare(reference, greenware):
    """Measure two sequences of local Z-up corners on one grid. Keep empty upper bands."""
    if not reference or len(reference) != len(greenware):
        raise ValueError("Need matching levels for both trees.")
    pairs = [_triangles(level) for pair in zip(reference, greenware) for level in pair]
    measured = views(pairs)
    zero = {}
    levels = []
    for i, ((silhouette, strip), mesh) in enumerate(zip(measured, pairs, strict=True)):
        if "fractions" not in strip or silhouette["mean_area_m2"] is None:
            raise ValueError(f"Could not measure all views at level {i // 2}.")
        if i % 2 == 0:
            levels.append({"level": i // 2})
        name = ("reference", "greenware")[i % 2]
        cover = np.asarray(strip["fractions"])
        baseline = zero.setdefault(name, cover)
        change = np.abs(cover - baseline) / np.maximum(.05, baseline)
        levels[-1][name] = {
            "triangles": len(mesh),
            "size_m": np.ptp(mesh.reshape(-1, 3), axis=0).tolist(),
            "cover": cover.tolist(),
            "mean_area_m2": silhouette["mean_area_m2"],
            "views": silhouette["views"],
            "max_cover_change": float(change.max()),
            "worst_band": int(np.argmax(change)),
        }
        if i % 2:
            a, b = levels[-1]["greenware"], levels[-1]["reference"]
            levels[-1]["greenware_minus_reference"] = {
                **{key: _difference(a[key], b[key]) for key in ("cover", "mean_area_m2")},
                "views": [dict(yaw_deg=x["yaw_deg"], elevation_deg=x["elevation_deg"],
                               area_m2=_difference(x["area_m2"], y["area_m2"]))
                          for x, y in zip(a["views"], b["views"], strict=True)],
            }
    return {"strip": {k: v for k, v in measured[0][1].items() if k != "fractions"}, "levels": levels}


def _capture(reference, bundle, out, unreal):
    from greenware.matrix.run import UPROJECT, projects_dir

    projects_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=projects_dir(), prefix="lab-") as scratch:
        project = Path(scratch)
        uproject = project / "GreenwareLab.uproject"
        uproject.write_text(json.dumps(UPROJECT), encoding="utf-8")
        tree = project / "Content/Lab/SM_Mallotus_0.uasset"
        tree.parent.mkdir(parents=True)
        shutil.copyfile(reference, tree)
        check_reference(tree)
        raw = project / "trees.json"
        script = Path(__file__).resolve().with_name("mallotus_unreal.py")
        args = dict(bundle=str(bundle), out=str(out), raw=str(raw), cameras=cameras())
        with (out / "unreal.log").open("wb") as log:
            run = subprocess.run(
                [str(unreal), str(uproject), f"-ExecutePythonScript={script}", "-unattended", "-nop4",
                 "-nosplash", "-DisablePlugins=Fab", "-EnablePlugins=EditorToolset,PhysicsToolsets",
                 "-RenderOffScreen", "-stdout", "-FullStdOutLogOutput"],
                env=dict(os.environ, GREENWARE_LAB=json.dumps(args)), stdout=log, stderr=subprocess.STDOUT,
                timeout=1200,
            )
        check_reference(tree)
        check_reference(reference)
        error = out / "error.txt"
        if error.exists():
            raise RuntimeError(error.read_text(encoding="utf-8"))
        if run.returncode or not raw.is_file():
            raise RuntimeError(f"No completed lab capture. Read {out / 'unreal.log'}.")
        return json.loads(raw.read_bytes())


def verified_capture(reference, bundle, out, unreal, generation):
    from greenware.bundle.read import open_bundle
    from greenware.ops.matrix import _bundle_files, check_loaded

    with open_bundle(bundle) as pinned:
        if pinned.generation != generation:
            raise ValueError("The tree changed since measurement. Measure again before taking pictures.")
        files = _bundle_files(pinned)
        result = _capture(reference, pinned.path, out, unreal)
        wrong, result["loaded"] = check_loaded(result.get("loaded"), files)
        if wrong:
            raise ValueError("\n".join(wrong))
        return result


def main():
    import greenware

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "bundle", "out", "unreal"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    check_reference(args.reference)
    bundle, out = args.bundle.resolve(), args.out.resolve()
    if out.is_relative_to(bundle):
        parser.error("Choose an unused output directory outside the bundle.")
    original = greenware.measure(bundle, detail="full").model_dump(mode="json")
    if original["asset"] != "mallotus" or len(original["levels"]) != 4:
        parser.error("Build the four-level calibrated Mallotus first.")
    out.mkdir(parents=True)
    result = verified_capture(args.reference, bundle, out, args.unreal.resolve(strict=True),
                              original["bundle_generation"])
    counts = [row["triangles"] for row in original["levels"]]
    for name, sizes in (("reference", TRIANGLES), ("greenware", counts)):
        check_render_counts(name, result[name], result["render_meshes"][name], sizes)
    report = compare(result["reference"], result["greenware"])
    report.update(reference_sha256=REFERENCE, fingerprint=original["fingerprint"], captures=result["captures"],
                  grid="Shared bounds for both trees, including each max_cover_change. "
                       "The authored targets use Greenware's own bounds.",
                  loaded=result["loaded"], engine=result["engine"], authored_targets=original["targets"],
                  render_meshes=result["render_meshes"],
                  bundle_generation=original["bundle_generation"])
    (out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    for row in report["levels"]:
        diff = row["greenware_minus_reference"]["cover"]
        print(row["level"], "reference", row["reference"]["triangles"], "Greenware",
              row["greenware"]["triangles"], "largest difference", f"{100 * max(diff, key=abs):+.2f} points")
    print(out / "report.json")


if __name__ == "__main__":
    main()
