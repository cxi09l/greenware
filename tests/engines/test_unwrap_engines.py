"""Unwrapped UVs in every engine: the checker on the building's walls (a proposal, 12 December 2026).

The matrix matches every triangle the engine holds, at every level, with the bundle's: each corner's place, normal
and UV0 within 1e-6, after undoing the engine's own V direction: glTF's V runs down the image; Blender's importer
and Unity's glTFast hold it turned up (1 - v), their receipts say so, and the matrix turns it back; Unreal, Godot
and three.js keep glTF's. So no mismatch means the engine's UVs are Greenware's. The picture must show the checker's dark squares as many separate squares, not a smear or one
flat colour."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from engines.common import through
from engines.picture_checks import _components

pytestmark = [pytest.mark.engine,
              pytest.mark.skipif(importlib.util.find_spec("xatlas") is None,
                                 reason="xatlas is not installed: these run with the unwrap extra")]

ENGINES = [pytest.param(e, marks=getattr(pytest.mark, e)) for e in ("unreal", "unity", "godot", "blender", "three")]


def dark_squares(picture: Path) -> tuple[int, int]:
    """The checker's dark blue squares in a picture: how many pixels, and how many separate squares."""
    rgb = np.asarray(Image.open(picture).convert("RGB"), dtype=np.int16)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    blue = (b - r > 18) & (b - g > 8) & (b < 200)
    squares = [c for c in _components(blue) if len(c) >= 12]
    return int(blue.sum()), len(squares)


@pytest.mark.parametrize("engine", ENGINES)
def test_the_checker_on_the_walls_in_each_engine(workspace, engine):
    report = through(engine, "programs/uv_shelter.gw.py", "unwrap")
    pixels, squares = dark_squares(Path(report["picture"]))
    assert pixels >= 800 and squares >= 20, (engine, pixels, squares)


@pytest.mark.parametrize("engine", ENGINES)
def test_a_fixed_rail_keeps_its_checker_across_a_real_level_change(workspace, engine):
    """Use the recovery from a far-level padding warning. The rest of the building still simplifies."""
    import hashlib
    import json
    from engines.common import keep
    from greenware.bundle.read import read_bundle
    from helpers.three_ways import sdk

    path = Path("programs/uv_shelter.gw.py")
    source = path.read_text(encoding="utf-8").replace("Asset, box, cut", "Asset, box, cut, draw, drop, mesh")
    source = source.replace("    asset.part(tube(1.2, 0.05, bend=40),",
                            "    m = draw(tube(1.2, 0.05, bend=40))\n"
                            "    asset.part(mesh(m.positions, m.indices, normals=m.normals),")
    source = source.replace("    asset.levels(count=2)",
                            '    asset.part(box(1,.4,.45,at=(0,1,.22)),group="bench",material="wood")\n'
                            "    asset.levels(count=2, bench=drop(from_level=1))")
    path.write_text(source, encoding="utf-8")
    report = through(engine, path.as_posix(), "unwrap/entry")
    # The original case differed at one V coordinate across machines despite both passing
    # their own native comparisons. Check exact UV bytes as well as the native errors.
    bundle = read_bundle("out/uv_shelter")
    uv = np.concatenate([p.uv0 for p in bundle.levels[0][1]])
    assert hashlib.sha256(uv.astype("<f4").tobytes()).hexdigest() == (
        "5fdb00ba032e1fec2f90230c665b1d785d4370b186e7b42c3005cfb8fdd2e868")
    far = report["checks"]["levels"]["1"]
    assert far["unmatched"] == 0 and far["triangles"]["uv0_worst"] < 1e-6
    assert far["triangles"]["matched"] < report["checks"]["triangles"]["matched"]
    receipt = Path(report["receipt"])
    picture = json.loads(receipt.read_bytes())["far_pictures"]["1"]
    keep("unwrap/entry", {f"entry.{engine}.far.png": receipt.parent / picture})
    measured = sdk("measure", bundle="out/uv_shelter", detail="full")
    near_uv, far_uv = measured["uvs"][0]["levels"]
    assert far_uv["past_padding"] == far_uv["overlapping_texels"] == 0
    assert (near_uv["lowest"], near_uv["highest"]) == (far_uv["lowest"], far_uv["highest"])
    assert 95 < far_uv["lowest"] <= far_uv["highest"] < 97
