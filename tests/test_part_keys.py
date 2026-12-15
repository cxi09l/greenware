"""M1-58: an attachment point or joint names its part by a key that adding another part does not change."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from greenware import Asset, box, hinge
from greenware.bundle.name_contract import compare_names, name_contract, same_names
from greenware.bundle.read import read_bundle
from greenware.draw.nodes import part_keys
from greenware.ops.build import build_bundle
from greenware.record.schema import PartsRecord
from helpers.three_ways import sdk, three_ways

CUPBOARD = "programs/cupboard.gw.py"
CUPBOARD_TEXT = '''from greenware import Asset, box, hinge, slide

PARAMS = {"before": "", "key": "", "after": ""}


def build(p):
    a = Asset("cupboard")
    if p.before:
        a.part(box(0.02, 0.02, 0.02), group=p.before, material="metal", at=(0, 0.3, 0), key=p.key or None)
    body = a.part(box(0.4, 0.3, 0.5), group="body", material="wood")
    for side in (-1, 1):
        a.part(box(0.1, 0.02, 0.4, at=(0.05, 0, 0)), group="door", material="wood", on=body,
               at=(0.1 * side, -0.16, 0.05), moves=hinge("z", (-90, 0)))
    drawer = a.part(box(0.2, 0.1, 0.1), group="drawer", material="wood", on=body, at=(0, -0.2, 0),
                    moves=slide("-y", (0, 0.2)))
    pull = a.part(box(0.04, 0.02, 0.02), group="pull", material="metal", on=drawer, at=(0, -0.06, 0.04))
    a.attach("grip", on=pull)
    a.attach("shelf", on=body, at=(0, 0, 0.5))
    if p.after:
        a.part(box(0.02, 0.02, 0.02), group=p.after, material="metal", at=(0, 0.3, 0))
    return a
'''


@pytest.fixture
def cupboard(workspace):
    (workspace / CUPBOARD).write_text(CUPBOARD_TEXT, encoding="utf-8")

    def sidecar(**params):
        return build_bundle(CUPBOARD, params)[2]["sidecar"]

    return sidecar


def record_of(parts) -> dict:
    """The record of a program with a part for each (group, key), or (group, key, True) for a moving one."""
    a = Asset("thing")
    for group, key, *moving in parts:
        a.part(box(0.1, 0.1, 0.1), group=group, material="wood", key=key,
               moves=hinge("z", (0, 90)) if moving else None)
    return a.to_record(source="", params={})


def keys(sidecar) -> dict:
    return {row.get("name", row["node"]): row["key"] for row in sidecar["attachments"] + sidecar["joints"]}


@pytest.mark.parametrize("parts,wanted", [
    ([("body", None)], ["body"]),
    ([("body", None), ("lid", None)], ["body", "lid"]),
    ([("peg", None), ("peg", None), ("body", None)], ["peg", "peg#2", "body"]),
    ([("peg", None), ("body", None), ("peg", None), ("peg", None)], ["peg", "body", "peg#2", "peg#3"]),
    # A part with its own key is not counted, so it can join a group without changing another's key.
    ([("body", "trim"), ("body", None)], ["trim", "body"]),
    ([("peg", None), ("peg", "extra"), ("peg", None)], ["peg", "extra", "peg#2"]),
    ([("door", "left", True), ("door", None, True)], ["left", "door"]),
    # A key that is a group's own name is that part's alone, wherever the part is.
    ([("door", "door", True), ("door", None), ("door", None)], ["door", "door#1", "door#2"]),
    ([("body", None), ("trim", "body")], ["body#1", "body"]),
])
def test_a_parts_key_is_its_own_or_comes_from_its_group(parts, wanted):
    assert part_keys(PartsRecord.model_validate(record_of(parts))) == wanted


def test_any_part_takes_a_key_and_only_a_moving_one_names_a_node(workspace):
    program = CUPBOARD_TEXT.replace('group="body", material="wood")', 'group="body", material="wood", key="carcass")')
    (workspace / CUPBOARD).write_text(program, encoding="utf-8")
    built = three_ways("build", program=CUPBOARD)
    bundle = read_bundle(workspace / built["bundle"])
    assert keys(bundle.sidecar)["shelf"] == "carcass"
    assert "carcass" not in [node["name"] for node in bundle.levels[0][0]["nodes"]]


def test_two_parts_with_one_key_are_refused():
    raw = record_of([("body", "a"), ("lid", None)])
    raw["parts"][1]["key"] = "a"
    with pytest.raises(ValidationError, match="parts 0 and 1 both have key='a'"):
        PartsRecord.model_validate(raw)
    a = Asset("thing")
    a.part(box(1, 1, 1), group="body", material="wood", key="one")
    with pytest.raises(ValueError, match="already uses key 'one'"):
        a.part(box(1, 1, 1), group="lid", material="wood", key="one")


def test_a_door_keyed_by_its_groups_name_builds_with_its_handle(workspace):
    (workspace / "programs/cabin.gw.py").write_text('''from greenware import Asset, box, hinge


def build(p):
    a = Asset("cabin")
    door = a.part(box(0.8, 0.04, 2.0), group="door", material="wood", moves=hinge("z", (-90, 0)), key="door")
    handle = a.part(box(0.02, 0.1, 0.02), group="door", material="metal", on=door, at=(0.3, -0.07, 1))
    a.attach("grip", on=handle)
    return a
''', encoding="utf-8")
    built = three_ways("build", program="programs/cabin.gw.py")
    assert "error" not in built, built
    assert keys(read_bundle(workspace / built["bundle"]).sidecar) == {"grip": "door#1", "door": "door"}


def test_rows_name_their_part_by_key_and_number(cupboard):
    plain = cupboard()
    assert keys(plain) == {"grip": "pull", "shelf": "body", "door_1": "door", "door_2": "door#2", "drawer": "drawer"}
    numbers = {p["id"]: p["group"] for p in plain["parts"]}
    assert all(numbers[row["part"]] == row["key"].split("#")[0] for row in plain["attachments"] + plain["joints"])


@pytest.mark.parametrize("params", [
    {"before": "ornament"},  # another group's part
    {"before": "ornament", "key": "rosette"},
    {"before": "body", "key": "rosette"},  # a part of a mount's group, with a key of its own
    {"before": "door", "key": "rosette"},
    {"before": "pull", "key": "rosette"},
])
def test_a_part_declared_before_a_mount_leaves_its_key(cupboard, params):
    plain, revised = cupboard(), cupboard(**params)
    assert keys(revised) == keys(plain)
    assert [row["part"] for row in revised["attachments"]] == [row["part"] + 1 for row in plain["attachments"]]


@pytest.mark.parametrize("group", ["body", "door", "pull", "ornament"])
def test_a_part_declared_after_a_mount_leaves_its_key(cupboard, group):
    """In any group, a mount's own and one it is alone in included: the mounts' rows do not move at all."""
    plain, revised = cupboard(), cupboard(after=group)
    assert len(revised["parts"]) == len(plain["parts"]) + 1
    assert [revised[field] for field in ("attachments", "joints")] == [plain[field] for field in ("attachments", "joints")]


@pytest.mark.parametrize("params,changed", [
    ({"before": "door"}, {"door_1": ("door", "door#2"), "door_2": ("door#2", "door#3")}),
    ({"before": "body"}, {"shelf": ("body", "body#2")}),
])
def test_a_part_before_it_in_the_same_group_without_a_key_changes_it(cupboard, params, changed):
    plain, revised = keys(cupboard()), keys(cupboard(**params))
    assert {n: (plain[n], revised[n]) for n in plain if plain[n] != revised[n]} == changed


# The name comparison


@pytest.mark.parametrize("params", [{"before": "ornament"}, {"before": "body", "key": "rosette"}])
def test_a_part_declared_earlier_changes_no_other_names_signature(cupboard, params):
    before, after = name_contract(cupboard()), name_contract(cupboard(**params))
    same = {(kind, name) for kind in before for name in before[kind]} - {("group", params["before"]),
                                                                         ("material_role", "metal")}
    assert {(k, n) for k, n in same if before[k][n] == after[k].get(n)} == same
    # A joint is renamed as the part is declared: the rename is still told from a removal.
    renamed = {**after, "joint": {("tray" if n == "drawer" else n): s for n, s in after["joint"].items()}}
    assert {"kind": "joint", "change": "renamed", "name": "drawer", "new_name": "tray", "breaking": True,
            "inferred": True} in compare_names(before, renamed)


def test_an_older_bundle_is_compared_by_the_same_names(cupboard):
    """A sidecar from before its rows had keys, and an Unreal asset's stored contract from before then."""
    side = cupboard()
    older = {**side, **{field: [{k: v for k, v in row.items() if k != "key"} for row in side[field]]
                        for field in ("attachments", "joints")}}
    now = name_contract(side)
    assert name_contract(older) == now
    stored = {kind: {name: "told another way" for name in names} for kind, names in now.items()}
    assert same_names(stored, now) and compare_names(stored, now) == []
    assert not same_names(stored, {**now, "joint": {}})
