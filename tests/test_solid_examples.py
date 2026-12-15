"""Whole authoring path, using the examples a new user can edit."""
from hashlib import sha256
from pathlib import Path
import shutil

import pytest

from conftest import validate_glbs
from greenware.bundle.read import read_bundle
from helpers.three_ways import three_ways

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/solid_edges"
BUDGET = {"worklight": (12000, 6000, 3000), "station": (15000, 8000, 4000)}


def example(name):
    source = EXAMPLES / f"{name}.gw.py"
    target = Path("programs") / source.name
    shutil.copyfile(source, target)
    return target.as_posix()


@pytest.mark.parametrize("name", BUDGET)
def test_the_exact_examples_build_through_all_routes(workspace, name):
    result = three_ways("build", program=example(name))
    assert "bundle" in result, result
    assert three_ways("check", bundle=result["bundle"])["ok"]
    bundle = (workspace / result["bundle"]).resolve()
    meshes = read_bundle(bundle).levels
    counts = [sum(len(p.indices) for p in pieces) for _, pieces in meshes]
    paths = sorted(bundle.glob("*.glb"))
    print("SOLID", name, counts, [sha256(path.read_bytes()).hexdigest() for path in paths])
    assert len(counts) == len(paths) == 3
    assert counts[0] > counts[1] > counts[2]
    assert all(actual <= budget for actual, budget in zip(counts, BUDGET[name]))
    for row in validate_glbs(paths):
        assert not row["errors"] and not row["warnings"], row
