"""M1-04: the matrix compares each authored material's settings, as the engine read them, with the bundle.

The receipts here are made by hand from the bundle's own GLB, then spoiled one field at a time. The engine runs
are in tests/engines/test_authored_materials_engines.py."""
from __future__ import annotations

import copy

import pytest

from engines.test_authored_materials_engines import PAINTED_CRATE
from greenware.bundle.read import read_bundle
from greenware.matrix.compare import FACTOR_TOLERANCE, compare, compare_materials, expected_materials
from helpers.three_ways import sdk


@pytest.fixture(scope="module")
def crate(tmp_path_factory):
    import os

    root = tmp_path_factory.mktemp("crate")
    (root / "programs").mkdir()
    (root / "programs" / "painted_crate.gw.py").write_text(PAINTED_CRATE, encoding="utf-8")
    here = os.getcwd()
    os.chdir(root)
    try:
        built = sdk("build", program="programs/painted_crate.gw.py")
    finally:
        os.chdir(here)
    return read_bundle(root / built["bundle"])


def _good(bundle) -> dict:
    """A receipt that reads exactly what the bundle says."""
    return {"materials": copy.deepcopy(expected_materials(bundle))}


def _mismatches(bundle, receipt) -> list[str]:
    return compare_materials(receipt, bundle)[0]


def test_the_crates_authored_settings_are_the_truth(crate):
    want = expected_materials(crate)
    assert sorted(want) == ["brass", "crate", "emblem", "glass", "lid"]
    assert want["crate"] == {"metallic": 1.0, "roughness": 1.0, "alpha_mode": "OPAQUE", "base_map": True,
                             "mr_map": True, "base_color": [1.0, 1.0, 1.0, 1.0], "base_map_size": [64, 64],
                             "mr_map_size": [64, 64]}
    assert want["emblem"]["alpha_mode"] == "MASK" and want["emblem"]["alpha_cutoff"] == 0.5
    assert want["emblem"]["base_map"] and not want["emblem"]["mr_map"]
    # The emblem sets no metal or roughness: the GLB carries the default look's.
    assert (want["emblem"]["metallic"], want["emblem"]["roughness"]) == (0.0, 0.7)
    assert want["glass"]["alpha_mode"] == "BLEND" and "alpha_cutoff" not in want["glass"]
    assert want["glass"]["base_color"] == pytest.approx([0.25, 0.75, 0.95, 0.4])
    assert not want["glass"]["base_map"] and not want["glass"]["mr_map"]
    assert want["brass"]["metallic"] == 0.95 and want["brass"]["roughness"] == 0.18
    assert _mismatches(crate, _good(crate)) == []


@pytest.mark.parametrize("name,field,value,message", [
    ("lid", "metallic", 0.5, "material lid: metallic 0.5, expected 0"),
    ("brass", "roughness", 0.5, "material brass: roughness 0.5, expected 0.18"),
    ("glass", "alpha_mode", "OPAQUE", "material glass: alpha_mode 'OPAQUE', expected 'BLEND'"),
    ("emblem", "alpha_mode", "BLEND", "material emblem: alpha_mode 'BLEND', expected 'MASK'"),
    ("emblem", "alpha_cutoff", 0.25, "material emblem: alpha_cutoff 0.25, expected 0.5"),
    ("crate", "base_map", False, "material crate: base_map not bound, expected bound"),
    ("crate", "mr_map", False, "material crate: mr_map not bound, expected bound"),
    ("glass", "base_map", True, "material glass: base_map bound, expected not bound"),
    ("lid", "base_color", [0.12, 0.58, 0.5, 1.0],
     "material lid: base_color [0.12, 0.58, 0.5, 1.0], expected [0.12, 0.58, 0.32, 1.0]"),
    ("glass", "base_color", [0.25, 0.75, 0.95, 1.0],
     "material glass: base_color [0.25, 0.75, 0.95, 1.0], expected [0.25, 0.75, 0.95, 0.4]"),
    ("crate", "base_map_size", [32, 32], "material crate: base_map_size [32, 32] pixels, expected [64, 64]"),
    ("lid", "metallic", True, "material lid: metallic True, expected 0"),
    ("crate", "mr_map", 1, "material crate: mr_map 1 is not true or false"),
])
def test_each_wrong_field_is_one_named_mismatch(crate, name, field, value, message):
    receipt = _good(crate)
    receipt["materials"][name][field] = value
    assert _mismatches(crate, receipt) == [message]


def test_a_receipt_without_materials_fails_and_one_without_a_material_or_field_names_it(crate):
    assert _mismatches(crate, {}) == [
        "materials: missing from the receipt (the bundle authors ['brass', 'crate', 'emblem', 'glass', 'lid'])"]
    receipt = _good(crate)
    del receipt["materials"]["glass"]
    del receipt["materials"]["lid"]["roughness"]
    del receipt["materials"]["crate"]["mr_map_size"]  # sizes are optional
    assert _mismatches(crate, receipt) == ["material glass: missing from the receipt's materials",
                                           "material lid: roughness missing from the receipt"]
    assert _mismatches(crate, {"materials": ["crate"]}) == [
        "materials: ['crate'] is not a table of materials by name"]
    # Through compare() as the matrix calls it, the missing field is one of the mismatches.
    assert "materials: missing from the receipt (the bundle authors ['brass', 'crate', 'emblem', 'glass', " \
           "'lid'])" in compare("blender", {"asset": crate.asset}, crate)[0]


def test_a_field_the_engine_cannot_read_is_a_check_not_a_mismatch(crate):
    receipt = _good(crate)
    entry = receipt["materials"]["emblem"]
    del entry["alpha_cutoff"]
    entry["not_read"] = {"alpha_cutoff": "baked into the picture"}
    entry["metallic"] = 0.4  # still compared: only the listed field is skipped
    mismatches, checks = compare_materials(receipt, crate)
    assert mismatches == ["material emblem: metallic 0.4, expected 0"]
    assert checks["not_read"] == {"emblem": {"alpha_cutoff": "baked into the picture"}}
    entry["not_read"] = ["alpha_cutoff"]
    assert "material emblem: not_read ['alpha_cutoff'] is not a table of field and reason" in \
        _mismatches(crate, receipt)


def test_a_material_with_no_setting_read_is_a_mismatch(crate):
    receipt = _good(crate)
    wanted = receipt["materials"]["glass"]
    fields = [f for f in wanted if not f.endswith("_size")]
    receipt["materials"]["glass"] = {"not_read": {f: "not a material this importer knows" for f in fields}}
    assert _mismatches(crate, receipt) == [
        "material glass: no setting could be read from the engine (not a material this importer knows)"]
    # One field read is enough for the rest to be only checks.
    receipt["materials"]["glass"]["roughness"] = wanted["roughness"]
    del receipt["materials"]["glass"]["not_read"]["roughness"]
    assert _mismatches(crate, receipt) == []


def test_numbers_within_the_tolerance_pass_and_just_past_it_fail(crate):
    receipt = _good(crate)
    near = 0.95 + FACTOR_TOLERANCE * 0.9
    receipt["materials"]["brass"]["metallic"] = near
    receipt["materials"]["glass"]["base_color"] = [0.25 - FACTOR_TOLERANCE * 0.9, 0.75, 0.95, 0.4]
    mismatches, checks = compare_materials(receipt, crate)
    assert mismatches == [] and checks["worst_factor_off"] == pytest.approx(FACTOR_TOLERANCE * 0.9)
    receipt["materials"]["brass"]["metallic"] = 0.95 + FACTOR_TOLERANCE * 1.1
    assert _mismatches(crate, receipt) == ["material brass: metallic 0.9511, expected 0.95"]
    # Three colour numbers: the engine keeps no alpha in the colour, so only red, green and blue are compared.
    receipt = _good(crate)
    receipt["materials"]["glass"]["base_color"] = [0.25, 0.75, 0.95]
    assert _mismatches(crate, receipt) == []


def test_bundles_with_only_role_materials_are_not_checked(workspace):
    bundle = read_bundle(workspace / sdk("build", program="programs/box.gw.py")["bundle"])
    assert expected_materials(bundle) == {}
    assert compare_materials({}, bundle) == ([], {})
    # Whatever the engine reads of a role's default look is the project's to change, so it is not compared.
    assert compare_materials({"materials": {"wood": {"metallic": 0.9}}}, bundle) == ([], {})


def test_the_matrix_text_names_every_setting_not_read(crate):
    """An importer that reads one setting of a material and lists the rest in not_read passes the comparison (each
    such field is a check, not a mismatch), so the matrix's text names every field it could not check, material by
    material, with the engine's reason: an importer that reads almost nothing is seen (second review, N4)."""
    from greenware.ops.matrix import EngineReport, MatrixResult

    receipt = _good(crate)
    wanted = receipt["materials"]["glass"]
    kept = {"roughness": wanted["roughness"]}
    receipt["materials"]["glass"] = {**kept, "not_read": {f: "not followed" for f in wanted
                                                          if not f.endswith("_size") and f not in kept}}
    mismatches, checks = compare_materials(receipt, crate)
    assert mismatches == []
    report = EngineReport(engine="blender", ok=True, checks={"materials": checks})
    text = MatrixResult(bundle_generation="g", asset="crate", bundle="out/crate", ok=True, engines=[report]).text()
    shown = [line.strip() for line in text.splitlines() if "not checked" in line]
    assert shown == [f"not checked: material glass: {f} not read (not followed)"
                     for f in sorted(receipt["materials"]["glass"]["not_read"])], text
