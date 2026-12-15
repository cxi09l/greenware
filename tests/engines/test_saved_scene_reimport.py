"""A placed Unreal mesh survives a failed revision and changes in place on a valid revision."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
import pytest
from PIL import Image

from greenware.matrix.engines import engine_path
from greenware.matrix.run import UPROJECT
from greenware.ops.build import build

from engines.common import keep

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.engine, pytest.mark.unreal, pytest.mark.cold_editors]


def inspect_pictures(run, names):
    """Count the visible project-owned cyan material using the same camera in all three pictures."""
    masks = []
    colours = []
    for name in names:
        with Image.open(run / name) as picture:
            rgb = np.asarray(picture.convert("RGB"), dtype=float)
        red, green, blue = np.moveaxis(rgb, 2, 0)
        mask = (green > 90) & (blue > 100) & (green > red + 25) & (blue > red + 30)
        assert mask.mean() > 0.03, f"{name}: expected a visible cyan project material"
        masks.append(mask)
        colours.append(np.median(rgb[mask], axis=0).tolist())
    a, b, c = masks
    overlap = np.count_nonzero(a & b) / np.count_nonzero(a | b)
    assert overlap > 0.97, "rejected revision changed the visible silhouette"
    assert np.allclose(colours[0], colours[1], atol=8), "rejected revision changed the visible material"
    assert c.sum() > 1.45 * a.sum(), "the successfully widened mesh should occupy more of the fixed view"
    return {"cyan_pixels": [int(mask.sum()) for mask in masks], "median_rgb": colours,
            "A_after_B_silhouette_overlap": round(overlap, 5)}


def test_saved_scene_reimport():
    exe = engine_path("unreal")
    runs = ROOT / "out" / "review-reimport"
    runs.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="unreal-", dir=runs))
    program = ROOT / "tests" / "programs" / "box.gw.py"
    revisions = {key: build(str(program), params={"width": width}, out=str(run / key))
                 for key, width in (("A", 0.4), ("C", 0.85))}
    bundles = {key: str((run / key / "box").resolve()) for key in revisions}
    broken = run / "B" / "box"
    shutil.copytree(bundles["C"], broken)
    (broken / "box.glb").unlink()
    bundles["B"] = str(broken)
    project = run / "SceneGate.uproject"
    (run / "Content").mkdir()
    project.write_text(json.dumps(UPROJECT), encoding="utf-8")
    script = ROOT / "tests" / "engines" / "unreal_saved_scene.py"
    steps = []
    for phase in ("place_A", "reject_B", "apply_C", "reopen_C"):
        output = run / (phase + ".json")
        log = run / (phase + ".log")
        args = {"phase": phase, "bundles": bundles, "output": str(output)}
        with log.open("w", encoding="utf-8") as stream:
            cmd = [str(exe), str(project), f"-ExecutePythonScript={script}", "-RenderOffScreen",
                   "-unattended", "-nop4", "-nosplash", "-nosound", "-stdout", "-FullStdOutLogOutput"]
            proc = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT, timeout=900,
                                  env={**os.environ, "GREENWARE_SCENE_GATE": json.dumps(args)})
        assert output.exists(), f"{phase}: editor exited {proc.returncode} without a receipt; see {log}"
        result = json.loads(output.read_text(encoding="utf-8"))
        assert "error" not in result and proc.returncode == 0, (result, log)
        steps.append(result)
    original = steps[0]["scene"]
    assert steps[1]["scene"] == original
    assert steps[2]["before"] == original  # fresh editor, after rejecting B
    changed = steps[2]["scene"]
    assert {k: v for k, v in original.items() if k != "size_cm"} == {
        k: v for k, v in changed.items() if k != "size_cm"}
    assert original["size_cm"] == pytest.approx([40, 30, 20])
    assert changed["size_cm"] == pytest.approx([85, 30, 20])
    assert steps[3]["scene"] == changed  # fresh editor, no rebuild or import
    assert original["triangles"] == 12
    assert original["location_cm"] == [17, -23, 41]
    assert original["rotation_deg"] == pytest.approx([10, 25, 5])
    assert original["scale"] == pytest.approx([1.25, 0.8, 1.1])
    assert original["override"].startswith("/Game/SceneGate/ProjectMaterial.")
    assert original["mesh"] == "/Game/Greenware/Assets/box/box.box"
    pictures = ["place_A.png", "reopened_after_B.png", "reopen_C.png"]
    visual_checks = inspect_pictures(run, pictures)
    record = {"test": "tests/engines/test_saved_scene_reimport.py::test_saved_scene_reimport",
              "fingerprints": {key: report.fingerprint for key, report in revisions.items()},
              "expected_width_cm": {"A": 40, "after_B": 40, "C": 85},
              "map": "/Game/SceneGate/Placed", "fresh_editor_processes": len(steps),
              "pictures": pictures, "picture_checks": visual_checks, "steps": steps}
    keep("review-reimport", {**{name: run / name for name in pictures}, "unreal.json": record})
