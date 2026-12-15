"""Read a smooth sweep, a soft loft and an authored far stand-in through every engine."""
from pathlib import Path
import json

import pytest

from engines.common import through

PROGRAM = """from greenware import Asset, box, drop, geom, loft, show_from, sweep

def build(p):
    a = Asset("shape_study")
    a.part(box(1.4, .55, .12, radius=.035), material="base", group="base", at=(0, 0, .06))
    path = [(0, 0, 0), (.03, 0, .23), (.16, 0, .38)]
    a.part(sweep(geom.profile_circle(.045, sides=16), path, crease_deg=45),
           material="tube", group="detail", at=(-.4, 0, .12))
    rings = [geom.profile_circle(r, sides=16) for r in (.11, .14, .09)]
    a.part(loft(rings, path=path, crease_deg=45), material="soft", group="detail", at=(.2, 0, .12))
    a.part(box(.72, .14, .33), group="far_proxy", material="proxy", at=(0, 0, .285))
    a.levels(count=2, detail=drop(1), far_proxy=show_from(1))
    return a
"""


@pytest.mark.engine
@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_native_soft_shapes_and_far_substitute(workspace, engine):
    program = Path("programs/shape_study.gw.py")
    program.write_text(PROGRAM, encoding="utf-8")
    report = through(engine, str(program), "M1-39/shapes")
    from greenware.bundle.read import read_bundle

    bundle = read_bundle(Path("out/shape_study"))
    assert [{p.material for p in prims} for _, prims in bundle.levels] == [
        {"base", "tube", "soft"}, {"base", "proxy"}]
    levels = json.loads(Path(report["receipt"]).read_bytes())["levels"]
    assert len(levels) == 2
    assert report["checks"]["unmatched"] == 0
    assert report["checks"]["triangles"]["matched"] == sum(len(p.indices) for p in bundle.levels[0][1])
