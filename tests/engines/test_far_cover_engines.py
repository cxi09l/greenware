"""M1-13: the calibrated Mallotus in each engine. The stored geometry of every level it keeps, which material owns
which triangles at each level, and the switch thresholds arrive alike: every triangle one to one, its material
included, and each level's switch within a ten-thousandth of the sidecar's. Each engine's receipt lists every level
with its triangles and bounds; its picture, of level 0 as every importer draws it, is kept under out/evidence/M1-13/ (not committed).
Each far level is drawn alone too, through the sheet's front camera, and each of those pictures must be its own level's: nearer its outline, as the sheet's renderer draws it, than
any other level's, and within matrix/sheet.py's FAR_ALLOWED of it, so the same level drawn three times fails."""
import json
from pathlib import Path

import pytest

import numpy as np
from PIL import Image

from engines.common import keep, through
from greenware.bundle.read import read_bundle
from greenware.matrix.sheet import far_check, far_masks

ENGINES = ("unreal", "unity", "godot", "blender", "three")


@pytest.mark.engine
@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ENGINES])
def test_the_calibrated_mallotus_lands_alike_at_every_level(workspace, engine):
    report = through(engine, "programs/calibrated/mallotus.gw.py", "M1-13/far-cover")
    bundle = read_bundle(Path("out/mallotus"))
    side, count = bundle.sidecar, len(bundle.levels)
    assert count >= 2 and side["levels"][0]["file"] == "mallotus.glb"
    checks = report["checks"]
    assert checks["unmatched"] == 0 and checks["facing"] == 1.0
    assert checks["far"]["unmatched"] == 0 and checks["far"]["level"] == count - 1
    assert checks["switch"]["worst_relative"] < 1e-4
    assert set(checks["levels"]) == {str(k) for k in range(1, count)}
    for k in range(count):
        measured = checks if k == 0 else checks["levels"][str(k)]
        assert measured["unmatched"] == 0 and measured["facing"] == 1.0, k
        assert measured["triangles"]["matched"] == side["levels"][k]["triangles"], k
    native = json.loads(Path(report["receipt"]).read_bytes())
    assert len(native["levels"]) == count
    for k, (level, (_, prims)) in enumerate(zip(native["levels"], bundle.levels)):
        assert sorted(level["materials"]) == ["bark", "leaf"], k
    objects = sorted(native["objects"], key=lambda o: o["level"])
    assert [o["level"] for o in objects] == list(range(count))
    for k, (obj, (_, prims)) in enumerate(zip(objects, bundle.levels)):
        assert set(obj["materials"]) == {p.material for p in prims} == {"bark", "leaf"}
        assert obj["triangles"] == side["levels"][k]["triangles"], k
        # Each level's own size; an engine gives its bounds in its own axes and units. Unreal holds the far levels
        # as LODs of one mesh and gives the whole asset's bounds, in centimetres, which level 0's must match.
        found, scale = (obj["bounds"], 1.0) if "bounds" in obj else (native["bounds"] if k == 0 else None, 0.01)
        if found is None:
            continue
        low, high = bundle.bounds(k)
        got = sorted((b - a) * scale for a, b in zip(found["min"], found["max"]))
        want = sorted((high - low).tolist())
        assert max(abs(a - b) for a, b in zip(got, want)) < 1e-4, (engine, k, got, want)
    picture = Path(report["receipt"]).parent / native["picture"]
    assert picture.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    # Each far level's own picture, beside level 0's: the level it shows, by its outline.
    folder = Path(report["receipt"]).parent
    assert set(native.get("far_pictures") or {}) == {str(k) for k in range(1, count)}, native.get("far_pictures")
    masks = far_masks(bundle)
    found = []
    for k in range(1, count):
        with Image.open(folder / native["far_pictures"][str(k)]) as image:
            rgba = np.asarray(image.convert("RGBA"))
        found.append(far_check(rgba[..., 3], masks, k))
        keep("M1-13/far-cover", {f"mallotus.{engine}.far-{k}.png": folder / native["far_pictures"][str(k)]})
    keep("M1-13/far-cover", {f"mallotus.{engine}.far-checks.json": found})
    assert all(f["passed"] for f in found), found
