"""Transfer is explicit. An inside() check stays an independent measure of the result."""
from __future__ import annotations

import json
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from greenware import Asset
from greenware.bundle.read import read_bundle
from greenware.draw.transfer import transfer
from helpers.three_ways import sdk, three_ways

SOURCE = (Path(__file__).parent / "fixtures" / "field_guide.gw.py").read_text(encoding="utf-8")
PROGRAM = "programs/field_guide.gw.py"
needs_igl = pytest.mark.skipif(find_spec("igl") is None, reason="garment transfer needs the optional extra 'skin'")


def _mesh(positions, indices, bones):
    n = len(positions)
    m = SimpleNamespace(positions=np.array(positions, dtype=float), indices=np.array(indices, dtype=int),
                        normals=np.tile([0., 0., 1.], (n, 1)), joints=np.zeros((n, 4), dtype=np.uint8),
                        weights=np.zeros((n, 4), dtype=np.float32))
    m.joints[:, 0] = bones
    m.weights[:, 0] = 1.
    return m


@needs_igl
@pytest.mark.parametrize("obstruction", ["opposite", "tiny", "fold"])
def test_an_ineligible_nearer_surface_cannot_hide_the_body(obstruction):
    def patch(z, size, bone):
        return _mesh([(-size, -size, z), (size, -size, z), (0., size, z)], [(0, 1, 2)], bone)

    lower = patch(0., .2, 1)
    cloth = patch(.010, .003, 4)
    nearer = patch(.004, .010, 3) if obstruction == "tiny" else patch(.015, .2, 2)
    if obstruction != "tiny":
        nearer.normals *= -1
    sources = [lower, nearer]
    if obstruction == "fold":
        folded = _mesh(np.vstack([lower.positions, nearer.positions]),
                       [(0, 1, 2), (3, 5, 4)], [1, 1, 1, 2, 2, 2])
        folded.normals[3:] *= -1
        sources = [folded]
    for order in (sources, sources[::-1]):
        assert transfer(order, [cloth]) == {"matched": 3, "filled": 0, "unmatched": 0}
        assert (cloth.joints[:, 0] == 1).all() and (cloth.weights[:, 0] == 1).all()


@needs_igl
def test_triangle_interpolation_fills_a_fold_and_keeps_a_detached_piece_separate():
    body = _mesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)], [0, 1, 2])
    coat = _mesh([(0.25, 0.25, 0.01), (0.75, 0.1, 0.01), (0.5, 0.1, 0.28),
                  (0.25, 0.25, 0.01), (0.12, 0.3, 0.01), (0.1, 0.2, 0.01)],
                 [(0, 1, 2), (3, 4, 5)], 3)
    coat.normals[5] *= -1
    far = _mesh([(0, 0, 2), (1, 0, 2), (0, 1, 2)], [(0, 1, 2)], 3)
    data = transfer([body], [coat, far])
    assert data["filled"] == 2 and data["unmatched"] == 3
    assert np.array_equal(coat.joints[0], coat.joints[3]) and np.array_equal(coat.weights[0], coat.weights[3])
    w = np.zeros((6, 4))
    np.add.at(w, (np.arange(6)[:, None], coat.joints), coat.weights)
    assert np.allclose(w[0], [0.5, 0.25, 0.25, 0], atol=1/255)
    for i, a, b in [(2, 0, 1), (5, 3, 4)]:
        assert np.all(w[i] >= np.minimum(w[a], w[b]) - 1/255)
        assert np.all(w[i] <= np.maximum(w[a], w[b]) + 1/255)
    assert (w[:, 3] == 0).all() and np.allclose(w.sum(axis=1), 1)
    assert (far.joints[:, 0] == 3).all() and (far.weights[:, 0] == 1).all()


@pytest.mark.parametrize("kwargs", [{"over": []}, {"over": "arms", "smooth": True},
                                    {"over": "arms", "rigid": "hips"}, {"over": 2}])
def test_ambiguous_transfer_is_refused(kwargs):
    with pytest.raises(ValueError, match="over"):
        Asset("guide").skin("sleeve", **kwargs)


@pytest.mark.parametrize(("call", "reason"), [
    ("a.skin('jacket', over='missing')", "missing"),
    ("a.skin('jacket', over='jacket')", "body"),
    ("a.skin('jacket', over='boot_left')", "rigid"),
    ("a.skin('boot_left', over='legs')", "boot_left"),
    ("a.skin('jacket', over='trousers')\\n    a.skin('trousers', over='legs')", "body"),
    ("a.slot('costume', groups=['arms'])\\n    a.skin('jacket', over='arms')", "slot"),
])
def test_transfer_has_one_source_on_the_body(workspace, call, reason):
    src = SOURCE.replace("a.skin(coat, over=body)", "pass").replace("return a\n", call.replace("\\n", "\n") + "\n    return a\n")
    Path(PROGRAM).write_text(src, encoding="utf-8")
    err = sdk("build", program=PROGRAM)["error"]
    assert err["code"] == "BAD_RECORD" and reason in err["message"], err


def test_missing_library_names_the_garment_request_and_a_way_back(monkeypatch, workspace):
    import sys

    Path(PROGRAM).write_text(SOURCE.replace('a.skin(["arms", "legs"], smooth=True)', 'pass'), encoding="utf-8")
    monkeypatch.setitem(sys.modules, "igl", None)
    err = sdk("build", program=PROGRAM)["error"]
    assert err["code"] == "MISSING_PACKAGE" and "over=" in err["message"], err
    assert sys.executable in err["next"] and "over=" in err["next"]


@needs_igl
def test_arm_and_leg_show_through_by_pose_and_body_and_gear_do_not_change(workspace):
    Path(PROGRAM).write_text(SOURCE, encoding="utf-8")
    figures = {}
    for use in (False, True):
        result = sdk("build", program=PROGRAM, params={"transfer": use}, out="after" if use else "before")
        assert "error" not in result, result
        seen = sdk("measure", bundle=result["bundle"], detail="full")
        assert not seen.get("inside_not_checked"), seen
        figures[use] = read_bundle(result["bundle"]), seen.get("shows_through", [])
    (base, faults), (dressed, left) = figures.values()
    assert {row["outer"] for row in faults if "pose" in row} == {"jacket", "trousers"}, faults
    assert not left, left
    for p, q in zip(base.levels[0][1], dressed.levels[0][1], strict=True):
        assert p.material == q.material
        assert p.swap_slot == q.swap_slot
        if p.swap_slot is None or p.material in ("skin", "boots"):
            assert np.array_equal(p.weights, q.weights) and np.array_equal(p.joints, q.joints)
        if p.material == "boots":
            assert (q.weights[:, 0] == 1.0).all()
    weights = dressed.sidecar["skeleton"]["weights"]
    for garment, source in (("jacket", "arms"), ("trousers", "legs")):
        row = weights["groups"][garment]
        assert row["rule"] == "transfer" and row["over"] == [source]
        assert row["matched"] > 0 and row["unmatched"] == 0
    recipe = json.loads((dressed.path / "field_guide.recipe.json").read_bytes())
    assert set(recipe["toolchain"]["packages"]) >= {"libigl", "scipy"}


@needs_igl
@pytest.mark.skipif(find_spec("xatlas") is None, reason="unwrap needs the optional extra 'unwrap'")
def test_cutting_uv_seams_keeps_transferred_weights_and_the_recipe(workspace):
    def corners(bundle):
        return {(p.swap_slot, p.material, tuple(x), tuple(j), tuple(w))
                for p in bundle.levels[0][1]
                for x, j, w in zip(p.positions, p.joints, p.weights, strict=True)}

    Path(PROGRAM).write_text(SOURCE, encoding="utf-8")
    plain = read_bundle(sdk("build", program=PROGRAM, out="plain")["bundle"])
    source = SOURCE.replace("    return a\n", '    a.unwrap(["jacket", "trousers"], texels_per_metre=128)\n    return a\n')
    Path(PROGRAM).write_text(source, encoding="utf-8")
    result = sdk("build", program=PROGRAM, out="textured")
    assert "error" not in result, result
    packed = read_bundle(result["bundle"])
    assert corners(plain) == corners(packed)
    assert packed.sidecar["skeleton"]["weights"] == plain.sidecar["skeleton"]["weights"]
    assert packed.sidecar["uvs"]["images"][0]["groups"] == ["jacket", "trousers"]
    recipe = json.loads((packed.path / "field_guide.recipe.json").read_bytes())
    assert set(recipe["toolchain"]["packages"]) >= {"libigl", "scipy", "xatlas"}
    assert sdk("check", bundle=result["bundle"])["ok"]
    report = sdk("measure", bundle=result["bundle"], detail="full")
    assert "error" not in report and report["uvs"]
    assert not report.get("inside_not_checked") and not report.get("shows_through")


@needs_igl
def test_transfer_repeats_and_has_the_same_summary_through_all_routes(workspace):
    Path(PROGRAM).write_text(SOURCE, encoding="utf-8")
    result = three_ways("build", program=PROGRAM)
    assert "error" not in result, result
    assert sdk("check", bundle=result["bundle"])["ok"]
    again = sdk("build", program=PROGRAM)
    assert again["fingerprint"] == result["fingerprint"]
