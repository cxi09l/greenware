"""M1-02. A swept arch, turned wheels and a rounded body as each engine holds them: every triangle one to one with
its material and normal, each part's bounds, the wheels turning on their hinges, and, read back from the engine's
own corners, each solid closed with the bundle's volume (the wheels' worked out by hand as well)."""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.corners import FACING, bundle_corners, engine_corners
from greenware.matrix.engines import FRAMES
from helpers.three_ways import sdk

pytestmark = pytest.mark.engine
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/round/cart.gw.py"
# Two rings turned with 32 sides: 0.06 to 0.10 m out, 0.04 m wide.
WHEELS = 2 * 32 / 2 * math.sin(2 * math.pi / 32) * (0.10 ** 2 - 0.06 ** 2) * 0.04


def volume(triangles: np.ndarray) -> float:
    a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def welded(points: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Each corner's nearest bundle corner place, by index; every one must be within 0.1 mm."""
    out = np.empty(len(points), dtype=np.int64)
    for s in range(0, len(points), 512):
        d = np.linalg.norm(points[s:s + 512, None, :] - reference[None, :, :], axis=2)
        out[s:s + 512] = d.argmin(axis=1)
        assert d.min(axis=1).max() < 1e-4, "a corner is not at any bundle corner's place"
    return out


def closed(ids: np.ndarray) -> bool:
    e = np.concatenate([ids[:, [0, 1]], ids[:, [1, 2]], ids[:, [2, 0]]])
    forward = {tuple(x) for x in e}
    return len(forward) == len(e) and all((b, a) in forward for a, b in forward)


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_round_parts_land_alike(workspace, engine):
    from engines.common import keep

    shutil.copy2(FIXTURE, workspace / "programs")
    built = sdk("build", program="programs/cart.gw.py")
    report = sdk("matrix", bundle=built["bundle"], engines=[engine])
    assert report["ok"], report["engines"]
    (native,) = report["engines"]
    checks = native["checks"]
    bundle = read_bundle(Path(built["bundle"]))
    total = sum(len(p.indices) for p in bundle.levels[0][1])
    assert checks["unmatched"] == 0 and checks["facing"] == 1
    assert checks["triangles"]["engine"] == checks["triangles"]["matched"] == total
    assert checks["part_bounds_worst_mm"] <= 0.1
    raw = json.loads(Path(native["receipt"]).read_text(encoding="utf8"))
    assert len(raw["joints"]) == 2 and all(len(j["moved"]) == 2 for j in raw["joints"]), "both wheels turn"

    mine = bundle_corners(bundle)
    theirs = engine_corners(engine, raw["corners"])
    triangles = theirs.position.reshape(-1, 3, 3)
    if int(np.sign(np.linalg.det(FRAMES[engine].axes))) != FACING[engine]:
        triangles = triangles[:, [0, 2, 1]]
    places = np.unique(np.round(mine.position, 7), axis=0)
    stored = mine.position.reshape(-1, 3, 3)
    measured = {}
    for material in ("plaster", "metal", "rubber", "wood"):
        native_tris = triangles[theirs.material == material]
        expected = volume(stored[mine.material == material])
        ids = welded(native_tris.reshape(-1, 3), places).reshape(-1, 3)
        measured[material] = {"triangles": int(len(native_tris)), "volume": volume(native_tris),
                              "bundle_volume": expected, "closed": closed(ids)}
        assert closed(ids), (engine, material, "not closed as the engine holds it")
        assert volume(native_tris) == pytest.approx(expected, rel=1e-5), (engine, material)
    assert measured["rubber"]["volume"] == pytest.approx(WHEELS, rel=1e-5)
    keep("M1-02", {f"cart.{engine}.matrix.json": report, f"cart.{engine}.png": Path(native["picture"]),
                   f"cart.{engine}.solids.json": {"engine": engine, "solids": measured}})
