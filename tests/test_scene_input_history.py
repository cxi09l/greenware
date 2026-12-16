"""A dependency refresh must preserve the actual delivery, not an adjacent study."""
from pathlib import Path

from helpers.three_ways import sdk, cli, mcp
from test_scene_collection import courtyard, ENTRY, revise, SEAT


def chain(bundle):
    return [r["source"] for r in sdk("source", program=bundle, history=True)["history"]]


def test_refresh_child_then_edit_scene_and_export(courtyard):
    first = courtyard
    child = Path("programs/racks/seat.gw.py")
    study = sdk("build", program=ENTRY, params={"space": 5}, out="studies")
    child.write_text(SEAT.replace("#a46746", "#114477"), encoding="utf-8")
    refreshed = cli("build", program=ENTRY)
    assert chain(first["bundle"]) == [first["source"], refreshed["source"]]
    assert chain(study["bundle"]) == [study["source"]]
    assert mcp("build", program=ENTRY)["source"] == refreshed["source"]
    edited = revise(refreshed)
    assert chain(first["bundle"]) == [first["source"], refreshed["source"], edited["source"]]
    portable = sdk("export", bundle=edited["bundle"], out="delivery", history=True)
    assert portable["history_sources"] == [first["source"], refreshed["source"]]
    assert (Path("delivery/history") / first["source"] / "racks/seat.gw.py").read_text() == SEAT


def test_new_layout_or_parameters_do_not_inherit_by_name(courtyard):
    script = Path(ENTRY)
    script.write_text(script.read_text() + "\n# another layout\n")
    built = sdk("build", program=ENTRY)
    assert chain(built["bundle"]) == [built["source"]]
    Path("programs/racks/seat.gw.py").write_text(SEAT.replace("#a46746", "#114477"))
    changed = sdk("build", program=ENTRY, params={"space": 5})
    assert chain(changed["bundle"]) == [changed["source"]]


def test_convergent_study_cannot_erase_the_delivered_branch(courtyard):
    child = Path("programs/racks/seat.gw.py")
    child.write_text(SEAT.replace("#a46746", "#112233"))
    study = sdk("build", program=ENTRY, out="studies")
    second = sdk("build", program=ENTRY)
    assert study["source"] == second["source"]
    child.write_text(SEAT.replace("#a46746", "#113355"))
    third = sdk("build", program=ENTRY)
    assert chain(third["bundle"]) == [courtyard["source"], second["source"], third["source"]]
    assert chain(study["bundle"]) == [second["source"]]


def test_parameter_type_is_part_of_the_layout(courtyard):
    variant = sdk("build", program=ENTRY, params={"space": 3.0})
    assert variant["source"] != courtyard["source"]
    assert chain(variant["bundle"]) == [variant["source"]]
