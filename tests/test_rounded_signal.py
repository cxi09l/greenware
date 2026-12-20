"""Exact edges on the original fairground signal prop, without changing its pinned source."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import pytest

from conftest import validate_glbs
from engines.common import through
from greenware.bundle.read import read_bundle
from helpers.three_ways import three_ways


def rounded_signal():
    original = Path("programs/rifle.gw.py").read_text(encoding="utf-8")
    panel = "prop.part(panel,"
    assert original.count(panel) == 1
    source = "from greenware import bevel, fillet\n" + original.replace(panel, "prop.part(fillet(panel, .002),")
    handle = "box(1.6 * u, 1.8 * u, 3.5 * u)"
    assert source.count(handle) == 1
    source = source.replace(handle, f"bevel({handle}, .002, segments=1)")
    target = Path("programs/rounded/rifle.gw.py")
    target.parent.mkdir(exist_ok=True)
    target.write_text(source, encoding="utf-8", newline="\n")
    return target.as_posix()


def test_rounded_signal_is_closed_at_all_three_levels(workspace):
    built = three_ways("build", program=rounded_signal())
    assert "bundle" in built, built
    assert three_ways("check", bundle=built["bundle"])["ok"]
    folder = Path(built["bundle"]).resolve()
    bundle = read_bundle(folder)
    assert len(bundle.levels) == 3
    parts = json.loads((folder / "rifle.parts.json").read_bytes())["parts"]
    shapes = {part["group"]: part["shape"] for part in parts}
    assert shapes["receiver"]["kind"] == shapes["grip"]["kind"] == "bevel"
    assert shapes["receiver"]["params"]["exact"] == "fillet"
    assert shapes["grip"]["params"]["segments"] == 1
    counts = []
    for _, pieces in bundle.levels:
        counts.append(sum(len(p.indices) for p in pieces))
        for part in pieces:
            # Weld coincident vertices at seams and require two opposite uses of every edge.
            _, weld = np.unique(part.positions, axis=0, return_inverse=True)
            edges = Counter()
            for a, b, c in weld.ravel()[part.indices]:
                assert len({a, b, c}) == 3
                edges.update(((a, b), (b, c), (c, a)))
            assert edges and all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())
    paths = sorted(folder.glob("*.glb"))
    assert len(paths) == 3
    print("Rounded signal", built["fingerprint"], counts, [sha256(path.read_bytes()).hexdigest() for path in paths])
    assert 0 < counts[2] < counts[1] < counts[0] <= 12000
    assert counts[1] <= 6000 and counts[2] <= 3000
    for row in validate_glbs(paths):
        assert not row["errors"] and not row["warnings"], row


@pytest.mark.engine
@pytest.mark.parametrize("engine", [pytest.param(e, marks=getattr(pytest.mark, e))
                                    for e in ("unreal", "unity", "godot", "blender", "three")])
def test_rounded_signal_in_editor(workspace, engine):
    report = through(engine, rounded_signal(), "M2-10/rounded-signal")
    assert len(json.loads(Path(report["receipt"]).read_bytes())["levels"]) == 3
    checks = report["checks"]
    assert checks["unmatched"] == 0 and checks["facing"] == 1
    pieces = read_bundle(Path("out/rifle")).levels[0][1]
    assert checks["triangles"]["matched"] == sum(len(p.indices) for p in pieces)
