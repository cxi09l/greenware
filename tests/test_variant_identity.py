"""A stale Unreal material and a settings mismatch should be actionable at the right level."""
from pathlib import Path

from greenware.bundle.read import read_bundle
from greenware.bundle.write import write_bundle
from greenware.matrix.compare import compare, compare_bound, expected_materials
from greenware.ops.build import build_bundle
from helpers.controls import perfect_receipt


def test_a_stale_unreal_variant_still_fails_when_the_measured_settings_match(workspace):
    program = Path("fixture.gw.py")
    program.write_text(
        'from greenware import Asset, box\n'
        'def build(p):\n'
        '    a = Asset("fixture")\n'
        '    a.material("finish", roughness=.5, metallic=.3)\n'
        '    a.part(box(.3, .1, .2), group="body", material="finish")\n'
        '    return a\n')
    _, _, built = build_bundle(str(program))
    folder = Path("out/fixture")
    write_bundle(built, folder)
    found = read_bundle(folder)
    receipt = perfect_receipt("unreal", found, found.sidecar)
    stale = "/Game/Greenware/Roles/Variants/" + "c" * 24 + "/MI_finish.MI_finish"
    item = {"id": stale, "from": "greenware"}
    receipt.update(bound={"finish": [item]}, materials=expected_materials(found))
    assert compare_bound(receipt, found, "unreal")[0]
    mismatches, checks = compare("unreal", receipt, found)
    assert checks["variant_mismatches"]["finish"] in mismatches
    receipt["materials"]["finish"]["roughness"] = .75
    mismatches, checks = compare("unreal", receipt, found)
    assert stale in checks["variant_mismatches"]["finish"]
    assert any(m.startswith("material finish: roughness") for m in mismatches)
    assert not any(m.startswith("bound materials:") for m in mismatches)
    for path in (stale.replace("MI_finish", "MI_wrong"), stale.replace("Variants", "User")):
        item["id"] = path
        mismatches, checks = compare("unreal", receipt, found)
        assert any(m.startswith("bound materials:") for m in mismatches) and "variant_mismatches" not in checks
