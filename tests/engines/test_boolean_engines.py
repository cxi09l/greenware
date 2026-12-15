"""M1-03. Joined, intersected and cut parts as each engine holds them: every triangle one to one with its
material, colours and named values; each part's bounds; and, read back from the engine's own corners, each
solid closed with the volume worked out by hand."""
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
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/booleans/blocks.gw.py"
POLYGON = 24 / 2 * 0.04 ** 2 * math.sin(2 * math.pi / 24)
VOLUMES = {  # by material, from the fixture's sizes
    "wood": 0.006 + 0.006 - 0.20 * 0.19 * 0.05,  # two blocks less their overlap
    "metal": POLYGON * 0.20,  # a 24-sided rod's length inside the block
    "stone": 2 * 0.07 ** 3 / 3,  # the octahedron above z = 0.03: a pyramid 0.07 high
    "plaster": 4 * 0.1 ** 3 / 3 - 2 * 0.045 ** 3 / 3,  # the octahedron less the tip past x = 0.055
}


def welded(points: np.ndarray, reference: np.ndarray) -> np.ndarray:
    """Each engine corner's nearest bundle corner place, by index; every one must be within 0.1 mm."""
    out = np.empty(len(points), dtype=np.int64)
    for s in range(0, len(points), 512):
        d = np.linalg.norm(points[s:s + 512, None, :] - reference[None, :, :], axis=2)
        out[s:s + 512] = d.argmin(axis=1)
        assert d.min(axis=1).max() < 1e-4, "an engine corner is not at any bundle corner's place"
    return out


def closed(ids: np.ndarray) -> bool:
    e = np.concatenate([ids[:, [0, 1]], ids[:, [1, 2]], ids[:, [2, 0]]])
    forward = {tuple(x) for x in e}
    return len(forward) == len(e) and all((b, a) in forward for a, b in forward)


@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_booleans_land_alike(workspace, engine):
    from engines.common import keep

    shutil.copy2(FIXTURE, workspace / "programs")
    built = sdk("build", program="programs/blocks.gw.py")
    report = sdk("matrix", bundle=built["bundle"], engines=[engine])
    assert report["ok"], report["engines"]
    (native,) = report["engines"]
    checks = native["checks"]
    bundle = read_bundle(Path(built["bundle"]))
    total = sum(len(p.indices) for p in bundle.levels[0][1])
    assert checks["unmatched"] == 0 and checks["facing"] == 1
    assert checks["triangles"]["engine"] == checks["triangles"]["matched"] == total
    assert checks["triangles"]["color_corners"] == 3 * total
    assert checks["values_worst"]["wear"] <= 1e-6 and checks["part_bounds_worst_mm"] <= 0.1

    raw = json.loads(Path(native["receipt"]).read_text(encoding="utf8"))
    corners = engine_corners(engine, raw["corners"])
    triangles = corners.position.reshape(-1, 3, 3)
    if int(np.sign(np.linalg.det(FRAMES[engine].axes))) != FACING[engine]:
        triangles = triangles[:, [0, 2, 1]]
    places = np.unique(np.round(bundle_corners(bundle).position, 7), axis=0)
    measured = {}
    for material, expected in VOLUMES.items():
        mine = triangles[corners.material == material]
        a, b, c = mine[:, 0], mine[:, 1], mine[:, 2]
        volume = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)
        ids = welded(mine.reshape(-1, 3), places).reshape(-1, 3)
        measured[material] = {"triangles": int(len(mine)), "volume": volume, "expected": expected,
                              "closed": closed(ids)}
        assert closed(ids), (engine, material, "not closed as the engine holds it")
        assert volume == pytest.approx(expected, rel=1e-4), (engine, material)
    keep("M1-03", {f"blocks.{engine}.matrix.json": report, f"blocks.{engine}.png": Path(native["picture"]),
                   f"blocks.{engine}.solids.json": {"engine": engine, "solids": measured}})
