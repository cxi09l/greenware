"""A far level should cost less, and the advice must be safe to follow."""
from hashlib import sha256
from pathlib import Path

import pytest

from helpers.three_ways import every_route, sdk

FIXTURES = Path(__file__).parent / "fixtures" / "far_repairs"


def program(name):
    file = Path("programs") / f"{name}.gw.py"
    file.write_bytes((FIXTURES / file.name).read_bytes())
    return file


def test_replacement_warning_preserves_both_exclusive_groups(workspace):
    path = program("standin_lamp")
    built = every_route("build", program=str(path))
    assert [lv["triangles"] for lv in built["levels"]] == [328, 108]
    note, = [s for s in built["warnings"] if s.startswith("far level")]
    assert "74.8 m" in note and "shade" in note and "shade_far" in note
    assert "full width" in note and "overlap" in note and "'keep'" not in note
    # The author can retain the working pair without editing either rule.
    assert sdk("check", bundle=built["bundle"])["ok"]


@pytest.mark.parametrize("name", ["strap_handle", "thin_shade"])
def test_a_local_flip_can_be_repaired_without_losing_the_far_level(workspace, name):
    path = program(name)
    built = every_route("build", program=str(path))
    counts = [lv["triangles"] for lv in built["levels"]]
    assert len(counts) == 3 and counts[0] > counts[1] > counts[2] > 0, (counts, built["warnings"])
    if name == "strap_handle":
        assert counts[:2] == [916, 458] and counts[2] < 300
    assert not any("orientation" in w for w in built["warnings"])
    assert sdk("check", bundle=built["bundle"])["ok"]

    def hashes():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in Path(built["bundle"]).glob("*.glb")}
    first = hashes()
    assert len(first) == 3
    assert sdk("build", program=str(path))["bundle"] == built["bundle"]
    assert first == hashes()

def test_a_retry_cannot_bypass_the_full_mesh_safety_check(monkeypatch):
    from types import SimpleNamespace
    from greenware.levels import meshopt
    from test_component_reduction import _beads, _mesh

    source = _mesh(_beads())
    rule = SimpleNamespace(simplify=.5, error=.03)
    checks = []

    def reject(mesh, indices):
        checks.append(indices.copy())
        if len(checks) == 1:
            return "facing", indices[0]
        return "boundary", None

    monkeypatch.setattr(meshopt, "_issue", reject)
    (output, error, reason), = meshopt.reduce_with_reasons([(source, rule)], 1)
    assert len(checks) == 2 and "boundary" in reason
    assert output is source and error == 0
