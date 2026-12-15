"""M2-08: the matrix compares the names an engine ends up with (nodes, material slots, attachment points and
colliders, each with what it hangs from) against the sidecar, and takes the project's role list as `roles=`.

A names list is made by hand from the sidecar, as a correct importer reports it: it must pass. Each spoil changes
one thing an importer could get wrong, and must be named plainly, with the engine."""
from __future__ import annotations

import copy
import json

import pytest

from greenware.bundle.read import read_bundle
from greenware.matrix.engines import ENGINES
from greenware.matrix.names import KINDS, LABEL, NATIVE, compare_names, expected_names
from helpers.three_ways import sdk, three_ways

# The rifle: moving parts, attachment points and colliders; the crate: colliders; the character: attachment points and
# colliders on bones.


def _names(bundle, engine: str) -> dict:
    """What a correct importer reports."""
    want = expected_names(bundle, engine)
    return {"nodes": [{"name": n, "parent": p} for n, p in want["nodes"].items()],
            "slots": list(want["slots"]),
            "attachments": [{"name": n, "parent": p} for n, p in want["attachments"].items()],
            "colliders": [{"name": n, "parent": p} for n, p in want["colliders"].items()]}


@pytest.fixture
def bundles(workspace):
    return {name: read_bundle(workspace / sdk("build", program=f"programs/{name}.gw.py")["bundle"])
            for name in ("rifle", "crate", "character")}


@pytest.mark.parametrize("engine", ENGINES)
def test_a_correct_engine_passes_and_every_kind_is_checked(bundles, engine):
    for b in bundles.values():
        bad, checks = compare_names(engine, {"names": _names(b, engine)}, b)
        assert bad == [], bad
        assert set(checks["checked"]) == set(KINDS) and "not_reported" not in checks


def test_the_sidecar_holds_what_each_kind_is_checked_against(bundles):
    rifle = expected_names(bundles["rifle"], "three")
    assert rifle["nodes"] == {"rifle": None, "magazine": "rifle", "bolt": "rifle"}, rifle["nodes"]
    assert set(rifle["attachments"]) == {"socket_muzzle", "socket_grip", "socket_cheek"} and rifle["colliders"]
    crate = expected_names(bundles["crate"], "three")
    assert set(crate["colliders"]) == {"body", "handle", "lid"} and set(crate["colliders"].values()) == {"crate"}
    char = expected_names(bundles["character"], "unity")
    assert any(p != "character" for p in char["colliders"].values()), "a collider rides on a bone"


def _spoiled(bundle, engine, change) -> list[str]:
    names = copy.deepcopy(_names(bundle, engine))
    change(names)
    return compare_names(engine, {"names": names}, bundle)[0]


def test_a_renamed_node_is_named_as_renamed(bundles):
    b = bundles["rifle"]
    node = _names(b, "blender")["nodes"][1]["name"]

    def rename(n):
        n["nodes"][1]["name"] = node + ".001"
    assert _spoiled(b, "blender", rename) == [f"names: node {node!r} is called {node + '.001'!r} in blender (renamed)"]


def test_a_dropped_attachment_point_is_missing(bundles):
    b = bundles["rifle"]
    gone = _names(b, "godot")["attachments"][0]["name"]
    assert _spoiled(b, "godot", lambda n: n["attachments"].pop(0)) == [
        f"names: attachment point {gone!r} is missing from godot"]


def test_an_extra_a_wrong_parent_and_a_doubled_name(bundles):
    b = bundles["crate"]

    def spoil(n):
        n["slots"].append("chrome")
        n["colliders"][0]["parent"] = "lid"
        n["colliders"].append(dict(n["colliders"][1]))
    bad = _spoiled(b, "unity", spoil)
    first, second = _names(b, "unity")["colliders"][:2]
    assert sorted(bad) == sorted([
        "names: material slot 'chrome' in unity is not in the sidecar",
        f"names: collider {second['name']!r} is there 2 times in unity, the sidecar has it once",
        f"names: collider {first['name']!r} hangs from 'lid' in unity, the sidecar says 'crate'",
    ]), bad


def test_two_names_gone_and_two_new_are_not_guessed_as_renames(bundles):
    b = bundles["crate"]

    def spoil(n):
        n["colliders"][0]["name"] = "x1"
        n["colliders"][1]["name"] = "x2"
    bad = _spoiled(b, "three", spoil)
    assert sum("is missing from three" in m for m in bad) == 2 and sum("not in the sidecar" in m for m in bad) == 2


def test_a_kind_missing_from_the_receipt_fails_and_one_the_engine_lacks_is_not_reported(bundles):
    b = bundles["crate"]
    names = _names(b, "unreal")
    del names["colliders"]
    assert compare_names("unreal", {"names": names}, b)[0] == ["names: colliders missing from the receipt"]
    names["not_reported"] = {"colliders": "this engine has none"}
    bad, checks = compare_names("unreal", {"names": names}, b)
    assert bad == [] and checks["not_reported"] == {"colliders": "this engine has none"}
    assert "colliders" not in checks["checked"], "a kind not reported is never counted as equal"


def test_a_receipt_without_names_is_not_reported_never_equal(bundles):
    bad, checks = compare_names("blender", {}, bundles["crate"])
    assert bad == [] and set(checks["not_reported"]) == set(KINDS) and not checks.get("checked")


def test_the_answer_text_says_what_was_not_reported():
    from greenware.ops.matrix import EngineReport, MatrixResult

    report = EngineReport(engine="blender", ok=True, checks={"names": {"checked": {"nodes": 1}, "not_reported": {
        "colliders": "a reason"}}})
    text = MatrixResult(bundle_generation="g", asset="a", bundle="out/a", ok=True, engines=[report]).text()
    assert "not checked: colliders: not reported (a reason)" in text


def test_every_engine_says_what_it_reads_for_each_kind():
    assert set(NATIVE) == set(ENGINES)
    for engine, kinds in NATIVE.items():
        assert set(kinds) == set(KINDS), engine
    assert set(LABEL) == set(KINDS)


# --- roles= ------------------------------------------------------------------------------------------------------

def _stand_in(monkeypatch, seen):
    """An engine that reports its slots drawing what compare_bound is told the project listed."""
    from greenware.matrix import compare, run

    real = compare.compare_bound

    def spy(receipt, bundle, engine=None, roles=None):
        seen.append(roles)
        return real(receipt, bundle, engine, roles)

    def readback(engine, bundle_dir, out):
        from helpers.stand_in import loaded

        out.mkdir(parents=True, exist_ok=True)
        (out / "picture.png").write_bytes(b"")
        return {"asset": "box", "picture": "picture.png", "loaded": loaded(bundle_dir)}, 0.0

    monkeypatch.setattr(compare, "compare_bound", spy)
    monkeypatch.setattr(run, "run_engine", readback)


def test_roles_reach_the_comparison_and_win_over_the_variable(workspace, monkeypatch):
    from greenware import matrix

    built = sdk("build", program="programs/box.gw.py")
    seen = []
    _stand_in(monkeypatch, seen)
    monkeypatch.setenv("GREENWARE_MATRIX_ROLES", json.dumps({"wood": "from-the-variable"}))
    result = matrix(bundle=built["bundle"], engines=["blender"], roles={"wood": "MyWood"})
    assert seen == [{"wood": "MyWood"}]
    assert any(m.startswith("bound materials:") and "'wood'" in m for m in result.engines[0].mismatches)
    seen.clear()
    matrix(bundle=built["bundle"], engines=["blender"])  # the variable still works
    assert seen == [{"wood": "from-the-variable"}]
    seen.clear()
    monkeypatch.delenv("GREENWARE_MATRIX_ROLES")
    matrix(bundle=built["bundle"], engines=["blender"])
    assert seen == [None]


@pytest.mark.parametrize("bad", [["wood"], {"wood": 3}, {"": "x"}])
def test_a_malformed_role_list_is_refused_before_any_engine_runs(workspace, monkeypatch, bad):
    from greenware.matrix import run

    built = sdk("build", program="programs/box.gw.py")
    monkeypatch.setattr(run, "run_engine", lambda *a: pytest.fail("an engine ran"))
    answer = three_ways("matrix", bundle=built["bundle"], engines=["blender"], roles=bad)
    assert answer["error"]["code"] == "BAD_ARGUMENT", answer


def test_a_malformed_variable_is_refused_before_any_engine_runs(workspace, monkeypatch):
    from greenware import matrix
    from greenware.errors import GreenwareError
    from greenware.matrix import run

    built = sdk("build", program="programs/box.gw.py")
    monkeypatch.setattr(run, "run_engine", lambda *a: pytest.fail("an engine ran"))
    monkeypatch.setenv("GREENWARE_MATRIX_ROLES", "[1, 2]")
    with pytest.raises(GreenwareError) as e:
        matrix(bundle=built["bundle"], engines=["blender"])
    assert e.value.code == "BAD_ARGUMENT"


def test_an_importer_of_m2_08_that_sends_no_names_fails(bundles):
    rifle = bundles["rifle"]
    bad, _ = compare_names("godot", {"sheet_views": {}}, rifle)
    assert bad == ["names: godot's importer takes part in the names and picture checks (its receipt carries "
                   "sheet_views) and sent no names"]
    bad, checks = compare_names("godot", {}, rifle)
    assert bad == [] and set(checks["not_reported"]) == {"nodes", "slots", "attachments", "colliders"}


def test_a_slot_kept_from_an_earlier_revision_is_a_note_not_a_mismatch(bundles):
    """Unreal keeps a mesh's slot indices across revisions on purpose (f46086e0): a slot a revision dropped stays on
    the mesh, drawn by nothing. Its receipt lists it apart; the answer names it as a note."""
    from greenware.ops.matrix import EngineReport, MatrixResult

    crate = bundles["crate"]
    names = _names(crate, "unreal")
    names["unused_slots"] = ["anodized"]
    bad, checks = compare_names("unreal", {"names": names}, crate)
    assert bad == [] and checks["unused_slots"] == ["anodized"]
    report = EngineReport(engine="unreal", ok=True, checks={"names": checks})
    text = MatrixResult(bundle_generation="g", asset="crate", bundle="b", ok=True, engines=[report]).text()
    assert "note: material slot 'anodized' kept from an earlier revision of the asset, drawn by nothing now" in text
    # A slot the sidecar has that the engine draws with nothing is still missing.
    names["slots"] = names["slots"][1:]
    names["unused_slots"] = [_names(crate, "unreal")["slots"][0]]
    bad, _ = compare_names("unreal", {"names": names}, crate)
    assert any("is missing from unreal" in m for m in bad), bad
